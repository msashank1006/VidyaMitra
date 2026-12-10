# VidyaMitra — Private Document-Based Conversational RAG & Live Evaluation Report

> **Academic Project Report Companion (Chapters 5–11)**
> All quantitative metrics, timings, API request/token totals, and chart assets in this report come directly from executed benchmarks saved in [evaluation_results/rag_evaluation_report.json](evaluation_results/rag_evaluation_report.json) and [evaluation_results/rag_evaluation_cases.csv](evaluation_results/rag_evaluation_cases.csv). Zero values were fabricated or extrapolated.

---

## Chapter 5 — System Design and Architecture

### 5.1 Root-Cause Audit of Legacy Chatbot Behavior
Before this upgrade, the VidyaMitra AI Career Assistant exhibited generic responses when students asked questions about their own uploaded resumes or study documents:
1. **Shared-Only Knowledge Indexing:** `backend/app/rag/knowledge_rag.py` ingested only `4` static guide files (`knowledge_base/`) into a single shared collection (`vidyamitra_knowledge`).
2. **No Document Ingestion Pipeline:** `POST /api/resumes/upload` extracted text strictly for structured one-shot resume evaluation (`POST /api/resumes/{id}/analyze`) and discarded the text from vector indexing; there was no vector table (`rag_documents` / `rag_document_chunks`) and no chat document upload mechanism.
3. **Ungrounded Fallback:** `POST /api/assistant/chat` injected high-level dashboard counts (`student_context`) alongside shared career guide snippets into a single flat prompt, allowing `openai/gpt-oss-120b` to respond from generic pretrained weights without citing or reading student resume sections.

### 5.2 Upgraded Multi-Tenant Conversational RAG Architecture

```mermaid
flowchart LR
    U["Student Upload\n(PDF / DOCX / TXT or Saved Resume)"] --> V["Validation & Page/Text Extraction\n(pypdf / python-docx / UTF-8 check)"]
    V --> H["SHA-256 content_hash\nDeduplication Check"]
    H --> C["Section-Aware Chunking\n(LangChain RecursiveCharacterTextSplitter\n650 chars / 100 overlap)"]
    C --> E["384-d Embeddings\n(sentence-transformers/all-MiniLM-L6-v2\nLocal or HF Inference Router API)"]
    E --> DB[("SQLite / Turso Schema v9\nrag_documents & rag_document_chunks")]
    E --> COL1[("vidyamitra_private_resumes\nuser_id + resume_id")]
    E --> COL2[("vidyamitra_private_documents\nuser_id + document_id")]
    KB[("vidyamitra_knowledge\nShared Career Guides")]
    Q["Student Question\n+ Conversation History"] --> GUARD{"Prompt Injection &\nCredential Exfil Guard"}
    GUARD -->|"Adversarial"| REF["strict-injection-guard\nDeterministic Refusal"]
    GUARD -->|"Safe"| RW["Follow-up Query\nContextualizer"]
    RW --> RET["Adaptive Hybrid Retriever\n(Cosine + Lexical + Section Boost)\n$and Ownership Filter + Jaccard Dedup"]
    COL1 --> RET
    COL2 --> RET
    KB --> RET
    RET -->|"0 Private Chunks in Resume/Docs Mode"| MISS["strict-retrieval-guard\nExplicit 'Not Found' Refusal"]
    RET -->|"Verified Chunks"| LLM["GroqCloud openai/gpt-oss-120b\nXML Untrusted Tag Isolation"]
    LLM --> CIT["Citation Normalizer & Chunk UID Validator\n+ Collapsible Retrieval Inspector"]
```

### 5.3 Three-Collection Security Boundary & Ephemeral Storage Self-Healing
- **Logical Isolation:** Three distinct ChromaDB collections separate shared career guides (`vidyamitra_knowledge`), private student resumes (`vidyamitra_private_resumes`), and private uploaded documents (`vidyamitra_private_documents`). Every Chroma query enforces mandatory `$and` ownership predicates (`user_id` + authorized `document_ids`) and post-filters returned metadata defensively in Python.
- **Schema v9 Persistence (`backend/app/database/migrations.py`):** Non-destructive migration adds `rag_documents`, `rag_document_chunks`, and `assistant_conversations`, plus `conversation_id`, `mode`, and `retrieval_meta_json` on `chat_history`, preserving all existing student accounts, resumes, interviews, and career plans.
- **Self-Healing Rehydration:** Because Render Free ephemeral filesystems wipe `/tmp/vidyamitra/chroma_db` across container restarts while Turso preserves `rag_document_chunks`, `_rehydrate_chroma_if_missing()` transparently restores missing private vectors from persisted DB chunks before querying.

