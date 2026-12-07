# VidyaMitra – The Intelligent Career Agent

AI-Powered Resume Evaluator, Trainer & Career Planner built with **React**, **FastAPI**, **SQLite (`sqlite3`)**, **GroqCloud**, **Hugging Face Embeddings (`all-MiniLM-L6-v2`)**, **LangChain**, and **ChromaDB**.

---

## System Architecture

```mermaid
flowchart LR
    UI["React + Vite Frontend (Vercel)"] -->|"HttpOnly Cookies + CSRF"| API["FastAPI REST API (Render)"]
    API -->|"sqlite3 + Parameterized SQL"| DB["SQLite (vidyamitra.db)"]
    API -->|"PDF/DOCX Extraction"| DOC["pypdf + python-docx"]
    API -->|"All-MiniLM-L6-v2"| EMB["Hugging Face Embeddings"]
    EMB -->|"Persistent Vectors"| VEC["ChromaDB (vector_storage/chroma_db)"]
    API -->|"Structured JSON & Chat"| LLM["GroqCloud LLM"]
    API -->|"OTP Interface"| SMS["test_local (Dev) / MSG91 OTP Widget (Live Verified)"]
```

## End-to-End Student Workflow

```mermaid
flowchart TD
    R["Register + Mobile OTP"] --> L["Login (HttpOnly JWT + Refresh Rotation)"]
    L --> P["Student Profile & Skills"]
    P --> U["Resume Upload (PDF/DOCX)"]
    U --> E["AI Resume Evaluation (GroqCloud)"]
    E --> G["Skill Gap Analysis"]
    G --> I["AI Interview Trainer & Mock Sessions"]
    I --> C["AI Career Planner & Learning Tasks"]
    C --> T["Progress Tracker & Dashboard"]
    G --> A["RAG AI Career Assistant (ChromaDB + GroqCloud)"]
```

## Database ER Overview (Schema v4)

```mermaid
erDiagram
    users ||--o| student_profiles : owns
    users ||--o{ resumes : uploads
    resumes ||--o{ resume_analyses : evaluated_by
    users ||--o{ skills : has
    users ||--o{ skill_gaps : analyzes
    users ||--o{ interview_sessions : takes
    interview_sessions ||--o{ interview_answers : contains
    users ||--o{ career_plans : generates
    career_plans ||--o{ learning_tasks : tracks
    users ||--o{ chat_history : chats
    users ||--o{ otp_verifications : verifies
    users ||--o{ auth_sessions : authenticates
```

---

## Folder Structure

```text
VidyaMitra/
├── frontend/                  # React + Vite + Recharts + Vitest UI (Midnight Aurora theme, vercel.json)
│   ├── src/components/        # Layout, MidnightAuroraAssets, LoadingSkeleton, FormattedContent, charts/AnalyticsCharts
├── backend/                   # FastAPI REST API, sqlite3 database, AI & RAG services
├── knowledge_base/            # Curated career documents for ChromaDB ingestion
├── vector_storage/            # Local ChromaDB persistent storage (gitignored)
├── tests/                     # Pytest suite (isolated temp DBs & mocked external APIs)
├── render.yaml                # Render deployment blueprint (persistent disk + single instance)
├── PROJECT_PROGRESS.md        # Milestone & test checkpoint tracker
├── .gitignore
└── README.md
```

---

## Local Setup & Execution

### 1. Backend Setup
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip==26.3
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

### 2. Local Development OTP Verification (`SMS_PROVIDER=test_local`)
During local development, `SMS_PROVIDER=test_local` writes expiring 6-digit test OTPs to gitignored `backend/.dev_otp_outbox.json`. Read the latest OTP locally with:
```powershell
.\backend\venv\Scripts\python.exe backend\app\services\dev_otp_reader.py
```

### 3. Frontend Setup
```powershell
cd frontend
npm install
copy .env.example .env
npm run dev
```

### 4. Automated Testing
```powershell
# Backend (uses isolated temp SQLite DBs & mocked AI/SMS providers)
.\backend\venv\Scripts\python.exe -m pytest -v

# Frontend (Vitest + React Testing Library)
cd frontend
npm test
npm run build
```

---

## API Endpoints Summary

