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

## Database ER Overview (Schema v9)

```mermaid
erDiagram
    users ||--o| student_profiles : owns
    users ||--o{ resumes : uploads
    resumes ||--o{ resume_analyses : evaluated_by
    users ||--o{ rag_documents : indexes
    resumes ||--o{ rag_documents : links_to
    rag_documents ||--o{ rag_document_chunks : splits_into
    users ||--o{ assistant_conversations : creates
    assistant_conversations ||--o{ chat_history : contains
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
- **Interview, Career & Private Document RAG Assistant:** `POST /api/interview/start`, `GET /api/interview/capabilities`, `POST /api/interview/sessions/{id}/consent`, `POST /api/interview/sessions/{id}/system-check`, `POST /api/interview/sessions/{id}/begin`, `POST /api/interview/sessions/{id}/transcribe`, `POST /api/interview/sessions/{id}/spoken-answer`, `POST /api/interview/sessions/{id}/hybrid-answer`, `POST /api/interview/sessions/{id}/skip`, `POST /api/interview/sessions/{id}/events`, `POST /api/interview/sessions/{id}/complete`, `POST /api/interview/sessions/{id}/cancel`, `POST /api/interview/sessions/{id}/reassess`, `GET /api/interview/sessions/{id}/report`, `DELETE /api/interview/sessions/{id}`, `POST /api/interview/answer`, `GET /api/interview/history`, `POST /api/career/roadmap`, `GET /api/career/plans`, `PATCH /api/career/tasks/{id}`, `POST /api/knowledge/index`, `GET /api/knowledge/documents`, `POST /api/knowledge/search`, `POST /api/assistant/documents/upload`, `GET /api/assistant/documents`, `GET /api/assistant/documents/{id}/status`, `POST /api/assistant/documents/{id}/retry`, `DELETE /api/assistant/documents/{id}`, `POST /api/assistant/resumes/{id}/index`, `POST/GET /api/assistant/conversations`, `PATCH/DELETE /api/assistant/conversations/{id}`, `GET /api/assistant/conversations/{id}/messages`, `POST /api/assistant/chat`, `POST /api/assistant/compare-jd`, `GET /api/assistant/chunks/{chunk_uid}`, `POST /api/assistant/evaluation/run`, `GET /api/assistant/evaluation/latest`, `GET /api/assistant/evaluation/export`, `GET/DELETE /api/assistant/history`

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

---

## Private Document-Based Conversational RAG Architecture

### Previous Audit Findings & Root Causes
1. `backend/app/rag/knowledge_rag.py` only embedded 4 static markdown/text guides from `knowledge_base/` into the single public collection `vidyamitra_knowledge`.
2. Uploaded resumes (`POST /api/resumes/upload`) extracted text for evaluation reports, but were never chunked, embedded, or stored in ChromaDB (`rag_documents` / `rag_document_chunks` did not exist).
3. `/api/assistant/chat` injected aggregate numeric counts (`student_context`) into a single generic prompt (`RAG_ASSISTANT_SYSTEM_PROMPT`), falling back to ungrounded `openai/gpt-oss-120b` parametric weights when shared guides did not cover private student details.

### Upgraded Ingestion, Isolation & Retrieval Pipeline

```mermaid
flowchart LR
    U["Upload PDF / DOCX / TXT\nor Index Saved Resume"] --> V["Validation & Page/Text Extraction\n(pypdf / python-docx / UTF-8)"]
    V --> H["SHA-256 content_hash\nDeduplication"]
    H --> C["Section-Aware Chunking\n(LangChain 650 chars / 100 overlap)"]
    C --> E["all-MiniLM-L6-v2\n384-dim Embeddings"]
    E --> DB["SQLite / Turso Schema v9\n(rag_documents + rag_document_chunks)"]
    E --> CH["Isolated ChromaDB Collections\n(private_resumes | private_documents)"]
    Q["Student Query + History"] --> RW["Follow-up Query Contextualization"]
    RW --> RET["Top-K Semantic Retrieval\n($and user_id + authorized doc_ids)"]
    RET --> G["Strict Mode Prompt + Untrusted XML Framing\n(openai/gpt-oss-120b)"]
    G --> CIT["Verified Chunk Citations &\nRetrieval Transparency Inspector"]