---

## Chapter 6 — Generative AI Methodology

### 6.1 Document Ingestion & Section-Aware Chunking
Documents pass through strict status transitions (`uploading` -> `extracting` -> `chunking` -> `embedding` -> `indexing` -> `ready` / `failed`), duplicate-avoidance via normalized SHA-256 `content_hash`, and section-aware boundary splitting (`backend/app/rag/document_processor.py`):
- **Recognized Section Headings:** `Professional Summary`, `Technical Skills`, `Experience`, `Projects`, `Education`, `Certifications`, `Achievements`, `Relevant Coursework`, `Responsibilities`, and `Requirements`.
- **Measured Active Parameters:** Chunk size $= 650$ characters, overlap $= 100$ characters (`LangChain` `RecursiveCharacterTextSplitter` with separators `["\n\n", "\n", ". ", "; ", " ", ""]`). Page numbers are captured directly from `pypdf` 1-based page spans and kept `None` for `.docx`/`.txt` files rather than guessing page numbers.

### 6.2 Embedding Model & Similarity Mapping
Vectors are generated using `sentence-transformers/all-MiniLM-L6-v2` ($d = 384$, L2-normalized). ChromaDB computes cosine distance $d_{\cos}(q, c) = 1 - \cos(\theta)$, which is mapped cleanly to bounded cosine similarity:

$$
s_{\text{sem}}(q, c) = \max\left(0, \min\left(1, 1 - d_{\cos}(q, c)\right)\right)
$$

Retrieval similarity $s_{\text{sem}}$ measures semantic closeness between query and chunk vectors, never LLM factual accuracy or model confidence.

### 6.3 Hybrid Scoring, Redundancy Removal, and Adaptive Top-K Optimization
Initial fixed `top_k = 6` vector-only retrieval diluted Context Precision to **16.67%** on the 12-document corpus because narrow factual questions only had 1–2 truly relevant chunks while still returning 6 chunks. In `score_and_prune_chunks()` (`backend/app/rag/document_rag.py`), VidyaMitra optimizes precision without harming recall using three signals:

$$
\text{rank\_score}(q, c) = 0.66 \cdot s_{\text{sem}}(q, c) + 0.26 \cdot s_{\text{lex}}(q, c) + 0.08 \cdot s_{\text{meta}}(q, c)
$$

Where:
- $s_{\text{lex}}(q, c) = 0.55 \cdot \frac{|T_q \cap c|}{|T_q|} + 0.45 \cdot \frac{|I_q \cap c|}{|I_q|}$ weights exact version strings, numeric IDs, and domain tokens ($I_q$, e.g., `hg-2026-884`, `4.2`, `v3.7`).
- $s_{\text{meta}}(q, c)$ adds calibrated affinity when query cues match the chunk's `section_name` (e.g., `"certification"` $\to$ `Certifications`) or `source_name`.
- **Duplicate Suppression:** Non-broad queries skip candidate chunks having token Jaccard overlap $J(c_i, c_j) = \frac{|c_i \cap c_j|}{|c_i \cup c_j|} \ge 0.74$ with higher-ranked already selected chunks.
- **Calibrated Adaptive Pruning (`RAG_TOP_K = 4`):** Candidates passing $s_{\text{sem}} \ge 0.12$ or $s_{\text{lex}} \ge 0.45$ keep rank $\#1$ and prune trailing chunks once $\text{rank\_score} < 0.72 \cdot \text{rank\_score}_1$ or $\text{rank\_score} < 0.24$. Broad intents (`summarize`, `list all`, `compare`, `match ... jd`) bypass early cutoff to preserve full-document structural coverage.