- **Health:** `GET /`, `GET /api/health`, `GET /api/health/db`
- **Auth:** `GET /api/auth/otp-config`, `GET /api/auth/csrf`, `POST /api/auth/register`, `POST /api/auth/send-otp`, `POST /api/auth/otp-dispatched`, `POST /api/auth/otp-dispatch-failed`, `POST /api/auth/verify-otp`, `POST /api/auth/login`, `POST /api/auth/refresh`, `POST /api/auth/logout`, `POST /api/auth/forgot-password`, `POST /api/auth/reset-password`, `GET /api/auth/me`
- **Profile & Dashboard:** `GET/PATCH /api/profile`, `GET /api/profile/completion`, `GET/POST /api/profile/skills`, `DELETE /api/profile/skills/{id}`, `GET /api/dashboard`, `GET /api/progress`
- **Resumes & Skills:** `POST /api/resumes/upload`, `GET /api/resumes`, `GET /api/resumes/{id}`, `DELETE /api/resumes/{id}`, `POST /api/resumes/{id}/analyze`, `GET /api/resumes/{id}/report`, `GET /api/resumes/reports/all`, `GET /api/skills`, `POST /api/skills/analyze`, `GET /api/skills/gaps`
- **Interview, Career & RAG Assistant:** `POST /api/interview/start`, `POST /api/interview/answer`, `GET /api/interview/history`, `POST /api/career/roadmap`, `GET /api/career/plans`, `PATCH /api/career/tasks/{id}`, `POST /api/knowledge/index`, `GET /api/knowledge/documents`, `POST /api/knowledge/search`, `POST /api/assistant/chat`, `GET/DELETE /api/assistant/history`

---

## Deployment & Pending External Integrations (Phase 21)

- **GroqCloud (`GROQ_API_KEY`):** Required in `backend/.env` (or Render env vars) for live AI resume evaluation, skill gaps, mock interviews, career plans, and assistant responses.
- **MSG91 Live SMS OTP Integration (Live Verified via OTP Widget):**
  - **Active Widget Mode (`SMS_PROVIDER=msg91_widget`):** Uses MSG91's official Web SDK (`https://verify.msg91.com/otp-provider.js` via `frontend/src/services/msg91Widget.js`, `captchaRenderId` visible CAPTCHA, SMS-only retry channel `'11'`, and confirmed-dispatch cooldown tracking via `/api/auth/otp-dispatched` & `/api/auth/otp-dispatch-failed`) paired with mandatory server-side JWT token verification (`POST https://control.msg91.com/api/v5/widget/verifyAccessToken`), mobile-number matching, and SQLite replay protection (`consumed_widget_tokens`, schema v5). Configure `SMS_PROVIDER=msg91_widget`, `DEV_SMS_OUTBOX_ENABLED=False`, `MSG91_WIDGET_ID`, `MSG91_WIDGET_TOKEN_AUTH`, and private `MSG91_AUTH_KEY` in `backend/.env` (never expose `MSG91_AUTH_KEY` in frontend code or `.env` files).
  - **DLT SendOTP API (`SMS_PROVIDER=msg91`):** Implemented in `Msg91SMSProvider` (`backend/app/services/sms_service.py`) for accounts with an approved DLT template (`MSG91_TEMPLATE_ID`).
  - **Local Dev & Tests (`SMS_PROVIDER=test_local`):** Preserved for development and automated tests (`test_local` is rejected in `APP_ENV=production`).
  - **Remaining Production Considerations:** Update MSG91 AuthKey IP whitelists for the production backend outbound IPs (Render), add the production frontend origin (Vercel/custom domain) to MSG91 CAPTCHA/widget allowed domains, and ensure MSG91 SMS credits remain funded.
- **Render + Vercel Persistence & Cookies:**
  - Render free filesystems are ephemeral; mount a persistent disk at `/var/data` (`render.yaml`) with `numInstances: 1` for SQLite, uploads, and ChromaDB.
  - Because `.vercel.app` and `.onrender.com` are cross-site, use a same-site custom domain (e.g., `app.yourdomain.com` + `api.yourdomain.com`) or reverse proxy so `SameSite=Lax` `HttpOnly` cookies work cleanly.

## Known Upstream Warnings

- **FastAPI OpenTelemetry (`opentelemetry._logs` DeprecationWarning):** `fastapi==0.165.1` imports `opentelemetry._logs` in `fastapi/telemetry/_api.py`, which `opentelemetry-api==1.46.1` deprecated in favor of `opentelemetry.logs`. Preserved unsuppressed; zero runtime impact.
