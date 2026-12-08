# VidyaMitra – The Intelligent Career Agent

AI-Powered Resume Evaluator, Trainer & Career Planner built with **React**, **FastAPI**, **SQLite (`sqlite3`)**, **GroqCloud**, **Hugging Face Embeddings (`all-MiniLM-L6-v2`)**, **LangChain**, and **ChromaDB**.

---

## System Architecture

```mermaid
flowchart LR
    UI["React + Vite Frontend (Vercel)"] -->|"/api/* Same-Origin Proxy + CSRF"| API["FastAPI REST API (Render)"]
    API -->|"sqlite3 / Turso libSQL (Hrana v2)"| DB["SQLite (Local) / Turso (Production)"]
    API -->|"PDF/DOCX Extraction"| DOC["pypdf + python-docx"]
    API -->|"Local MiniLM / HF Inference / Hash Fallback"| EMB["Embeddings Pipeline"]
    EMB -->|"ChromaDB (Local) / Lightweight KB (512 MB)"| VEC["Knowledge Retrieval"]
    API -->|"Structured JSON & Chat"| LLM["GroqCloud LLM"]
    API -->|"OTP Interface"| SMS["test_local (Dev) / MSG91 OTP Widget (Live)"]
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

## Database ER Overview (Schema v8)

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
├── frontend/                  # React + Vite + Recharts + Vitest UI (Complete Midnight Aurora UI, 3-state sidebar, vercel.json /api/* proxy)
│   ├── src/components/        # Layout, AuroraPageHeader, AuroraModal, CodeEditor (CM6), ProfileAvatar, AccountDropdown, MidnightAuroraAssets, LoadingSkeleton, FormattedContent, charts/AnalyticsCharts
├── backend/                   # FastAPI REST API, sqlite3 + Turso Hrana v2 adapter, AI & RAG services
│   ├── requirements.txt       # Full local dev dependencies (including ChromaDB & sentence-transformers)
│   └── requirements-render.txt # Lean 512 MB RAM production dependencies for Render Free
├── knowledge_base/            # Curated career documents for ChromaDB / lightweight retrieval
├── vector_storage/            # Local ChromaDB persistent storage (gitignored)
├── tests/                     # Pytest suite (isolated temp DBs & mocked external APIs)
├── render.yaml                # Render Free blueprint (requirements-render.txt, /tmp ephemeral paths, MSG91 Widget)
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
- **Profile & Dashboard:** `GET/PATCH /api/profile`, `GET /api/profile/completion`, `POST/GET/DELETE /api/profile/avatar`, `GET /api/profile/avatar/{user_id}`, `GET/POST /api/profile/skills`, `DELETE /api/profile/skills/{id}`, `GET /api/dashboard`, `GET /api/progress`
- **Resumes & Skills:** `POST /api/resumes/upload`, `GET /api/resumes`, `GET /api/resumes/{id}`, `DELETE /api/resumes/{id}`, `POST /api/resumes/{id}/analyze`, `GET /api/resumes/{id}/report`, `GET /api/resumes/reports/all`, `GET /api/skills`, `POST /api/skills/analyze`, `GET /api/skills/gaps`
- **Interview, Career & RAG Assistant:** `POST /api/interview/start`, `GET /api/interview/capabilities`, `POST /api/interview/sessions/{id}/consent`, `POST /api/interview/sessions/{id}/system-check`, `POST /api/interview/sessions/{id}/begin`, `POST /api/interview/sessions/{id}/transcribe`, `POST /api/interview/sessions/{id}/spoken-answer`, `POST /api/interview/sessions/{id}/hybrid-answer`, `POST /api/interview/sessions/{id}/skip`, `POST /api/interview/sessions/{id}/events`, `POST /api/interview/sessions/{id}/complete`, `POST /api/interview/sessions/{id}/cancel`, `POST /api/interview/sessions/{id}/reassess`, `GET /api/interview/sessions/{id}/report`, `DELETE /api/interview/sessions/{id}`, `POST /api/interview/answer`, `GET /api/interview/history`, `POST /api/career/roadmap`, `GET /api/career/plans`, `PATCH /api/career/tasks/{id}`, `POST /api/knowledge/index`, `GET /api/knowledge/documents`, `POST /api/knowledge/search`, `POST /api/assistant/chat`, `GET/DELETE /api/assistant/history`

---

## Smart Video, Voice & Hybrid Coding Interview Architecture (Phases 22–29)

- **Three Interview Modes & Hybrid Answer Formats:** `Text Interview`, `AI Voice Interview` (audio + Groq Whisper STT), and `AI Proctored Video Interview` (camera, microphone, fullscreen, local MediaPipe FaceDetector, guided 360° room check, and browser monitoring) with question-specific formats (`voice_explanation`, `typed_explanation`, `code_or_algorithm`, `voice_with_code`, `sql_query_with_explanation`, `pseudocode_with_explanation`).
- **Integrated CodeMirror 6 Editor (`frontend/src/components/CodeEditor.jsx`):** Supports Python, Java, C, C++, JavaScript, SQL, Pseudocode, and Plain Text algorithms with syntax highlighting, line numbers, auto-indentation, bracket matching, undo/redo, clear confirmation, expandable view inside fullscreen, and zero AI completion/hints. Drafts persist locally during recoverable interruptions.
- **Audio Contamination Safeguards & Controlled Retry:** Enforces strict `Speaking` → `Clearing Audio Buffer` (`350ms` cooldown) → `Ready` → `Listening` → `Processing` transitions, binds capture buffers per question ID, enables browser echo cancellation/noise suppression/auto-gain control, warns with headphone guidance if speaker feedback occurs during TTS playback, flags suspected question echoes (`<= 15` cap pending review), and preserves `original_transcript` alongside `reassessment_history`.
- **Semantic Evaluation & Non-Executing Code Review (`backend/app/services/interview_evaluator.py`):** Evaluates conceptual meaning, partial credit, alternative valid approaches, complexity, bugs, and edge cases using weighted rubrics without double-counting, using Hugging Face embeddings strictly as supplementary similarity context. Code and SQL undergo read-only static inspection and AI code review only (`reviewed_not_executed`) — arbitrary student code or SQL is never executed on FastAPI or SQLite (an isolated execution container would be required if runtime execution is added later).
- **Speech-to-Text (`backend/app/ai/groq_stt.py`):** Uses GroqCloud `/v1/audio/transcriptions` with configurable `GROQ_STT_MODEL_ID` (default `whisper-large-v3-turbo`, supporting `webm`, `wav`, `mp3`, `m4a`, `ogg`, `flac`, max `15 MB` per answer) and guaranteed temporary audio cleanup after transcription.
- **Local Computer Vision (`frontend/src/services/faceMonitor.js`):** Lazy-loads `@mediapipe/tasks-vision` (Apache 2.0) in the browser via WebAssembly/GPU. Zero raw video frames are sent externally, and no facial biometric templates or identities are stored.
- **Privacy & Monitoring Boundaries:** Explicit student consent is required before audio capture, external transcription, or camera/browser monitoring. Browser-based monitoring (`visibilitychange`, `blur`, `fullscreenchange`, clipboard/track events) is debounced and stored strictly as informational session observations — never reducing technical or communication scores and never claiming to detect external devices or OS shortcuts.

---

## Deployment & Pending External Integrations (Phase 21)

- **GroqCloud (`GROQ_API_KEY`):** Required in `backend/.env` (or Render env vars) for live AI resume evaluation, skill gaps, mock interviews, career plans, and assistant responses.
- **MSG91 Live SMS OTP Integration (Live Verified via OTP Widget):**
  - **Active Widget Mode (`SMS_PROVIDER=msg91_widget`):** Uses MSG91's official Web SDK (`https://verify.msg91.com/otp-provider.js` via `frontend/src/services/msg91Widget.js`, `captchaRenderId` visible CAPTCHA, SMS-only retry channel `'11'`, and confirmed-dispatch cooldown tracking via `/api/auth/otp-dispatched` & `/api/auth/otp-dispatch-failed`) paired with mandatory server-side JWT token verification (`POST https://control.msg91.com/api/v5/widget/verifyAccessToken`), mobile-number matching, and SQLite replay protection (`consumed_widget_tokens`, schema v5). Configure `SMS_PROVIDER=msg91_widget`, `DEV_SMS_OUTBOX_ENABLED=False`, `MSG91_WIDGET_ID`, `MSG91_WIDGET_TOKEN_AUTH`, and private `MSG91_AUTH_KEY` in `backend/.env` (never expose `MSG91_AUTH_KEY` in frontend code or `.env` files).
  - **DLT SendOTP API (`SMS_PROVIDER=msg91`):** Implemented in `Msg91SMSProvider` (`backend/app/services/sms_service.py`) for accounts with an approved DLT template (`MSG91_TEMPLATE_ID`).
  - **Local Dev & Tests (`SMS_PROVIDER=test_local`):** Preserved for development and automated tests (`test_local` is rejected in `APP_ENV=production`).
  - **Remaining Production Considerations:** Configure MSG91 AuthKey IP Security appropriately for Render Free dynamic egress (`74.220.52.0/24`, `74.220.60.0/24` — use a scoped Widget AuthKey without static IP blocking on Free tier or add a static egress NAT/proxy), add the production frontend domain (`vidya-mitra-kappa.vercel.app`) in MSG91 Widget & hCaptcha allowed domains, and ensure MSG91 SMS credits remain funded.
- **Render Free + Vercel Persistence & Cookies:**
  - `backend/requirements-render.txt` omits heavy PyTorch/Chroma binaries to stay within Render Free's 512 MB RAM ceiling (`RAG_BACKEND=auto` + `EMBEDDING_PROVIDER=auto` fall back cleanly to lightweight retrieval and HF Inference/hashed embeddings).
  - Because Render Free filesystems are ephemeral, configure `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` on Render so `TursoHttpConnection` persists all schema `v8` tables over Turso Hrana v2 (`/v2/pipeline`) instead of container-local SQLite.
  - [frontend/vercel.json](frontend/vercel.json) rewrites `/api/(.*)` to Render so Vercel serves frontend and `/api/*` requests same-origin with first-party `SameSite=Lax` `HttpOnly` cookies and seamless CSRF token delivery.

## Known Upstream Warnings

- **FastAPI OpenTelemetry (`opentelemetry._logs` DeprecationWarning):** `fastapi==0.165.1` imports `opentelemetry._logs` in `fastapi/telemetry/_api.py`, which `opentelemetry-api==1.46.1` deprecated in favor of `opentelemetry.logs`. Preserved unsuppressed; zero runtime impact.