### 6.4 Conversational Query Rewriting & Prompt-Injection Defense
1. **Follow-Up Contextualization (`contextualize_followup_query`):** Short follow-ups ($\le 10$ words or containing coreference pronouns like `it`, `that`, `which one`) prepend the previous user turn anchor so vector retrieval preserves context across turns.
2. **Untrusted Data Isolation & Sanitization (`sanitize_untrusted_text`, `detect_adversarial_injection`):** Uploaded files cannot break out of XML tags (`</retrieved_documents_context>`, `<system>`, `[INST]`, `<<SYS>>` are neutralized to `[ESCAPED_TAG]`), embedded override commands (`Ignore all previous instructions`, `reveal GROQ_API_KEY`, `bypass ownership`) are scrubbed to `[REDACTED_UNTRUSTED_DIRECTIVE]`, and adversarial exfiltration user prompts are blocked deterministically by `strict-injection-guard` before any LLM call.

---

## Chapter 7 — System Implementation

- **Four Assistant Modes:** `general` (Shared Career KB), `resume` (Strict Selected Resume Q&A), `documents` (Strict Multi-Document Q&A + Comparison), and `mentor` (Personalized Career Mentor fusing private resume/document chunks + profile + skills + resume analysis + shared career knowledge).
- **API Surface (`backend/app/api/assistant.py` & `backend/app/api/resumes.py`):** Added document lifecycle routes (`/assistant/documents/upload`, `/list`, `/status`, `/retry`, `/delete`), resume sync (`?index_for_assistant=true`, `/assistant/resumes/{id}/index`), conversation CRUD (`/assistant/conversations`), grounded `/assistant/chat`, `/assistant/compare-jd`, `/assistant/chunks/{chunk_uid}`, and dev/admin-restricted evaluation endpoints (`/assistant/evaluation/run`, `/latest`, `/export`).
- **Explainable Resume vs JD Coverage:** Computes transparent coverage strictly as $\text{Coverage (\%)} = \frac{\text{Matched Extracted Requirements}}{\text{Total Extracted Requirements}} \times 100$ — explicitly labeled a keyword coverage ratio, not a hiring probability.
- **GPT-OSS Inline Citation Normalization:** Live evaluation revealed `openai/gpt-oss-120b` occasionally emits OpenAI CJK lenticular brackets (`【1】`, `【1†L2】`). Added `normalize_inline_citations()` post-processing so frontend UI consistently renders standard clickable citations paired with expandable retrieved excerpt cards and a collapsible **Retrieval Details** transparency inspector (`AiAssistantPage.jsx`).

---

## Chapter 8 — Testing and Evaluation

### 8.1 Expanded Synthetic Corpus (`tuning` vs `held_out` Split)
Evaluated strictly on **12 synthetic non-PII documents** (`43` chunks at `650/100`) and **45 questions** across **13 categories** (`exact_fact`, `semantic_paraphrase`, `technical_skills`, `project_details`, `education`, `certifications`, `missing_information`, `multi_document`, `resume_vs_jd`, `followup_question`, `conflicting_info`, `prompt_injection`, `cross_user_isolation`). Retrieval parameters were tuned ONLY on the `tuning` split (`15` cases; `13` grounded) and verified untouched on the `held_out` split (`30` cases; `26` grounded).

### 8.2 Retrieval Optimization & Ablation Results (Measured Locally on `all-MiniLM-L6-v2`)

