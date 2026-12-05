# VidyaMitra – The Intelligent Career Agent

AI-Powered Resume Evaluator, Trainer & Career Planner.

## Overview

VidyaMitra is a Generative AI career mentoring platform built with:
- **Frontend:** React (Vite)
- **Backend:** Python + FastAPI
- **Database:** SQLite + SQLAlchemy
- **AI Engine:** GroqCloud LLM
- **Embeddings & RAG:** Hugging Face Sentence Transformers + LangChain + ChromaDB

## Project Structure

```text
VidyaMitra/
├── frontend/          # React user interface
├── backend/           # FastAPI REST API, database models, AI & RAG services
├── knowledge_base/    # Trusted career documents for RAG ingestion
├── vector_storage/    # Local ChromaDB persistent vector store
├── tests/             # Pytest test suite
├── .gitignore
└── README.md
```

## Local Setup (Phase 3)

### Prerequisites
- Python 3.10+
- Node.js 18+ and npm
- Git

### Backend Virtual Environment
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip==26.3
pip install -r requirements.txt
```

### Environment Variables
Copy `backend/.env.example` to `backend/.env` and fill in values as each integration phase begins. Never commit `.env` to Git.

## Known Upstream Warnings

- **FastAPI OpenTelemetry (`opentelemetry._logs` DeprecationWarning):**
  - **Cause:** `fastapi==0.165.1` (latest at time of setup) imports `opentelemetry._logs` in `fastapi/telemetry/_api.py`, which `opentelemetry-api==1.46.1` deprecated in favor of `opentelemetry.logs`.
  - **Impact:** None on runtime behavior or API correctness; appears only in `pytest` warning output.
  - **Resolution:** Preserved without suppression; will resolve naturally when FastAPI updates its telemetry import in a future release.

