# 🚀 CodeOrbit AI
**AI-Powered Repository Intelligence Assistant**  
*Understand any GitHub repository in minutes, not hours.*

![Python](https://img.shields.io/badge/Python-3.9%2B-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-LLaMA_3-orange)
![License](https://img.shields.io/badge/License-MIT-green)

> 🏆 **Built for the IBM Bob × lablab.ai Hackathon**

🌐 **Live Demo:** [CodeOrbit AI Web App](https://codeorbitai-m9a9nhiwbqk3elue96bzcd.streamlit.app/)

---

## 🎯 Problem Statement
Developers spend countless hours trying to navigate unfamiliar codebases. Whether it is onboarding onto a new team, hunting down specific logic, or writing documentation from scratch, manual code exploration slows down productivity. Existing AI coding assistants are great at generating snippets, but they often lack **deep, repository-wide architectural context**.

## 💡 Our Solution
**CodeOrbit AI** bridges the gap between raw source code and human understanding. By combining static code analysis, local vector embeddings, and ultra-fast LLM inference via Groq, CodeOrbit AI lets you:
* ✅ **Analyze** any public GitHub repository structure and tech stack in seconds.
* ✅ **Explore** files with an interactive file tree, search filter, and syntax-highlighted previewer.
* ✅ **Chat** with your codebase using Retrieval-Augmented Generation (RAG) with exact file and line citations.
* ✅ **Generate** automated architectural summaries and beginner-friendly onboarding explanations.

---

## ✨ Key Features

### 🔍 Repository Analysis & Visual Explorer
* **Deep Cloning & Parsing:** Clones any public GitHub branch and extracts file counts, lines of code, repository size, and entry points.
* **Tech Stack Detection:** Automatically identifies programming languages, frameworks, and developer tools, complete with interactive Plotly visualizations.
* **Interactive File Tree:** Search and filter files by name or extension, inspect important files, and preview syntax-highlighted code directly in the UI.

### 🧠 Automated AI Insights
* **Project Overview & Architecture:** Generates a high-level summary of how the repository works under the hood.
* **Complexity Estimation & Key Modules:** Highlights core modules and evaluates overall project complexity.
* **Beginner Onboarding:** Translates complex technical architectures into plain, easy-to-understand explanations for new contributors.

### 💬 Context-Aware Repository Chat (RAG)
* **Natural Language Q&A:** Ask questions like *"Where is authentication implemented?"* or *"How does routing work?"*
* **Smart Suggestions:** One-click suggested questions tailored to the analyzed repository.
* **Source Attribution:** Every AI answer includes expandable source cards showing the exact file path, line numbers, relevance score, and code preview.

---

## 🏗️ System Architecture

```text
┌───────────────────────────┐
│       Streamlit UI        │  ◄── Interactive Dashboard, File Explorer & Chat
└─────────────┬─────────────┘
              │ HTTP / REST
              ▼
┌───────────────────────────┐
│      FastAPI Backend      │  ◄── Repository Analysis, Caching & RAG Pipeline
└─────────────┬─────────────┘
              │
    ┌─────────┼─────────┬──────────────────┐
    ▼         ▼         ▼                  ▼
┌────────┐ ┌──────┐ ┌───────────┐ ┌────────────────┐
│ GitHub │ │FAISS │ │ Sentence  │ │   Groq API     │
│  Repo  │ │Vector│ │Transformer│ │   (LLaMA 3)    │
│ Cloning│ │Store │ │(Local Emb)│ │   Inference    │
└────────┘ └──────┘ └───────────┘ └────────────────┘
---

## 🛠️ Tech Stack

* **Frontend:** Streamlit, Plotly
* **Backend:** FastAPI, Uvicorn, Python 3.9+
* **AI & Vector Search:** Groq API (LLaMA 3), FAISS (Vector Similarity Search), Sentence-Transformers / PyTorch (Local Embeddings)
* **Deployment:** Streamlit Community Cloud (Frontend) & Render (Backend)

---

## 🚀 Quick Start (Local Setup)

### Prerequisites
* Python 3.9 or higher
* Git installed on your machine
* A free API key from [Groq Console](https://console.groq.com/keys)

### 1. Clone the Repository
```bash
git clone [https://github.com/Rakshitha-M-R05/Code_Orbit_AI.git](https://github.com/Rakshitha-M-R05/Code_Orbit_AI.git)
cd Code_Orbit_AI