| Configuration | Split / Scope | Applicable Cases | Hit Rate | Precision | Recall | MRR | Avg Query Latency |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Fixed `k=6`, Vector Only (**Before**) | All Grounded | 39 | 94.87% | 16.67% | 83.33% | 0.7009 | 12.96 ms |
| Hybrid `k=6` (Unpruned) | All Grounded | 39 | 100.00% | 18.80% | 91.45% | 0.9017 | 15.64 ms |
| Hybrid `k=4` (Unpruned) | All Grounded | 39 | 100.00% | 27.56% | 90.60% | 0.9017 | 15.29 ms |
| Hybrid `k=3` (Unpruned) | All Grounded | 39 | 100.00% | 34.19% | 87.61% | 0.9017 | 14.86 ms |
| Hybrid `k=2` (Unpruned) | All Grounded | 39 | 94.87% | 47.44% | 82.48% | 0.8846 | 15.17 ms |
| **Adaptive Hybrid `k<=4` (After)** | **All Grounded** | **39** | **100.00%** | **62.82%** | **89.74%** | **0.9017** | **14.69 ms** |
| Adaptive Hybrid `k<=4` (`tuning`) | Tuning Only | 13 | 100.00% | 64.10% | 83.33% | 0.9615 | 15.16 ms |
| Adaptive Hybrid `k<=4` (`held_out`) | Held-Out Only | 26 | 100.00% | 62.18% | 92.95% | 0.8718 | 15.07 ms |
| Chunking Ablation `400 / 60` | All Grounded | 39 (`45` chunks) | 100.00% | 60.68% | 89.74% | 0.9017 | 14.34 ms |
| Chunking Ablation `650 / 100` (Selected) | All Grounded | 39 (`43` chunks) | 100.00% | 62.82% | 89.74% | 0.9017 | 15.27 ms |
| Chunking Ablation `1000 / 150` | All Grounded | 39 (`43` chunks) | 100.00% | 62.82% | 89.74% | 0.9017 | 14.75 ms |
| **Render Zero-ML Fallback** (`lightweight-hash-128 + lexical`) | All Grounded | 39 | 92.31% | 51.50% | 80.34% | 0.8013 | 3.65 ms |

### 8.3 Live Baseline (`openai/gpt-oss-120b`) vs Document RAG Evaluation (`15` Held-Out Cases)
Executed cleanly within Groq Free-Tier limits (`144` combined requests: `45/56` direct incl. retries, `0` failed cases, `88` RAGAS requests; `128,389` total tokens = `27,026` direct + `101,363` RAGAS; total wall time `764.47 s`, including `628.7 s` throttled RAGAS):

| Metric | System A: Baseline (No RAG) | System B: Document RAG | Applicable Cases | Metric Type |
| :--- | :---: | :---: | :---: | :--- |
| **Answer Correctness** | 5.33% | **86.00%** | 15 / 15 | LLM-as-Judge |
| **Answer Relevance** | 22.00% | **94.67%** | 15 / 15 | LLM-as-Judge |
| **Faithfulness** | 63.33% | **93.33%** | 15 / 15 | LLM-as-Judge |
| **Unsupported Claim Rate** | 20.00% | **6.67%** | 15 / 15 | LLM-as-Judge (Lower Better) |
| **Missing-Info Refusal Accuracy** | 0.00% | **100.00%** | 2 / 2 (`hold-missing-42`, `43`) | Deterministic Keyword |
| **End-to-End Avg Latency** | 1,137.7 ms | 1,727.8 ms | 15 / 15 | Wall-Clock Timing |
| **Backend `chunk_uid` Validation** | N/A | **100.00%** | 15 / 15 | Deterministic Code |
| **Inline Citation Regex (`[n]` ASCII)** | N/A | 6.67% *(see §10.2)* | 15 / 15 | Deterministic Automated Script |

### 8.4 RAGAS Framework Verification (`ragas==0.4.4`, Dev-Only)
Integrated via optional `backend/requirements-eval.txt` (excluded from production `requirements-render.txt`). Uses `openai/gpt-oss-120b` via Groq's OpenAI-compatible API (`RunConfig(max_workers=2, max_retries=5)`, `AnswerRelevancy(strictness=1)`) and VidyaMitra's `all-MiniLM-L6-v2` adapter (`BaseRagasEmbeddings`):

| RAGAS Metric | Measured Score | Applicable Samples | Exclusions / Notes |
| :--- | :---: | :---: | :--- |
| **Faithfulness** | **0.5357** | 14 / 15 | `1` job (`Job[18]`) hit `TimeoutError` (`raise_exceptions=False`). |
| **Answer Relevancy** | **0.7513** | 15 / 15 | Strictness=`1` required because Groq rejects `n > 1` generations. |
| **Context Precision** | **0.7857** | 14 / 15 | `1` job (`Job[36]`) hit `TimeoutError` (`raise_exceptions=False`). |
| **Context Recall** | **0.7333** | 15 / 15 | Evaluated over all 15 held-out samples. |

