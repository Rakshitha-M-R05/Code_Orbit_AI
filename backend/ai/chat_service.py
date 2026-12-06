"""
AI Chat Service with Groq API
Handles repository-aware question answering using Groq models and RAG retrieval
"""

import asyncio
import time
from typing import List, Optional, Dict, Any
from groq import Groq

from shared.logger import logger
from shared.config import settings
from backend.models.chat import (
    ChatQuery,
    ChatResponse,
    SourceReference
)

# -----------------------------------------------------------------------
# Use the GLOBAL singleton cache so chat_service always sees the same
# repository data that was stored by the /api/repository/analyze endpoint.
# -----------------------------------------------------------------------
from backend.cache import repository_cache


class ChatService:
    """
    Repository-aware chat service using Groq API
    
    Features:
    - Configurable Groq LLM integration
    - Semantic vector search (Sentence-Transformers + FAISS) with TF-IDF fallback
    - Exact line-level source attribution with similarity scores
    - Repository understanding
    """
    
    def __init__(self):
        """Initialize chat service with Groq client"""
        logger.info("ChatService initialized with Groq API")
        self.client = None
        self._embedder = None
        self._index_cache: Dict[str, Dict[str, Any]] = {}
        self._initialize_client()
    
    def _initialize_client(self):
        """Initialize Groq client"""
        try:
            if settings.groq_api_key:
                self.client = Groq(api_key=settings.groq_api_key)
                logger.success("Groq client initialized successfully")
            else:
                logger.warning("Groq API key not configured")
        except Exception as e:
            logger.error(f"Failed to initialize Groq client: {str(e)}")
            self.client = None
    
    def is_available(self) -> bool:
        """Check if chat service is available"""
        return self.client is not None and settings.groq_api_key is not None
    
    async def query(self, chat_query: ChatQuery) -> ChatResponse:
        """
        Answer a question about a repository using Groq
        
        Args:
            chat_query: Chat query request
            
        Returns:
            Chat response with AI-generated answer
        """
        if not self.is_available():
            raise ValueError(
                "Groq API not configured. "
                "Please set GROQ_API_KEY in your .env file"
            )
        
        start_time = time.time()
        logger.info(f"Processing query for repo {chat_query.repo_id}: {chat_query.question}")
        
        try:
            # Debug logging — using global singleton cache
            all_keys = repository_cache.keys()
            logger.info(f"[CACHE LOOKUP] Requested repo_id : '{chat_query.repo_id}'")
            logger.info(f"[CACHE LOOKUP] Available repo_ids: {all_keys}")
            logger.info(f"[CACHE LOOKUP] Cache size        : {len(repository_cache)}")
            
            if chat_query.repo_id not in repository_cache:
                logger.error(f"[CACHE MISS] Repository '{chat_query.repo_id}' NOT in cache")
                logger.error(f"[CACHE MISS] Available repositories: {all_keys}")
                raise ValueError(
                    f"Repository {chat_query.repo_id} not found in cache. "
                    f"Available repositories: {list(all_keys)[:3]}. "
                    "Please analyze the repository first."
                )
            
            analysis = repository_cache[chat_query.repo_id]
            logger.info(f"[CACHE HIT] Successfully retrieved analysis for '{chat_query.repo_id}'")
            
            # Retrieve top relevant code chunks without blocking the event loop
            top_k = max(chat_query.max_results, settings.max_context_chunks)
            relevant_chunks = await asyncio.to_thread(
                self._retrieve_relevant_chunks,
                chat_query.repo_id,
                analysis,
                chat_query.question,
                top_k,
            )
            
            # Build context from repository analysis + retrieved chunks
            context = self._build_repository_context(analysis, relevant_chunks)
            
            # Generate answer using Groq
            answer = self._generate_answer_with_groq(
                question=chat_query.question,
                context=context,
                repo_name=analysis.metadata.name
            )
            
            # Build source references from retrieved chunks
            sources = []
            if chat_query.include_sources:
                sources = self._build_source_references(relevant_chunks[:chat_query.max_results])
            
            processing_time = (time.time() - start_time) * 1000
            logger.success(f"Query processed in {processing_time:.2f}ms")
            
            return ChatResponse(
                success=True,
                answer=answer,
                sources=sources,
                repo_id=chat_query.repo_id,
                question=chat_query.question,
                processing_time_ms=processing_time
            )
            
        except Exception as e:
            logger.error(f"Error processing query: {str(e)}")
            raise
    
    def _chunk_repository_files(
        self,
        analysis,
        chunk_size: int = 40,
        overlap: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Split repository files into overlapping line-numbered chunks for RAG retrieval.
        """
        chunks: List[Dict[str, Any]] = []
        step = max(1, chunk_size - overlap)

        for file in analysis.files:
            if not file.content or not file.content.strip():
                continue

            lines = file.content.splitlines()
            total_lines = len(lines)
            if total_lines == 0:
                continue

            for start_idx in range(0, total_lines, step):
                end_idx = min(start_idx + chunk_size, total_lines)
                chunk_text = "\n".join(lines[start_idx:end_idx]).strip()
                if chunk_text:
                    chunks.append({
                        "file_path": file.path,
                        "language": file.language or "",
                        "start_line": start_idx + 1,  # 1-indexed start line
                        "end_line": end_idx,          # 1-indexed end line
                        "content": chunk_text
                    })
                if end_idx == total_lines:
                    break

        return chunks

    def _get_embedder(self):
        """Load the embedding model once (first use downloads ~90 MB)."""
        if self._embedder is None:
            from sentence_transformers import SentenceTransformer
            logger.info("Loading embedding model all-MiniLM-L6-v2 ...")
            self._embedder = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
        return self._embedder

    def _get_or_build_index(self, repo_id: str, analysis):
        """Build a FAISS index for a repo once, then reuse it."""
        if repo_id in self._index_cache:
            return self._index_cache[repo_id]

        import faiss
        chunks = self._chunk_repository_files(analysis)[: settings.max_embed_chunks]
        if not chunks:
            return None

        texts = [f"File: {c['file_path']}\n{c['content']}" for c in chunks]
        vectors = self._get_embedder().encode(
            texts,
            batch_size=64,
            normalize_embeddings=True,   # makes inner product = cosine similarity
            convert_to_numpy=True,
            show_progress_bar=False,
        ).astype("float32")

        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)

        entry = {"index": index, "chunks": chunks}
        self._index_cache[repo_id] = entry
        logger.info(f"Built FAISS index with {len(chunks)} chunks for {repo_id}")
        return entry

    def _semantic_retrieve(self, repo_id: str, analysis, question: str, top_k: int) -> List[Dict[str, Any]]:
        """Retrieve top-k chunks via FAISS dense vector similarity."""
        entry = self._get_or_build_index(repo_id, analysis)
        if entry is None:
            return []

        q = self._get_embedder().encode(
            [question], normalize_embeddings=True, convert_to_numpy=True
        ).astype("float32")

        scores, ids = entry["index"].search(q, min(top_k, len(entry["chunks"])))

        results = []
        for score, i in zip(scores[0], ids[0]):
            if i < 0 or score < 0.2:
                continue
            item = dict(entry["chunks"][i])
            item["relevance_score"] = round(float(score), 4)
            results.append(item)
        return results

    def _tfidf_retrieve(
        self,
        analysis,
        question: str,
        top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Retrieve top-k code chunks using TF-IDF cosine similarity as a fallback.
        """
        chunks = self._chunk_repository_files(analysis)
        if not chunks:
            return []

        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.metrics.pairwise import cosine_similarity

            corpus = [f"{c['file_path']}\n{c['content']}" for c in chunks]
            vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
            tfidf_matrix = vectorizer.fit_transform(corpus + [question])

            query_vec = tfidf_matrix[-1]
            doc_vecs = tfidf_matrix[:-1]
            scores = cosine_similarity(query_vec, doc_vecs).flatten()

            scored_chunks = []
            for chunk, score in zip(chunks, scores):
                if score > 0.01:
                    item = dict(chunk)
                    item["relevance_score"] = round(float(score), 4)
                    scored_chunks.append(item)

            scored_chunks.sort(key=lambda x: x["relevance_score"], reverse=True)
            return scored_chunks[:top_k]

        except Exception as e:
            logger.warning(f"TF-IDF retrieval fallback triggered: {e}")
            keywords = [w for w in question.lower().split() if len(w) > 3]
            scored_chunks = []
            for chunk in chunks:
                haystack = f"{chunk['file_path']} {chunk['content']}".lower()
                matches = sum(1 for kw in keywords if kw in haystack)
                if matches > 0:
                    item = dict(chunk)
                    item["relevance_score"] = round(min(1.0, matches / max(1, len(keywords))), 4)
                    scored_chunks.append(item)
            scored_chunks.sort(key=lambda x: x["relevance_score"], reverse=True)
            return scored_chunks[:top_k]

    def _retrieve_relevant_chunks(
        self,
        repo_id: str,
        analysis,
        question: str,
        top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """Semantic search first, TF-IDF as a fallback."""
        if settings.use_embeddings:
            try:
                results = self._semantic_retrieve(repo_id, analysis, question, top_k)
                if results:
                    return results
            except Exception as e:
                logger.warning(f"Semantic retrieval failed, using TF-IDF: {e}")
        return self._tfidf_retrieve(analysis, question, top_k)

    def _build_repository_context(
        self,
        analysis,
        relevant_chunks: List[Dict[str, Any]]
    ) -> str:
        """
        Build context from repository analysis and retrieved code chunks.
        """
        context_parts = []
        
        # Repository metadata
        context_parts.append(f"Repository: {analysis.metadata.name}")
        context_parts.append(f"Owner: {analysis.metadata.owner}")
        context_parts.append(f"Branch: {analysis.metadata.branch}")
        context_parts.append("")
        
        # Statistics
        stats = analysis.statistics
        context_parts.append(f"Total Files: {stats.total_files}")
        context_parts.append(f"Total Lines: {stats.total_lines}")
        context_parts.append(f"Languages: {', '.join(stats.languages_distribution.keys())}")
        context_parts.append("")
        
        # Technology stack
        tech = analysis.technology_stack
        if tech.languages:
            context_parts.append(f"Languages: {', '.join(tech.languages)}")
        if tech.frameworks:
            context_parts.append(f"Frameworks: {', '.join(tech.frameworks)}")
        if tech.tools:
            context_parts.append(f"Tools: {', '.join(tech.tools)}")
        context_parts.append("")
        
        # Important files
        if analysis.important_files:
            context_parts.append("Important Files:")
            for file in analysis.important_files[:10]:
                context_parts.append(f"  - {file}")
            context_parts.append("")
        
        # Entry points
        if analysis.entry_points:
            context_parts.append("Entry Points:")
            for entry in analysis.entry_points[:5]:
                context_parts.append(f"  - {entry}")
            context_parts.append("")
        
        # Folder structure (truncated)
        if analysis.folder_structure:
            lines = analysis.folder_structure.split('\n')[:30]
            context_parts.append("Folder Structure (preview):")
            context_parts.extend(lines)
            context_parts.append("")
        
        # Retrieved code chunks with exact line citations
        if relevant_chunks:
            context_parts.append("Relevant Code Chunks (with exact line numbers):")
            for chunk in relevant_chunks[:5]:
                context_parts.append(
                    f"\nFile: {chunk['file_path']} "
                    f"(Lines {chunk['start_line']}-{chunk['end_line']}, "
                    f"Relevance: {chunk['relevance_score']:.2f})"
                )
                context_parts.append(f"```{chunk['language']}")
                content_preview = chunk["content"][:1200]
                context_parts.append(content_preview)
                if len(chunk["content"]) > 1200:
                    context_parts.append("... (truncated)")
                context_parts.append("```")
        
        return "\n".join(context_parts)
    
    def _generate_answer_with_groq(
        self,
        question: str,
        context: str,
        repo_name: str
    ) -> str:
        """
        Generate answer using Groq API
        
        Args:
            question: User question
            context: Repository context
            repo_name: Repository name
            
        Returns:
            AI-generated answer
        """
        try:
            system_prompt = f"""You are an expert code analyst helping developers understand the '{repo_name}' repository.

Your role:
- Provide clear, accurate answers about the codebase
- Reference specific files and line ranges when relevant
- Explain technical concepts in an accessible way
- Be concise but thorough
- If you're not certain, say so

Use the provided repository context to answer questions accurately."""

            user_prompt = f"""Repository Context:
{context}

Question: {question}

Please provide a helpful answer based on the repository information above."""

            chat_completion = self.client.chat.completions.create(
                messages=[
                    {
                        "role": "system",
                        "content": system_prompt
                    },
                    {
                        "role": "user",
                        "content": user_prompt
                    }
                ],
                model=settings.groq_model,
                temperature=settings.temperature,
                max_tokens=settings.max_tokens,
                top_p=settings.top_p
            )
            
            answer = chat_completion.choices[0].message.content
            logger.info(f"Generated answer with {len(answer)} characters")
            
            return answer
            
        except Exception as e:
            logger.error(f"Groq API error: {str(e)}")
            raise ValueError(f"Failed to generate answer: {str(e)}")
    
    def _build_source_references(
        self,
        relevant_chunks: List[Dict[str, Any]]
    ) -> List[SourceReference]:
        """
        Build source references with exact line numbers and computed similarity scores.
        """
        sources = []
        
        for chunk in relevant_chunks:
            preview = chunk["content"].strip()[:250]
            if len(chunk["content"]) > 250:
                preview += "..."
            
            source = SourceReference(
                file_path=chunk["file_path"],
                start_line=chunk["start_line"],
                end_line=chunk["end_line"],
                relevance_score=chunk["relevance_score"],
                content_preview=preview,
                language=chunk["language"]
            )
            
            sources.append(source)
        
        return sources
    
    def get_suggested_questions(self, repo_id: str) -> List[str]:
        """
        Get suggested questions for a repository.
        Uses repo context from cache when available for more relevant questions.

        Args:
            repo_id: Repository ID

        Returns:
            List of suggested questions
        """
        # Base questions that work for any repo
        base = [
            "What is the main purpose of this repository?",
            "Where is the entry point of the application?",
            "What is the overall project structure?",
            "How is error handling implemented?",
            "How are environment variables handled?",
        ]

        # Try to enrich with repo-specific questions
        try:
            if repo_id in repository_cache:
                analysis = repository_cache[repo_id]
                tech = analysis.technology_stack
                langs = [l.lower() for l in (tech.languages or [])]
                frameworks = [f.lower() for f in (tech.frameworks or [])]

                extras = []

                # Language-specific suggestions
                if "python" in langs:
                    extras.append("What Python packages or dependencies are used?")
                if "javascript" in langs or "typescript" in langs:
                    extras.append("What npm packages are used?")
                if "go" in langs:
                    extras.append("How are Go modules structured?")
                if "java" in langs:
                    extras.append("How is the Maven/Gradle build configured?")

                # Framework-specific suggestions
                if any(f in frameworks for f in ["fastapi", "django", "flask", "express"]):
                    extras.append("What are the main API endpoints?")
                    extras.append("How is routing configured?")
                if any(f in frameworks for f in ["react", "vue", "angular", "next.js", "nextjs"]):
                    extras.append("How is the frontend state managed?")
                    extras.append("What components are in this project?")
                if any(f in frameworks for f in ["pytest", "jest", "junit", "mocha"]):
                    extras.append("What testing framework is used and how are tests run?")
                if any(f in frameworks for f in ["postgresql", "mysql", "sqlite", "mongodb"]):
                    extras.append("How is the database schema defined?")

                return (base + extras)[:10]
        except Exception as e:
            logger.warning(f"Could not generate contextual suggestions for {repo_id}: {e}")

        # Fallback to generic list
        return base + [
            "How is authentication implemented?",
            "What are the main API endpoints?",
            "How is the database configured?",
            "What testing framework is used?",
            "Which files handle routing?",
        ]


# Global instance
chat_service = ChatService()