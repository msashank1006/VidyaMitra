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

## Authentication & SMS OTP Architecture (Phase 7)

- **Password Hashing:** `argon2-cffi` (Argon2id, `time_cost=3`, `memory_cost=65536 KiB`, `parallelism=4`) executed via bounded worker threads (`CapacityLimiter(4)`). Minimum 12 chars, max 128 chars, Unicode & spaces allowed, common passwords rejected.
- **OTP Security:** Cryptographically random 6-digit codes (`secrets.randbelow`), 5-minute expiration, 5 max attempts per challenge, 60s resend cooldown, 3 resends per 15-minute window, single-use atomic consumption, and context-bound keyed HMAC-SHA256 digests (`OTP_HMAC_SECRET`).
- **JWT & Sessions:** Short-lived HS256 JWT access tokens (15 min) + opaque SHA-256-hashed refresh tokens (7 days) stored in `auth_sessions` with refresh token rotation and reuse detection (revoking the entire session family).
- **Cookies & CSRF:** Tokens are stored in `HttpOnly` cookies (`vidyamitra_access` on `/api`, `vidyamitra_refresh` on `/api/auth`), never in `localStorage`/`sessionStorage`. State-changing requests validate `Origin` and `X-CSRF-Token` against `vidyamitra_csrf`.
- **SMS Abstraction & Test Mode:** `SMSProvider` interface in `backend/app/services/sms_service.py`. Automated tests use `FakeSMSProvider`; local dev uses `SMS_PROVIDER=test_local` (rejected automatically in `APP_ENV=production`) which writes expiring test OTPs to gitignored `backend/.dev_otp_outbox.json`. Run `.\backend\venv\Scripts\python.exe backend\app\services\dev_otp_reader.py` in a local terminal to read the latest test OTP.
- **Mandatory Pending Task Before Public Production Deployment (MSG91):** Real SMS OTP delivery using **MSG91** is intentionally deferred until final deployment preparation to avoid development expenses. Before public production launch:
  1. Complete MSG91 account verification and DLT entity/header/template registration (or configure MSG91 OTP Widget/default routing).
  2. Implement the `Msg91SMSProvider` adapter behind `SMSProvider` and set `SMS_PROVIDER=msg91`, `DEV_SMS_OUTBOX_ENABLED=False`, `MSG91_AUTH_KEY`, `MSG91_TEMPLATE_ID`, and `MSG91_SENDER_ID` in production environment variables.
  3. Production startup (`Settings.validate_security_config()`) intentionally rejects `test_local`, `fake`, or `DEV_SMS_OUTBOX_ENABLED=True` so insecure test SMS settings can never run in production.
- **Production Deployment Note (Vercel + Render):** Because separate `.vercel.app` and `.onrender.com` domains are cross-site, use a same-site custom domain (e.g., `app.yourdomain.com` + `api.yourdomain.com`) or reverse proxy so `SameSite=Lax` `HttpOnly` cookies work cleanly without weakening security.
- **Recovery Limitation:** SMS-based password recovery carries inherent SIM-swap/carrier interception risks; users are never auto-logged in after reset and all existing sessions are revoked.

## Student Dashboard & Profile (Phase 8)

- **Profile Management (`GET/PATCH /api/profile`, `GET /api/profile/completion`, `GET/POST /api/profile/skills`, `DELETE /api/profile/skills/{id}`):**
  - Stores personal, academic, and career fields in `student_profiles` (migration `v4`) and normalized skills in `skills`.
  - Enforces read-only verified email/mobile, safe `http://`/`https://` URL validation, academic score scale bounds, CSRF protection, and strict per-user ownership.
- **Personalized Dashboard (`GET /api/dashboard`):**
  - Aggregates real SQLite counts, latest resume score (if available), profile completion percentage, and chronological activity from stored records without fake data.

## Known Upstream Warnings

- **FastAPI OpenTelemetry (`opentelemetry._logs` DeprecationWarning):**
  - **Cause:** `fastapi==0.165.1` (latest at time of setup) imports `opentelemetry._logs` in `fastapi/telemetry/_api.py`, which `opentelemetry-api==1.46.1` deprecated in favor of `opentelemetry.logs`.
  - **Impact:** None on runtime behavior or API correctness; appears only in `pytest` warning output.
  - **Resolution:** Preserved without suppression; will resolve naturally when FastAPI updates its telemetry import in a future release.