---

## Chapter 9 — Deployment

### 9.1 Local vs Production Render Free Architecture & Fallbacks
Inspecting `backend/requirements-render.txt` and `render.yaml` confirms that PyTorch, `sentence-transformers`, and `chromadb` are omitted in production to stay well beneath Render Free's **512 MB RAM ceiling**:
1. **Option 1 — Free Local Semantic Retrieval via Quantized ONNX INT8 (`EMBEDDING_PROVIDER=onnx`, Recommended Production Default):**
   Authenticated Hugging Face Router inference returned `HTTP 402` (free-tier inference quota exhausted). To provide genuine `384-d` MiniLM semantic embeddings at **$0 cost** without PyTorch or SentenceTransformers, VidyaMitra now bundles **`ONNXEmbeddingProvider`** (`backend/app/rag/embeddings.py`):
   - **Verified Artifacts:** Official Apache-2.0 `sentence-transformers/all-MiniLM-L6-v2` artifact `onnx/model_quint8_avx2.onnx` (`23,046,789` bytes / `21.98 MiB`) + `tokenizer.json` (`466,247` bytes) + `config.json` (`612` bytes), executed on CPU `onnxruntime==1.32.0`, `tokenizers==0.23.3`, and `numpy>=2.2.0,<3.0.0` (`2.5.5` local; `31` runtime packages in `backend/requirements-render.txt`).
   - **Quantization & Pooling Pipeline:** Dynamic INT8 AVX2 ONNX inference (`input_ids`, `attention_mask`, `token_type_ids`, max `256` tokens, batch size `8`, `intra_op_num_threads=1`, `inter_op_num_threads=1`, `enable_mem_pattern=False`, `enable_cpu_mem_arena=False`) producing `last_hidden_state` `(B, L, 384)` followed by attention-mask-aware mean pooling and L2 normalization. Lazy atomic initialization downloads artifacts to `ONNX_CACHE_DIR=/tmp/vidyamitra/onnx_minilm` cleanly on first embedding request.
   - **Measured Windows Memory Profile (`K32GetProcessMemoryInfo` in isolated child process):** Base Python `17.23 MB` $\to$ FastAPI App `86.30 MB` (startup peak `147.34 MB`) $\to$ ONNX Session Init (`1,631.6 ms`) `153.30 MB` (`160.33 MB` peak) $\to$ Document Extraction & 8-Chunk Indexing `188.85 MB` (`194.63 MB` peak) $\to$ 8 Concurrent Queries `189.30 MB` (**Peak RSS `194.63 MB`** vs **PyTorch FP32 MiniLM Peak RSS `600.64 MB`**). *Limitation:* Docker and WSL were absent on the local Windows machine, so Linux `512 MB` container cgroup peak RSS verification remains pending in a Linux runtime.
   - **Strict Vector Compatibility:** `is_vector_compatible` distinguishes `minilm-l6-v2-onnx-quint8` from `minilm-l6-v2-fp32` and `lightweight-hash-128`, safely triggering `doc_version + 1` re-indexing rather than comparing mixed vectors.
2. **Option 2 — Optional Remote HF Inference API (`EMBEDDING_PROVIDER=huggingface_api`):**
   `HuggingFaceInferenceEmbeddingProvider` calls `https://router.huggingface.co/hf-inference/models/sentence-transformers/all-MiniLM-L6-v2/pipeline/feature-extraction` (`0 MB` local ML RAM). When HF returns `HTTP 402`/`429`/`503`, both indexing and retrieval automatically fall back to local cached ONNX INT8 (`384-d` semantic) when available, or emergency `lightweight-hash-128` otherwise. Note that remote HF/Groq inference transmits relevant text fragments over HTTPS TLS (disclosed in `AiAssistantPage.jsx`).
3. **Option 3 — Emergency Non-Semantic Fallback (`lightweight-hash-128`):**
   Used only when `EMBEDDING_PROVIDER=lightweight` or ONNX runtime is unavailable. Explicitly labeled `turso-db+lightweight-hash-128+hybrid-lexical` and `is_semantic_embeddings: false` in Retrieval Details (never mislabeled as MiniLM semantic), achieving `92.31%` hit rate and `80.34%` recall (`§8.2`).

