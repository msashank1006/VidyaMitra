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

## Database Architecture (Phase 6 – SQLite)

VidyaMitra uses Python's built-in `sqlite3` module (`backend/app/database/`) with:
- **Configuration:** `DATABASE_PATH` (default `vidyamitra.db`) and `DB_BUSY_TIMEOUT_MS` (default `5000`) in `backend/.env`. Relative paths resolve against `backend/` regardless of terminal working directory.
- **Connection & Safety:** Every connection enables `PRAGMA foreign_keys = ON`, `PRAGMA busy_timeout = 5000`, and `PRAGMA journal_mode = WAL` (Write-Ahead Logging improves local read/write concurrency). All SQL queries use parameterized `?` placeholders and explicit `BEGIN`/`COMMIT`/`ROLLBACK` transactions.
- **Initialization & Migrations:** FastAPI's `lifespan` calls `initialize_database()` on startup, tracking schema versions in `schema_migrations`. Migrations are idempotent and wrapped in transactions so failed updates roll back cleanly.
- **Health Endpoints:**
  - `GET /api/health` verifies database readiness internally via `SELECT 1` while preserving the standard health JSON contract.
  - `GET /api/health/db` reports dedicated SQLite readiness (`status`, `database`, `schema_version`) without exposing file paths or SQL.
- **12 Application Tables:** `users`, `student_profiles`, `resumes`, `resume_analyses`, `skills`, `skill_gaps`, `interview_sessions`, `interview_answers`, `career_plans`, `learning_tasks`, `chat_history`, `otp_verifications` (plus `schema_migrations`).
- **Cross-User Ownership & JSON Checks:** Composite foreign keys (`(resume_id, user_id)`, `(session_id, user_id)`, `(plan_id, user_id)`) and `skills` ownership triggers prevent cross-user parent references, while `CHECK (json_valid(...))` and `validate_json_text()` enforce JSON integrity.
- **Phase 7 Auth & OTP Storage Contract:** Plaintext passwords and OTPs are never stored; Phase 7 will store Argon2/bcrypt password hashes in `users.password_hash` and keyed HMAC-SHA256 OTP digests in `otp_verifications.otp_hash` with 5-minute expiration, max 5 attempts, resend cooldowns, and single-use `is_consumed` enforcement.

### Testing & Troubleshooting
```powershell
.\backend\venv\Scripts\python.exe -m pytest -v
```
- **Database locked error:** Ensure no external SQLite browser holds an exclusive write lock; `DB_BUSY_TIMEOUT_MS` can be increased if needed.
- **Deployment (Render):** Mount a persistent disk and set `DATABASE_PATH=/var/data/vidyamitra.db` on a single backend instance (Render's default filesystem is ephemeral).

## Known Upstream Warnings

- **FastAPI OpenTelemetry (`opentelemetry._logs` DeprecationWarning):**
  - **Cause:** `fastapi==0.165.1` (latest at time of setup) imports `opentelemetry._logs` in `fastapi/telemetry/_api.py`, which `opentelemetry-api==1.46.1` deprecated in favor of `opentelemetry.logs`.
  - **Impact:** None on runtime behavior or API correctness; appears only in `pytest` warning output.
  - **Resolution:** Preserved without suppression; will resolve naturally when FastAPI updates its telemetry import in a future release.