```

- **Three Logically Isolated Collections:**
  - `vidyamitra_knowledge`: Shared career preparation guides (Mode 1 & Mode 4 career guidance).
  - `vidyamitra_private_resumes`: Private student resumes keyed strictly by authenticated `user_id` + `resume_id`.
  - `vidyamitra_private_documents`: Private chat uploads (PDF, DOCX, TXT, JDs) keyed strictly by `user_id` + `document_id`.
- **Four Grounded Assistant Modes:** `general` (General Career Assistant), `resume` (Chat with Resume), `documents` (Chat with Documents), and `mentor` (Personalized Career Mentor combining resume chunks, profile, skills, latest resume analysis, and shared knowledge).
- **Document Lifecycle & Self-Healing Ephemeral Persistence:** Tracks `uploading` -> `extracting` -> `chunking` -> `embedding` -> `indexing` -> `ready` / `failed` in `rag_documents`, prevents duplicate embedding work via SHA-256 `content_hash`, supports retrying failed ingestion (`POST /api/assistant/documents/{id}/retry`), removes vectors cleanly on document/resume deletion, and automatically rehydrates empty local/ephemeral Chroma dirs (`/tmp` on Render) from persisted Turso/SQLite `rag_document_chunks` (falling back to lightweight cosine similarity when PyTorch/Chroma are omitted in constrained 512 MB RAM containers).
- **Retrieval & Prompt Engineering Config:** `sentence-transformers/all-MiniLM-L6-v2` (384-d), section-aware splitting (`650` chars / `100` overlap), cosine distance converted as `similarity = 1 - distance` (threshold `0.12`, **Adaptive Hybrid Top-K `RAG_TOP_K=4`** combining `0.66 × cosine + 0.26 × lexical/identifier + 0.08 × section/filename affinity`, Jaccard duplicate filter `>= 0.74`, `0.72 × top_score` pruning, plus cross-document diversity for comparison prompts), broad-summary multi-chunk aggregation, XML breakout sanitization (`[ESCAPED_TAG]` / `[REDACTED_UNTRUSTED_DIRECTIVE]`), deterministic `strict-injection-guard`, strict missing-info refusal without generic fallback, `【n】` -> `[n]` normalization & out-of-range `[ref]` stripping (`sanitize_validated_inline_citations`), dimension/provider consistency guard (never comparing 128-d hash against 384-d MiniLM vectors; automatic version-aware re-indexing on provider upgrades), and validated source citations (`[ref]` + `chunk_uid` + excerpt inspection).

### Measured Synthetic RAG Retrieval, Optimization & Live Evaluation Benchmarks
Evaluated on an expanded **12-document / 45-case** synthetic non-PII corpus (`15` `tuning`, `30` unseen `held_out` across `13` categories) with full Chapter 5–11 tables and `16` `300 DPI` PNG charts archived in [REPORT_RAG_EVALUATION.md](REPORT_RAG_EVALUATION.md) and `evaluation_results/`:

| Stage / Pipeline | Hit Rate | Precision | Recall | MRR | Query Latency |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Before Optimization (`Fixed k=6`, Vector Only, `39` grounded) | 94.87% | 16.67% | 83.33% | 0.7009 | 12.96 ms |
| **After Optimization (`Adaptive Hybrid k<=4`, `39` grounded)** | **100.00%** | **62.82%** | **89.74%** | **0.9017** | **14.69 ms** |
| Generalization Split (`held_out`, `26` grounded) | 100.00% | 62.18% | 92.95% | 0.8718 | 15.07 ms |
| Production Zero-ML Fallback (`lightweight-hash-128 + lexical`) | 92.31% | 51.50% | 80.34% | 0.8013 | 3.65 ms |

- **Live Baseline (`openai/gpt-oss-120b`) vs Document RAG (`15` held-out cases, `144` API requests, `128,389` tokens, `764.47 s`, `0` failed cases, `$0.00` Groq Free Dev tier):** Answer Correctness jumped from **`5.33%` -> `86.00%`** (Judge), Answer Relevance **`22.00%` -> `94.67%`**, Faithfulness **`63.33%` -> `93.33%`**, Unsupported Claims **`20.00%` -> `6.67%`**, and Missing-Info Refusal **`0.00%` -> `100.00%`** (latency `1,137.7 ms` vs `1,727.8 ms`). Actual usage exceeded the `120`-request/`~76.5K`-token estimate due to `11` transient retry attempts (`56` attempted vs `45` succeeded direct calls) and `88` RAGAS NLI calls (`Faithfulness` requires 2 LLM passes/row). Explicit request/token budget guards (`max_api_requests=130`, `max_total_tokens=95000`) now protect future evaluation runs.
- **RAGAS (`ragas==0.4.4`, dev-only via [backend/requirements-eval.txt](backend/requirements-eval.txt)):** Faithfulness `0.5357` (`14/15` valid), Answer Relevancy `0.7513` (`15/15`, `strictness=1`), Context Precision `0.7857` (`14/15`), Context Recall `0.7333` (`15/15`).
- **Free Production Semantic Embeddings on Render Free (`EMBEDDING_PROVIDER=onnx`, `RAG_BACKEND=lightweight`):**
  1. Because Hugging Face free-tier Router inference returned `HTTP 402` (quota exhausted), VidyaMitra now uses **`ONNXEmbeddingProvider`** (`sentence-transformers/all-MiniLM-L6-v2` Apache-2.0, `onnx/model_quint8_avx2.onnx`, `23,046,789` bytes / `21.98 MiB` + `tokenizer.json`, `384-d` attention-mask mean-pooled & L2-normalized) powered by CPU `onnxruntime==1.32.0`, `tokenizers==0.23.3`, and `numpy>=2.2.0,<3.0.0` (`2.5.5` verified locally; supports Python 3.11–3.14 Render wheels, `31` total runtime packages in [backend/requirements-render.txt](backend/requirements-render.txt) — zero PyTorch, SentenceTransformers, or ChromaDB in production).
  2. **Measured Quantization Fidelity & 3-Way Offline Benchmark (`onnx_comparison_report.json`, `12` docs / `39` grounded retrieval cases, `650/100` chars, `Adaptive Hybrid k<=4`):**
     - Cosine alignment vs PyTorch FP32 MiniLM across `6` docs: mean **`0.9883`**, min **`0.9865`** (semantic ordering `0.5846` similar vs `-0.0804` unrelated).
     - **PyTorch FP32 MiniLM:** Hit `100.00%`, Precision `62.82%`, Recall `89.74%`, MRR `0.9017`, Indexing `33,721.41 ms`, Avg Query `209.66 ms`.
     - **Quantized ONNX INT8 MiniLM:** Hit **`100.00%`**, Precision **`63.89%`**, Recall **`89.74%`**, MRR **`0.9316`**, Indexing **`11,890.96 ms`**, Avg Query **`37.20 ms`** (Held-out `26` cases: Hit `100.00%`, Precision `63.78%`, Recall `92.95%`, MRR `0.8974`).
     - **Lightweight Hash-128 Emergency Fallback:** Hit `92.31%`, Precision `51.50%`, Recall `80.34%`, MRR `0.8013`, Avg Query `8.50 ms`.
  3. **Measured Memory & Render Free Note:** Windows OS peak working-set RSS measured via `K32GetProcessMemoryInfo`: **`194.63 MB`** across FastAPI + ONNX cold init (`1,631.6 ms`) + document extraction/8-chunk indexing + 8 concurrent queries (steady `189.30 MB`), compared to **`600.64 MB`** for PyTorch FP32 MiniLM. *Limitation:* Docker and WSL were unavailable on the local Windows machine, so exact Linux `512 MB` cgroup peak RSS and x86_64 AVX2 runtime compatibility remain to be confirmed directly in the target Linux container (`ONNX_CACHE_DIR=/tmp/vidyamitra/onnx_minilm`, `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`).
  4. **Fallback & Provenance Safety:** Strict `is_vector_compatible` provenance checks distinguish `minilm-l6-v2-onnx-quint8`, `minilm-l6-v2-fp32`, and `lightweight-hash-128` (`doc_version + 1` re-indexing prevents vector mixing). If `EMBEDDING_PROVIDER=huggingface_api` fails (`402`/`503`), indexing & retrieval automatically fall back to cached `ONNX INT8` (`384-d` semantic) when present, or `lightweight-hash-128` (`128-d` non-semantic) otherwise, with active provider & `is_semantic_embeddings` shown transparently in UI & logs. Note: GroqCloud / optional HF inference transmits retrieved fragments over HTTPS TLS.

## Known Upstream Warnings

- **FastAPI OpenTelemetry (`opentelemetry._logs` DeprecationWarning):** `fastapi==0.165.1` imports `opentelemetry._logs` in `fastapi/telemetry/_api.py`, which `opentelemetry-api==1.46.1` deprecated in favor of `opentelemetry.logs`. Preserved unsuppressed; zero runtime impact.