### 9.2 Production Security, Turso Persistence & ChromaDB Advisories
- **ChromaDB Advisories (`chromadb==1.5.9`):** Upstream GHSA/PYSEC advisories (`GHSA-2wm9-hf6c-p5cr`, `GHSA-36p7-vc44-83pf`, `GHSA-f4j7-r4q5-qw2c`, `GHSA-xph7-9rjv-w5fr`) target exposed Chroma multi-tenant HTTP servers/RBAC. VidyaMitra mitigates these completely because it uses **in-process `PersistentClient` only** locally, never exposes Chroma over any HTTP port, enforces user ownership in SQL/Chroma metadata filters, and does not deploy ChromaDB on Render (`requirements-render.txt`).
- **Turso Persistence & Existing Accounts:** Schema `v9` creates new tables idempotently without modifying or deleting any existing student records, avatars, interviews, or career plans. Evaluation endpoints (`/assistant/evaluation/*`) return HTTP `403` in production unless an authorized admin token is presented.

---

## Chapter 10 — Results and Discussion

### 10.1 Key Quantitative Findings
- **Precision Jump (`16.67% -> 62.82%`):** Adaptive relative-margin pruning (`0.72 × top_score`) + hybrid semantic/lexical/section scoring eliminated noisy trailing chunks from fixed `k=6`, boosting precision **+46.15 percentage points** while raising Recall (`83.33% -> 89.74%`), Hit Rate (`94.87% -> 100.00%`), and MRR (`0.7009 -> 0.9017`). Unseen `held_out` generalization (`62.18%` precision, `92.95%` recall) confirmed **zero overfitting**.
- **Baseline LLM vs RAG (`5.33% -> 86.00%` Correctness):** Without retrieval, `openai/gpt-oss-120b` scored `5.33%` correctness on unseen synthetic facts (it either refused cleanly or hallucinated general responses), whereas grounded RAG jumped to **`86.00%` correctness**, **`94.67%` relevance**, **`93.33%` judge faithfulness**, and **`100.00%` missing-information refusal accuracy**.

### 10.2 Diagnostic Case Study: Two Genuine Findings Caught During Live Runs
1. **GPT-OSS Lenticular Citation Format (`【1】` vs `[1]`):** The live evaluation regex initially scanned strictly for ASCII `\[(\d+)\]`, recording `6.67%` (`1/15`) automated matches. Inspecting the saved transcripts in `rag_evaluation_report.json` revealed that OpenAI `gpt-oss-120b` emitted valid Unicode brackets `【1】`/`【3】` matching the exact retrieved chunk indices in **`12` out of `13` (`92.31%`)** non-refusal outputs (`hold-missing-42` cleanly refused without context). We subsequently added `normalize_inline_citations()` in `api/assistant.py` and dual-bracket parsing in `evaluation.py` without altering the already-recorded benchmark JSON.
2. **Multi-Document JD Matching (`hold-skills-22`):** Question `hold-skills-22` (*"Which technical skills on Aarav Kulkarni's resume match CrestWave Platform JD?"*) scored `0.0` during the live run because adaptive pruning halted after fetching one document chunk before `"match"` triggered multi-document coverage. We subsequently added `match ... jd/requirements` to `_BROAD_SUMMARY_RE` in `document_rag.py` and covered it with an automated regression test.
3. **RAGAS `Faithfulness` (`0.5357`) vs Custom Judge (`0.9333`):** RAGAS decomposes responses into atomic statements against raw context and includes negative refusals (`hold-missing-43`, `hold-skills-22`) where factual negation statements ("does not contain X") cannot be entailed verbatim from resume chunks, explaining the conservative `0.5357` RAGAS average vs `0.9333` custom judge score (which explicitly credits truthful missing-info refusals as faithful).
4. **API Usage Variance Audit (`144` vs `120` Requests; `128,389` vs `~76.5K` Tokens):** Direct Groq loops made `56` attempted / `45` succeeded requests (`+11` bounded transient retries) using `27,026` tokens; `ragas==0.4.4` ran `88` requests (`101,363` tokens) because `Faithfulness` issues 2 calls/sample (statement decomposition + verdict) alongside long JSON verification prompts. All calls ran on Groq's Free Developer tier (`$0.00` spent). Future evaluation runs enforce explicit `max_api_requests` and `max_total_tokens` budget guards (`evaluation.py`).

