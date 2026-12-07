# VidyaMitra Project Progress

| Phase | Title | Status | Commit | Notes |
| :--- | :--- | :--- | :--- | :--- |
| 1–3 | Planning, Architecture & Env Setup | Done | `907add9` | Python venv, `.gitignore`, `README.md` |
| 4 | React Frontend Foundation | Done | `62507b0` | 17 pages, navy/purple theme, responsive layout |
| 5 | FastAPI Backend Foundation | Done | `ca1cbd8` | Health, CORS, logging, Swagger, `pip` maintenance (`98e64cf`) |
| 6 | SQLite Database Integration | Done | `8f1f7b4` | Built-in `sqlite3`, 12 tables, schema v2, ownership guards |
| 7 | Authentication & SMS OTP | Done | `1bfa9bb` | Argon2id, PyJWT, HttpOnly cookies, CSRF, `test_local` outbox |
| 8 | Student Dashboard & Profile | Done | `3addf9f` | Schema v4, `/api/profile`, `/api/dashboard`, autocomplete |
| 9 | Resume Upload & Extraction | Done | `134f309` | PDF/DOCX validation, `pypdf` & `python-docx` extraction |
| 10 | GroqCloud AI Resume Evaluation | Done | `8d3f952` | GroqCloud client, Pydantic report schema; live verified with `openai/gpt-oss-120b` (`2610bec`) |
| 11 | Skill Gap Analysis | Done | `3ed7216` | Verified skills vs role comparison, `skill_gaps` persistence; live verified |
| 12 | Hugging Face Embeddings | Done | `3d38ce2` | `sentence-transformers/all-MiniLM-L6-v2`, token-aware chunking; live verified |
| 13 | LangChain & ChromaDB RAG | Done | `3d38ce2` | 4 curated knowledge docs, idempotent ChromaDB ingestion & retrieval; live verified |
| 14 | AI Career Assistant | Done | `3d38ce2` | RAG chat, citations, `chat_history` persistence; live verified |
| 15 | AI Interview Trainer | Done | `3d38ce2` | Technical/HR/Behavioral/DSA mock interviews & rubric evaluation; live verified |
| 16 | AI Career Planner | Done | `3d38ce2` | Personalized roadmaps & interactive `learning_tasks`; live verified |
| 17 | Progress Tracker | Done | `3d38ce2` | Weighted preparation score & real SQLite history; live verified |
| 18–20 | Integration, Security Audit & Docs | Done | `3d38ce2` | Full `pytest` + `Vitest` + `vite build` + Mermaid `README.md` |
| 21 | Deployment & Live MSG91 SMS | Live SMS Verified | `3d38ce2` | `render.yaml`, `frontend/vercel.json`, `Msg91SMSProvider`, and MSG91 OTP Widget Web SDK + CAPTCHA + server-side `verifyAccessToken` (`schema v5`) live verified; cloud deploy pending |

## Latest Verification Checkpoint

- **Git Branch & Model Fix:** `main` (`2610bec` updated default `GROQ_MODEL_ID` to `openai/gpt-oss-120b`; `397b5bc` checkpointed live AI verification; `7dc031d` hardened `/api/knowledge/index`).
- **Backend Tests (`pytest -v`):** 50 passed, 0 failed (including `Msg91SMSProvider`, MSG91 OTP Widget security/replay/mismatch/expiry, and confirmed-dispatch cooldown tests; 1 expected upstream FastAPI OpenTelemetry deprecation warning).
- **Frontend Tests (`Vitest`):** 13 passed across 2 test files (`auth.test.jsx`, `dashboard_profile.test.jsx`), including MSG91 OTP Widget `sendOtp`, SMS-only `retryOtp('11')`, `verifyOtp`, `captchaRenderId` mounting, and failed-dispatch cooldown checks.
- **Live Manual MSG91 SMS Verification:** Verified real mobile SMS OTP delivery, CAPTCHA rendering, resend cooldown, registration activation, and password recovery on `localhost` with MSG91 AuthKey IP Security enabled (`verifyAccessToken` + SQLite `consumed_widget_tokens` replay protection).
- **Frontend Production Build (`vite build`):** Passed cleanly (`dist/`).
- **Dependency & Security Audits:** `pip check` (`No broken requirements found.`); `npm audit --audit-level=moderate` (`0 vulnerabilities`). Previously verified OSV (`api.osv.dev`) audit of `139` installed Python distributions found `138` clean and `1` affected package (`chromadb==1.5.9`, mitigated locally via in-process `PersistentClient` with no exposed ChromaDB HTTP server).
- **Database Integrity & Concurrency:** SQLite `vidyamitra.db` schema version `5` (added `consumed_widget_tokens` replay-prevention table); `db_transaction()` uses `BEGIN IMMEDIATE;` to eliminate `SHARED -> RESERVED` upgrade `SQLITE_BUSY` deadlocks under concurrent writes.
- **Live E2E AI Verification (Synthetic User, Cleaned Up):** Auth (`register`/`verify-otp`/`login`/`csrf`), resume upload, GroqCloud resume evaluation (`openai/gpt-oss-120b`, score `49`), GroqCloud skill gap analysis, Hugging Face embeddings + ChromaDB indexing/search (`2` results), RAG assistant chat, interview trainer (`1` session), career planner (`4` tasks), and progress tracker all returned `HTTP 200/201`.
- **Security Secret Rotation & Knowledge Indexing Hardening:** `JWT_SECRET_KEY`, `OTP_HMAC_SECRET`, and `CSRF_SECRET` rotated in `backend/.env` (Git-ignored) with `3` sessions revoked; `POST /api/knowledge/index` restricted via `require_knowledge_admin` (local host + `X-Knowledge-Admin-Token` when enabled, `403` for ordinary students) alongside CLI (`python -m app.rag.knowledge_rag`) and optional startup ingestion (`AUTO_INDEX_KNOWLEDGE_ON_STARTUP`), while preserving ChromaDB retrieval and RAG assistant chat.

## Remaining Tasks & Limitations

1. When deploying to Render/Vercel, update the MSG91 AuthKey IP whitelist for Render's outbound IP addresses (or configure static outbound IPs), authorize the production frontend domain for MSG91 CAPTCHA/widget checks, and set `SMS_PROVIDER=msg91_widget` with `DEV_SMS_OUTBOX_ENABLED=False` and production secrets.
2. Live SMS delivery relies on MSG91 Widget availability (`https://verify.msg91.com/otp-provider.js` and `https://control.msg91.com/api/v5/widget/verifyAccessToken`) and sufficient MSG91 account credits.
3. Deploy backend (`render.yaml`) and frontend (`frontend/vercel.json`) with production environment secrets, `COOKIE_SECURE=True`, and same-site domain / CORS origins when ready.