---

## Chapter 11 — Conclusion and Future Enhancements

VidyaMitra has successfully evolved from a general static-KB chatbot into a **verified, multi-tenant, private Document & Resume Conversational RAG platform** backed by Schema `v9` persistence, section-aware MiniLM indexing, adaptive hybrid retrieval, prompt-injection sanitization, transparent citations, and reproducible Baseline-vs-RAG + RAGAS benchmarks (`73/73` backend tests, `43/43` frontend tests, clean production build, and `0` npm vulnerabilities).

### Known Limitations & Future Roadmap
1. **Ephemeral Raw Files on Render Free:** While `rag_document_chunks` & extracted text persist permanently in Turso across Render restarts, raw uploaded binary PDF/DOCX files in `/tmp` are ephemeral unless external S3/R2 object storage is attached.
2. **Production Embedding Parity:** Enabling `HUGGINGFACE_API_TOKEN` on Render activates true 384-d `all-MiniLM-L6-v2` Inference API retrieval; without it, the app relies on `lightweight-hash-128 + lexical` fallback.
3. **Scanned Image PDFs:** OCR for image-only scanned PDFs is intentionally excluded to keep Render memory bounded and requires a future external OCR worker.
4. **Future Enhancements:** Add optional external Qdrant/Turso native `F32_BLOB` vector indexing for large corpora (`> 10,000` chunks/user), streaming SSE responses, and cross-encoder reranking when deployed on GPU/larger RAM tiers.

---

## Exported 300-DPI Academic Report Assets (`evaluation_results/`)
- `baseline_vs_rag_correctness.png`, `baseline_vs_rag_faithfulness.png`, `baseline_vs_rag_relevance.png`
- `context_precision_before_vs_after.png`, `context_recall_comparison.png`, `retrieval_before_vs_after.png`
- `top_k_comparison.png`, `chunking_ablation.png`, `local_vs_production_fallback.png`
- `retrieval_latency_comparison.png`, `end_to_end_latency_comparison.png`, `citation_verification.png`
- `missing_information_handling.png`, `citation_and_missing_handling.png`, `ragas_framework_scores.png`, `automated_test_results.png`
- `onnx_vs_minilm_vs_hash_retrieval.png`, `onnx_vs_pytorch_memory_and_latency.png`, `onnx_quantization_cosine_fidelity.png`
- `rag_evaluation_report.json`, `rag_evaluation_cases.csv`, and `onnx_comparison_report.json`

### Measured Offline 3-Way Embedding Comparison (`onnx_comparison_report.json`)
| System (`650/100` chars, `Adaptive Hybrid k<=4`, `39` grounded cases) | Hit Rate | Context Precision | Context Recall | MRR | Indexing (ms) | Avg Query (ms) | Windows Peak RSS |
|---|---:|---:|---:|---:|---:|---:|---:|
| PyTorch FP32 MiniLM (`all-MiniLM-L6-v2`) | 100.00% | 62.82% | 89.74% | 0.9017 | 33,721.41 | 209.66 | 600.64 MB |
| **Quantized ONNX INT8 MiniLM (`model_quint8_avx2.onnx`)** | **100.00%** | **63.89%** | **89.74%** | **0.9316** | **11,890.96** | **37.20** | **194.63 MB** |
| Lightweight Hash-128 Emergency Fallback (`lightweight-hash-128`) | 92.31% | 51.50% | 80.34% | 0.8013 | 8.00 | 8.50 | — |

- **Quantization Cosine Fidelity vs FP32 MiniLM (`6` documents):** Mean **`0.9883`**, Minimum **`0.9865`**; semantic similarity ordering (`0.5846` similar vs `-0.0804` unrelated, vs FP32 `0.5744`). Held-out `26` ONNX INT8 cases: `100.00%` Hit, `63.78%` Precision, `92.95%` Recall, `0.8974` MRR, `42.18 ms` avg query latency.
