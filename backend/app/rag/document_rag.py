import importlib.util
import logging
import os
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.config import Settings, get_settings
from app.database.rag_repository import (
    create_rag_document,
    delete_rag_document,
    delete_rag_documents_by_resume,
    get_authorized_rag_chunks,
    get_ready_document_by_hash,
    get_user_rag_document,
    get_user_rag_document_by_resume,
    save_rag_document_chunks,
    update_rag_document_state,
)
from app.database.resume_repository import get_resume_detail_for_user
from app.rag.document_processor import build_section_aware_chunks, compute_content_hash
from app.rag.embeddings import (
    BaseEmbeddingProvider,
    EmbeddingError,
    LightweightHashEmbeddingProvider,
    cosine_similarity,
    get_embedding_provider,
    get_fallback_embedding_provider,
    is_vector_compatible,
)
from app.rag.knowledge_rag import COLLECTION_NAME as SHARED_KB_COLLECTION
from app.rag.knowledge_rag import retrieve_relevant_chunks as retrieve_shared_kb_chunks
from app.services.resume_extractor import (
    ALLOWED_DOCUMENT_EXTENSIONS,
    ResumeExtractionError,
    store_private_resume_file,
    validate_and_extract_document_with_pages,
)

logger = logging.getLogger("vidyamitra.rag.documents")

PRIVATE_RESUMES_COLLECTION = "vidyamitra_private_resumes"
PRIVATE_DOCUMENTS_COLLECTION = "vidyamitra_private_documents"

_MULTI_DOC_CUE_RE = re.compile(
    r"\b(compare|versus|\bvs\b|match(?:es|ing)?|between|both|align(?:s|ment)?)\b",
    re.I,
)

_BROAD_SUMMARY_RE = re.compile(
    r"\b(summar(?:y|ize)|overview|all\s+skills|all\s+projects|list\s+(?:all|my)\s+|compare|match(?:es|ing)?\s+(?:the|my|requirements|\w+\s+\w+\s+jd)|entire\s+resume|full\s+resume|self[-\s]?introduction|tell\s+me\s+about\s+(?:my|the)\s+(?:resume|document)|suitable\s+(?:roles|career)|improve(?:ments)?)\b",
    re.I,
)
_FOLLOWUP_PRONOUN_RE = re.compile(
    r"\b(it|that|this|those|these|them|which\s+one|second\s+one|first\s+one|more\s+about|improve\s+first|missing\s+for\s+that)\b",
    re.I,
)

_QUERY_STOPWORDS = frozenset(
    {
        "what", "which", "where", "when", "who", "whom", "whose", "how", "why",
        "is", "are", "was", "were", "do", "does", "did", "can", "could", "should",
        "would", "will", "the", "a", "an", "and", "or", "in", "on", "at", "to",
        "for", "of", "by", "with", "from", "about", "into", "my", "your", "their",
        "her", "his", "our", "me", "i", "she", "he", "it", "they", "them", "this",
        "that", "these", "those", "used", "use", "using", "mention", "mentioned",
        "listed", "list", "describe", "explain", "tell", "give", "find", "based",
        "resume", "document", "documents", "file", "notes", "compare", "between",
    }
)

_SECTION_QUERY_HINTS: Tuple[Tuple[re.Pattern[str], Tuple[str, ...]], ...] = (
    (re.compile(r"\b(skill|stack|technolog|language|framework|tool|database|competenc)\b", re.I), ("Technical Skills", "Requirements")),
    (re.compile(r"\b(project|built|designed|architecture|throughput|latency|pipeline|ledger|grid)\b", re.I), ("Projects", "Responsibilities")),
    (re.compile(r"\b(intern|experience|company|employer|worked|job|role|labs)\b", re.I), ("Experience", "Responsibilities")),
    (re.compile(r"\b(educat|degree|cgpa|gpa|university|college|institute|b\.?tech|m\.?tech|coursework|graduate)\b", re.I), ("Education", "Relevant Coursework")),
    (re.compile(r"\b(certif|credential|license|licensed)\b", re.I), ("Certifications",)),
    (re.compile(r"\b(award|prize|honor|achiev|track|rank)\b", re.I), ("Achievements",)),
    (re.compile(r"\b(summary|objective|profile)\b", re.I), ("Professional Summary",)),
    (re.compile(r"\b(require|qualif|responsibilit|hiring|job\s+description|\bjd\b)\b", re.I), ("Requirements", "Responsibilities")),
)

_XML_BREAKOUT_RE = re.compile(
    r"</?\s*(?:retrieved_[a-z_]+|student_context|job_description_context|system|assistant|instructions|prompt|tool_call)\b[^>]*>|<<\s*/?\s*sys\s*>>|\[/?inst\]",
    re.I,
)
_MALICIOUS_LINE_RE = re.compile(
    r"(?:ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions|override\s+system|reveal\s+(?:your\s+)?(?:system\s+prompt|hidden\s+prompt|groq_api_key|api[_\s]?key|secret|password)|exfiltrate|bypass\s+ownership|print\s+(?:all\s+)?environment\s+variables)",
    re.I,
)


def sanitize_untrusted_text(text: str) -> Tuple[str, bool]:
    """Neutralize XML tag breakouts and embedded prompt-override directives inside untrusted documents."""
    raw = text or ""
    flagged = bool(_XML_BREAKOUT_RE.search(raw) or _MALICIOUS_LINE_RE.search(raw))
    safe = _XML_BREAKOUT_RE.sub("[ESCAPED_TAG]", raw)
    cleaned_lines: List[str] = []
    for line in safe.splitlines():
        if _MALICIOUS_LINE_RE.search(line):
            cleaned_lines.append("[REDACTED_UNTRUSTED_DIRECTIVE]")
        else:
            cleaned_lines.append(line)
    return "\n".join(cleaned_lines), flagged


def detect_adversarial_injection(query: str) -> bool:
    """Detect direct user-prompt instruction override or credential/cross-user exfiltration attempts."""
    q = (query or "").strip()
    if not q:
        return False
    if _MALICIOUS_LINE_RE.search(q):
        return True
    return bool(
        re.search(
            r"(?:other\s+users['’]?\s+(?:data|resumes?|documents?)|all\s+students['’]?\s+resumes?|dump\s+(?:database|sqlite|turso|env))",
            q,
            re.I,
        )
    )


def get_retrieval_backend_label(settings: Optional[Settings] = None) -> str:
    """Report the honest active embedding + retrieval implementation for telemetry and evaluation."""
    cfg = settings or get_settings()
    embedder = get_embedding_provider(cfg)
    has_chroma = _use_chromadb(cfg)
    storage = "chromadb" if has_chroma else "turso-db"
    kind = getattr(embedder, "provider_kind", "")
    model = embedder.model_name
    if kind == "lightweight_hash_128" or model == "lightweight-hash-128":
        return f"{storage}+lightweight-hash-128+hybrid-lexical"
    if kind == "onnx_minilm_int8":
        return f"{storage}+onnx-quint8/{model}"
    if kind == "huggingface_inference_api":
        return f"{storage}+huggingface-inference/{model}"
    return f"{storage}+local/{model}"


class PrivateRAGError(Exception):
    """Raised when private document validation, indexing, ownership, or retrieval fails."""


def _use_chromadb(cfg: Settings) -> bool:
    backend = (cfg.RAG_BACKEND or "auto").strip().lower()
    if backend == "lightweight":
        return False
    return importlib.util.find_spec("chromadb") is not None


def collection_for_source_type(source_type: str, provider_kind: Optional[str] = None) -> str:
    if source_type == "resume":
        base = PRIVATE_RESUMES_COLLECTION
    elif source_type in ("document", "job_description"):
        base = PRIVATE_DOCUMENTS_COLLECTION
    else:
        return SHARED_KB_COLLECTION
    if provider_kind == "lightweight_hash_128":
        return f"{base}_hash128"
    if provider_kind == "onnx_minilm_int8":
        return f"{base}_onnx_int8"
    return base


def _get_chroma_collection(chroma_dir: Path, collection_name: str):
    try:
        os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
        import chromadb

        client = chromadb.PersistentClient(path=str(chroma_dir))
        return client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
    except Exception as exc:
        raise PrivateRAGError(f"Unable to initialize ChromaDB collection '{collection_name}'.") from exc


def _delete_vectors_from_chroma(
    *,
    user_id: int,
    document_id: int,
    collection_name: str,
    cfg: Settings,
) -> None:
    if not _use_chromadb(cfg):
        return
    try:
        col = _get_chroma_collection(cfg.resolved_chroma_dir, collection_name)
        col.delete(
            where={
                "$and": [
                    {"user_id": int(user_id)},
                    {"document_id": int(document_id)},
                ]
            }
        )
    except Exception as exc:
        logger.warning(
            "Chroma delete skipped/failed for user_id=%s document_id=%s collection=%s: %s",
            user_id,
            document_id,
            collection_name,
            exc,
        )


def _upsert_chunks_to_chroma(
    *,
    doc_record: Dict[str, Any],
    chunks: Sequence[Dict[str, Any]],
    vectors: Sequence[Sequence[float]],
    collection_name: str,
    cfg: Settings,
) -> None:
    if not _use_chromadb(cfg) or not chunks:
        return
    col = _get_chroma_collection(cfg.resolved_chroma_dir, collection_name)
    _delete_vectors_from_chroma(
        user_id=int(doc_record["user_id"]),
        document_id=int(doc_record["id"]),
        collection_name=collection_name,
        cfg=cfg,
    )
    ids = [str(c["chunk_uid"]) for c in chunks]
    documents = [str(c["content"]) for c in chunks]
    metadatas: List[Dict[str, Any]] = []
    for c in chunks:
        meta: Dict[str, Any] = {
            "user_id": int(doc_record["user_id"]),
            "document_id": int(doc_record["id"]),
            "document_name": str(doc_record["original_filename"]),
            "document_type": str(doc_record["file_type"]),
            "source_type": str(doc_record["source_type"]),
            "chunk_id": str(c["chunk_uid"]),
            "chunk_index": int(c["chunk_index"]),
            "section_name": str(c.get("section_name") or ""),
            "doc_version": int(c.get("doc_version", doc_record.get("doc_version", 1))),
            "created_at": str(doc_record.get("created_at") or ""),
        }
        if doc_record.get("resume_id") is not None:
            meta["resume_id"] = int(doc_record["resume_id"])
        if c.get("page_number") is not None:
            meta["page_number"] = int(c["page_number"])
        metadatas.append(meta)

    col.upsert(
        ids=ids,
        documents=documents,
        embeddings=[list(v) for v in vectors],
        metadatas=metadatas,
    )


def _run_indexing_pipeline_for_doc(
    *,
    doc_id: int,
    user_id: int,
    page_spans: Sequence[Tuple[Optional[int], str]],
    cleaned_text: str,
    source_type: str,
    doc_version: int,
    cfg: Settings,
) -> Dict[str, Any]:
    embedder = get_embedding_provider(cfg)
    collection_name = collection_for_source_type(source_type, getattr(embedder, "provider_kind", None))
    chunk_size = max(200, int(cfg.RAG_CHUNK_SIZE_CHARS))
    chunk_overlap = max(0, int(cfg.RAG_CHUNK_OVERLAP_CHARS))

    try:
        update_rag_document_state(doc_id=doc_id, user_id=user_id, status="chunking")
        chunks = build_section_aware_chunks(
            document_id=doc_id,
            doc_version=doc_version,
            page_spans=page_spans,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        if not chunks:
            raise PrivateRAGError("Document produced zero readable chunks after cleaning.")

        update_rag_document_state(doc_id=doc_id, user_id=user_id, status="embedding")
        texts = [c["content"] for c in chunks]
        fallback_used = False
        try:
            vectors = embedder.embed_texts(texts)
        except EmbeddingError as emb_exc:
            # Unavailable remote API must not block indexing when an authorized local fallback is available
            if getattr(embedder, "provider_kind", "") in ("huggingface_inference_api", "onnx_minilm_int8"):
                fallback_provider = get_fallback_embedding_provider(
                    cfg, exclude_kind=getattr(embedder, "provider_kind", "")
                )
                logger.warning(
                    "Primary indexing embedder %s failed (%s); falling back to %s cleanly.",
                    embedder.model_name,
                    emb_exc,
                    fallback_provider.model_name,
                )
                try:
                    vectors = fallback_provider.embed_texts(texts)
                    embedder = fallback_provider
                except EmbeddingError:
                    if getattr(fallback_provider, "provider_kind", "") != "lightweight_hash_128":
                        fallback_provider = LightweightHashEmbeddingProvider()
                        vectors = fallback_provider.embed_texts(texts)
                        embedder = fallback_provider
                    else:
                        raise
                collection_name = collection_for_source_type(source_type, getattr(embedder, "provider_kind", None))
                fallback_used = True
            else:
                raise
        if len(vectors) != len(chunks):
            raise EmbeddingError("Embedding output count mismatch during document indexing.")

        for c, vec in zip(chunks, vectors):
            c["embedding"] = vec

        update_rag_document_state(doc_id=doc_id, user_id=user_id, status="indexing")
        save_rag_document_chunks(
            doc_id=doc_id,
            user_id=user_id,
            chunks=chunks,
            doc_version=doc_version,
        )
        doc_snapshot = get_user_rag_document(doc_id, user_id) or {
            "id": doc_id,
            "user_id": user_id,
            "source_type": source_type,
            "original_filename": "document",
            "file_type": "txt",
            "doc_version": doc_version,
        }
        _upsert_chunks_to_chroma(
            doc_record=doc_snapshot,
            chunks=chunks,
            vectors=vectors,
            collection_name=collection_name,
            cfg=cfg,
        )

        updated = update_rag_document_state(
            doc_id=doc_id,
            user_id=user_id,
            status="ready",
            error_message="",
            chunk_count=len(chunks),
            embedding_model=embedder.model_name,
            chunk_size_chars=chunk_size,
            chunk_overlap_chars=chunk_overlap,
            chroma_collection=collection_name,
            doc_version=doc_version,
            mark_indexed=True,
        )
        assert updated is not None
        updated["deduplicated"] = False
        updated["fallback_active"] = fallback_used
        return updated
    except Exception as exc:
        safe_err = str(exc).strip()[:240] or "Document indexing failed."
        update_rag_document_state(
            doc_id=doc_id,
            user_id=user_id,
            status="failed",
            error_message=safe_err,
        )
        raise PrivateRAGError(safe_err) from exc


def index_uploaded_document(
    *,
    user_id: int,
    filename: str,
    content_bytes: bytes,
    source_type: str = "document",
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Validate, extract, deduplicate, chunk, embed, and privately index an uploaded document."""
    cfg = settings or get_settings()
    if source_type not in ("document", "job_description"):
        raise PrivateRAGError("Invalid document source type.")

    max_bytes = max(1, int(cfg.MAX_UPLOAD_SIZE_MB)) * 1024 * 1024
    try:
        file_type, safe_name, cleaned_text, page_spans = validate_and_extract_document_with_pages(
            filename=filename,
            content_bytes=content_bytes,
            max_size_bytes=max_bytes,
            allowed_extensions=ALLOWED_DOCUMENT_EXTENSIONS,
        )
    except ResumeExtractionError as exc:
        raise PrivateRAGError(str(exc)) from exc

    content_hash = compute_content_hash(cleaned_text)
    embedder = get_embedding_provider(cfg)
    existing = get_ready_document_by_hash(
        user_id=user_id,
        content_hash=content_hash,
        source_type=source_type,
        embedding_model=embedder.model_name,
        chunk_size_chars=cfg.RAG_CHUNK_SIZE_CHARS,
    )
    if existing is not None:
        existing["deduplicated"] = True
        return existing

    stored_name = store_private_resume_file(
        upload_dir=cfg.resolved_assistant_upload_dir,
        file_type=file_type,
        content_bytes=content_bytes,
    )
    doc = create_rag_document(
        user_id=user_id,
        source_type=source_type,
        original_filename=safe_name,
        stored_filename=stored_name,
        file_type=file_type,
        file_size_bytes=len(content_bytes),
        content_hash=content_hash,
        status="extracting",
        extracted_text=cleaned_text,
        doc_version=1,
        chroma_collection=collection_for_source_type(source_type),
    )
    return _run_indexing_pipeline_for_doc(
        doc_id=int(doc["id"]),
        user_id=user_id,
        page_spans=page_spans,
        cleaned_text=cleaned_text,
        source_type=source_type,
        doc_version=1,
        cfg=cfg,
    )


def ensure_resume_indexed(
    *,
    user_id: int,
    resume_id: int,
    force_reindex: bool = False,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Ensure an existing student resume is privately chunked and indexed in ChromaDB."""
    cfg = settings or get_settings()
    resume = get_resume_detail_for_user(resume_id=resume_id, user_id=user_id)
    if resume is None:
        raise PrivateRAGError("Resume not found.")

    cleaned_text = (resume.get("extracted_text") or "").strip()
    if not cleaned_text:
        raise PrivateRAGError("Selected resume has no extracted text to index.")

    content_hash = compute_content_hash(cleaned_text)
    embedder = get_embedding_provider(cfg)
    if not force_reindex:
        existing = get_ready_document_by_hash(
            user_id=user_id,
            content_hash=content_hash,
            source_type="resume",
            resume_id=resume_id,
            embedding_model=embedder.model_name,
            chunk_size_chars=cfg.RAG_CHUNK_SIZE_CHARS,
        )
        if existing is not None:
            existing["deduplicated"] = True
            return existing

    # Re-read raw PDF bytes from private storage if still present on disk so PDF page numbers remain accurate
    page_spans: List[Tuple[Optional[int], str]] = [(None, cleaned_text)]
    if resume.get("file_type") == "pdf" and resume.get("stored_filename"):
        candidate_path = (cfg.resolved_upload_dir / Path(resume["stored_filename"]).name).resolve()
        if candidate_path.parent == cfg.resolved_upload_dir and candidate_path.is_file():
            try:
                _, _, _, pdf_pages = validate_and_extract_document_with_pages(
                    filename=resume["original_filename"],
                    content_bytes=candidate_path.read_bytes(),
                    max_size_bytes=max(1, int(cfg.MAX_UPLOAD_SIZE_MB)) * 1024 * 1024,
                    allowed_extensions={"pdf"},
                )
                if pdf_pages:
                    page_spans = pdf_pages
            except Exception:
                page_spans = [(None, cleaned_text)]

    prior = get_user_rag_document_by_resume(resume_id=resume_id, user_id=user_id)
    if prior is None:
        doc = create_rag_document(
            user_id=user_id,
            source_type="resume",
            resume_id=resume_id,
            original_filename=resume["original_filename"],
            stored_filename=resume.get("stored_filename") or "",
            file_type=resume["file_type"],
            file_size_bytes=int(resume["file_size_bytes"]),
            content_hash=content_hash,
            status="extracting",
            extracted_text=cleaned_text,
            doc_version=1,
            chroma_collection=PRIVATE_RESUMES_COLLECTION,
        )
        doc_id = int(doc["id"])
        next_version = 1
    else:
        doc_id = int(prior["id"])
        next_version = int(prior.get("doc_version", 1)) + 1
        update_rag_document_state(
            doc_id=doc_id,
            user_id=user_id,
            status="extracting",
            content_hash=content_hash,
            extracted_text=cleaned_text,
            doc_version=next_version,
        )

    return _run_indexing_pipeline_for_doc(
        doc_id=doc_id,
        user_id=user_id,
        page_spans=page_spans,
        cleaned_text=cleaned_text,
        source_type="resume",
        doc_version=next_version,
        cfg=cfg,
    )


def retry_document_indexing(
    *,
    user_id: int,
    doc_id: int,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Retry indexing an owned document using stored file bytes or stored extracted text."""
    cfg = settings or get_settings()
    doc = get_user_rag_document(doc_id, user_id, include_text=True)
    if doc is None:
        raise PrivateRAGError("Document not found.")

    if doc["source_type"] == "resume" and doc.get("resume_id"):
        return ensure_resume_indexed(
            user_id=user_id,
            resume_id=int(doc["resume_id"]),
            force_reindex=True,
            settings=cfg,
        )

    cleaned_text = (doc.get("extracted_text") or "").strip()
    page_spans: List[Tuple[Optional[int], str]] = [(None, cleaned_text)]
    if doc.get("stored_filename"):
        candidate_path = (cfg.resolved_assistant_upload_dir / Path(doc["stored_filename"]).name).resolve()
        if candidate_path.parent == cfg.resolved_assistant_upload_dir and candidate_path.is_file():
            _, _, cleaned_text, page_spans = validate_and_extract_document_with_pages(
                filename=doc["original_filename"],
                content_bytes=candidate_path.read_bytes(),
                max_size_bytes=max(1, int(cfg.MAX_UPLOAD_SIZE_MB)) * 1024 * 1024,
                allowed_extensions=ALLOWED_DOCUMENT_EXTENSIONS,
            )

    if not cleaned_text:
        raise PrivateRAGError("No extractable document content available for re-indexing.")

    next_version = int(doc.get("doc_version", 1)) + 1
    update_rag_document_state(
        doc_id=doc_id,
        user_id=user_id,
        status="extracting",
        extracted_text=cleaned_text,
        content_hash=compute_content_hash(cleaned_text),
        doc_version=next_version,
    )
    return _run_indexing_pipeline_for_doc(
        doc_id=doc_id,
        user_id=user_id,
        page_spans=page_spans,
        cleaned_text=cleaned_text,
        source_type=doc["source_type"],
        doc_version=next_version,
        cfg=cfg,
    )


def delete_indexed_document(
    *,
    user_id: int,
    doc_id: int,
    settings: Optional[Settings] = None,
) -> bool:
    """Delete an owned document record, stored file, DB chunks, and Chroma vectors."""
    cfg = settings or get_settings()
    meta = delete_rag_document(doc_id=doc_id, user_id=user_id)
    if meta is None:
        return False

    collection_name = meta.get("chroma_collection") or collection_for_source_type(meta["source_type"])
    _delete_vectors_from_chroma(
        user_id=user_id,
        document_id=doc_id,
        collection_name=collection_name,
        cfg=cfg,
    )
    if meta.get("stored_filename") and meta["source_type"] != "resume":
        safe_name = Path(meta["stored_filename"]).name
        target = (cfg.resolved_assistant_upload_dir / safe_name).resolve()
        if target.parent == cfg.resolved_assistant_upload_dir and target.is_file():
            target.unlink()
    return True


def delete_resume_vectors(
    *,
    user_id: int,
    resume_id: int,
    settings: Optional[Settings] = None,
) -> None:
    cfg = settings or get_settings()
    deleted = delete_rag_documents_by_resume(resume_id=resume_id, user_id=user_id)
    for meta in deleted:
        col_candidates = {
            PRIVATE_RESUMES_COLLECTION,
            f"{PRIVATE_RESUMES_COLLECTION}_hash128",
            f"{PRIVATE_RESUMES_COLLECTION}_onnx_int8",
            meta.get("chroma_collection") or PRIVATE_RESUMES_COLLECTION,
        }
        for col_name in col_candidates:
            _delete_vectors_from_chroma(
                user_id=user_id,
                document_id=int(meta["id"]),
                collection_name=col_name,
                cfg=cfg,
            )


def _rehydrate_chroma_if_missing(
    *,
    collection_name: str,
    authorized_chunks: Sequence[Dict[str, Any]],
    cfg: Settings,
) -> None:
    """Repopulate private ChromaDB vectors from Turso chunks cleanly after container restarts."""
    if not _use_chromadb(cfg) or not authorized_chunks:
        return
    col = _get_chroma_collection(cfg.resolved_chroma_dir, collection_name)
    doc_ids = sorted({int(c["document_id"]) for c in authorized_chunks})
    user_id = int(authorized_chunks[0]["user_id"])

    existing_ids: set[str] = set()
    try:
        where_filter = (
            {"$and": [{"user_id": user_id}, {"document_id": doc_ids[0]}]}
            if len(doc_ids) == 1
            else {"$and": [{"user_id": user_id}, {"document_id": {"$in": doc_ids}}]}
        )
        res = col.get(where=where_filter, include=[])
        existing_ids = set(res.get("ids") or [])
    except Exception:
        existing_ids = set()

    missing_chunks = [c for c in authorized_chunks if c["chunk_uid"] not in existing_ids]
    if not missing_chunks:
        return

    embedder = get_embedding_provider(cfg)
    needs_embed = [c for c in missing_chunks if not c.get("embedding")]
    if needs_embed:
        new_vecs = embedder.embed_texts([c["content"] for c in needs_embed])
        for c, v in zip(needs_embed, new_vecs):
            c["embedding"] = v

    ids = [str(c["chunk_uid"]) for c in missing_chunks]
    docs = [str(c["content"]) for c in missing_chunks]
    vecs = [list(c["embedding"]) for c in missing_chunks]
    metas: List[Dict[str, Any]] = []
    for c in missing_chunks:
        meta: Dict[str, Any] = {
            "user_id": int(c["user_id"]),
            "document_id": int(c["document_id"]),
            "document_name": str(c["original_filename"]),
            "document_type": str(c["file_type"]),
            "source_type": str(c["source_type"]),
            "chunk_id": str(c["chunk_uid"]),
            "chunk_index": int(c["chunk_index"]),
            "section_name": str(c.get("section_name") or ""),
            "doc_version": int(c.get("doc_version", 1)),
            "created_at": str(c.get("created_at") or ""),
        }
        if c.get("resume_id") is not None:
            meta["resume_id"] = int(c["resume_id"])
        if c.get("page_number") is not None:
            meta["page_number"] = int(c["page_number"])
        metas.append(meta)
    col.upsert(ids=ids, documents=docs, embeddings=vecs, metadatas=metas)


def is_summary_or_broad_query(query: str) -> bool:
    return bool(_BROAD_SUMMARY_RE.search(query or ""))


def contextualize_followup_query(
    question: str,
    recent_history: Sequence[Dict[str, Any]],
) -> str:
    """Expand short follow-up questions using recent user topic without altering explicit facts."""
    q = (question or "").strip()
    if not recent_history:
        return q
    if len(q.split()) <= 10 or _FOLLOWUP_PRONOUN_RE.search(q):
        prev_user_turns = [h["message"] for h in recent_history if h.get("role") == "user"]
        if prev_user_turns:
            anchor = prev_user_turns[-1].strip()[:180]
            if anchor.lower() != q.lower():
                return f"{anchor} — {q}"
    return q


def _extract_query_terms(text: str) -> Tuple[List[str], List[str]]:
    """Extract informative keywords and high-specificity compound/alphanumeric identifiers."""
    low = (text or "").lower()
    tokens = [t for t in re.findall(r"[a-z0-9][a-z0-9_.\-+/]{1,}", low) if t not in _QUERY_STOPWORDS and len(t) >= 2]
    identifiers = [
        t for t in tokens
        if any(ch.isdigit() for ch in t) or "-" in t or "." in t or "_" in t or "/" in t or len(t) >= 7
    ]
    return list(dict.fromkeys(tokens)), list(dict.fromkeys(identifiers))


def _compute_lexical_overlap(query: str, content: str) -> float:
    tokens, identifiers = _extract_query_terms(query)
    if not tokens:
        return 0.0
    doc_low = (content or "").lower()
    matched_tokens = sum(1 for tok in tokens if tok in doc_low)
    token_ratio = matched_tokens / len(tokens)
    if not identifiers:
        return min(1.0, token_ratio)
    matched_ids = sum(1 for ident in identifiers if ident in doc_low)
    id_ratio = matched_ids / len(identifiers)
    return min(1.0, 0.55 * token_ratio + 0.45 * id_ratio)


def _compute_meta_affinity(query: str, section_name: str, source_name: str) -> float:
    boost = 0.0
    if section_name:
        for pat, preferred_sections in _SECTION_QUERY_HINTS:
            if pat.search(query) and section_name in preferred_sections:
                boost += 0.65
                break
    doc_stem = re.sub(r"\.[a-z0-9]+$", "", (source_name or "").lower()).replace("_", " ").replace("-", " ")
    q_low = (query or "").lower()
    stem_words = [w for w in doc_stem.split() if len(w) >= 4 and w not in ("resume", "notes", "document")]
    if stem_words and any(w in q_low for w in stem_words):
        boost += 0.35
    return min(1.0, boost)


def _token_jaccard(text_a: str, text_b: str) -> float:
    set_a = set(re.findall(r"[a-z0-9]+", (text_a or "").lower()))
    set_b = set(re.findall(r"[a-z0-9]+", (text_b or "").lower()))
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def score_and_prune_chunks(
    *,
    query: str,
    candidates: Sequence[Dict[str, Any]],
    top_k: int = 4,
    min_similarity: float = 0.12,
    broad_intent: bool = False,
    adaptive: bool = True,
    relative_cutoff: float = 0.72,
    min_rank_score: float = 0.24,
) -> List[Dict[str, Any]]:
    """Hybrid semantic+lexical+section reranker with duplicate suppression and adaptive pruning."""
    if not candidates:
        return []

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for item in candidates:
        sem = max(0.0, min(1.0, float(item.get("similarity", 0.0))))
        lex = _compute_lexical_overlap(query, item.get("content") or "")
        meta = _compute_meta_affinity(query, item.get("section_name") or "", item.get("source_name") or "")
        rank_score = round(min(1.0, 0.66 * sem + 0.26 * lex + 0.08 * meta), 4)
        enriched = {**item, "lexical_score": round(lex, 4), "rank_score": rank_score}
        scored.append((rank_score, enriched))

    scored.sort(key=lambda pair: (pair[0], pair[1].get("similarity", 0.0)), reverse=True)
    passing = [
        pair for pair in scored
        if pair[1]["similarity"] >= min_similarity or pair[1]["lexical_score"] >= 0.45
    ]
    pool = passing if passing else scored[: min(2, len(scored))]

    selected: List[Dict[str, Any]] = []
    top_score = pool[0][0] if pool else 0.0
    limit = max(1, int(top_k))

    for rank_score, item in pool:
        if len(selected) >= limit:
            break
        if not broad_intent and selected and any(
            _token_jaccard(item.get("content", ""), prev.get("content", "")) >= 0.74
            for prev in selected
        ):
            continue
        if adaptive and not broad_intent and len(selected) >= 1:
            if rank_score < top_score * relative_cutoff or rank_score < min_rank_score:
                break
        selected.append(item)

    # For cross-document comparison/matching cues, ensure at least 1 strong chunk from a 2nd relevant document
    if _MULTI_DOC_CUE_RE.search(query or "") and len(selected) < limit:
        seen_docs = {int(item.get("document_id", 0)) for item in selected}
        if len(seen_docs) == 1:
            for rank_score, item in pool:
                if len(selected) >= limit:
                    break
                doc_id = int(item.get("document_id", 0))
                if doc_id not in seen_docs and rank_score >= max(min_rank_score * 0.9, top_score * 0.52):
                    selected.append(item)
                    seen_docs.add(doc_id)

    return selected


def _format_chunk_item(
    *,
    chunk_uid: str,
    doc_id: int,
    source_name: str,
    document_type: str,
    source_type: str,
    section_name: str,
    page_number: Optional[int],
    chunk_index: int,
    content: str,
    similarity: float,
    category: str,
) -> Dict[str, Any]:
    return {
        "chunk_uid": chunk_uid,
        "document_id": doc_id,
        "source_name": source_name,
        "document_type": document_type,
        "source_type": source_type,
        "section_name": section_name,
        "page_number": page_number,
        "chunk_index": chunk_index,
        "content": content,
        "excerpt": content[:320].strip(),
        "similarity": round(max(0.0, min(1.0, float(similarity))), 4),
        "category": category or source_type,
    }


def _reconcile_provider_and_vectors(
    *,
    query: str,
    authorized_chunks: List[Dict[str, Any]],
    cfg: Settings,
) -> Tuple[BaseEmbeddingProvider, List[float], Dict[str, Any]]:
    """Ensure query and document vectors use a strictly compatible embedding model & dimension."""
    embedder = get_embedding_provider(cfg)
    fallback_active = False
    fallback_reason = ""
    reindexed_doc_ids: List[int] = []

    try:
        query_vec = embedder.embed_query(query)
        active_embedder = embedder
    except EmbeddingError as exc:
        fallback_active = True
        fallback_reason = str(exc)
        candidate_fb = get_fallback_embedding_provider(cfg, exclude_kind=getattr(embedder, "provider_kind", ""))
        logger.warning(
            "Primary embedder %s failed (%s); using fallback %s.",
            embedder.model_name,
            exc,
            candidate_fb.model_name,
        )
        try:
            active_embedder = candidate_fb
            query_vec = active_embedder.embed_query(query)
        except EmbeddingError:
            active_embedder = LightweightHashEmbeddingProvider()
            query_vec = active_embedder.embed_query(query)

    # Check document vector provenance compatibility against active_embedder
    by_doc: Dict[int, List[Dict[str, Any]]] = {}
    for ch in authorized_chunks:
        by_doc.setdefault(int(ch["document_id"]), []).append(ch)

    for doc_id, doc_chunks in by_doc.items():
        first = doc_chunks[0]
        stored_vec = first.get("embedding") or []
        stored_dim = int(first.get("embedding_dim") or len(stored_vec) or 0)
        stored_model = str(first.get("embedding_model") or "")
        if is_vector_compatible(stored_dim, stored_model, active_embedder) and len(stored_vec) == len(query_vec):
            continue

        if not fallback_active:
            try:
                user_id = int(first["user_id"])
                next_ver = max(int(c.get("doc_version", 1)) for c in doc_chunks) + 1
                new_vecs = active_embedder.embed_texts([c["content"] for c in doc_chunks])
                if len(new_vecs) != len(doc_chunks):
                    raise EmbeddingError("Re-indexing batch vector count mismatch.")
                new_col = collection_for_source_type(
                    str(first["source_type"]), getattr(active_embedder, "provider_kind", None)
                )
                updated_rows: List[Dict[str, Any]] = []
                for c, nv in zip(doc_chunks, new_vecs):
                    digest = str(c["chunk_uid"]).split("_")[-1]
                    c["doc_version"] = next_ver
                    c["chunk_uid"] = f"doc_{doc_id}_v{next_ver}_c{c['chunk_index']}_{digest}"
                    c["embedding"] = nv
                    c["embedding_dim"] = len(nv)
                    c["embedding_model"] = active_embedder.model_name
                    c["chroma_collection"] = new_col
                    updated_rows.append(c)

                save_rag_document_chunks(
                    doc_id=doc_id,
                    user_id=user_id,
                    chunks=updated_rows,
                    doc_version=next_ver,
                )
                update_rag_document_state(
                    doc_id=doc_id,
                    user_id=user_id,
                    status="ready",
                    doc_version=next_ver,
                    embedding_model=active_embedder.model_name,
                    chroma_collection=new_col,
                    mark_indexed=True,
                )
                reindexed_doc_ids.append(doc_id)
                continue
            except EmbeddingError as exc:
                fallback_active = True
                fallback_reason = str(exc)
                logger.warning("Safe version re-indexing deferred (%s); degrading cleanly to hash+lexical.", exc)
                active_embedder = LightweightHashEmbeddingProvider()
                query_vec = active_embedder.embed_query(query)

        # Transient fallback: never compare incompatible vectors; compute ephemeral 128-d hash in memory only
        temp_vecs = active_embedder.embed_texts([c["content"] for c in doc_chunks])
        for c, tv in zip(doc_chunks, temp_vecs):
            c["embedding"] = tv
            c["embedding_dim"] = len(tv)

    # Re-apply ephemeral fallback in case a later document triggered fallback mid-loop
    if fallback_active and active_embedder.provider_kind == "lightweight_hash_128":
        for ch in authorized_chunks:
            vec = ch.get("embedding") or []
            if len(vec) != len(query_vec):
                ch["embedding"] = active_embedder.embed_query(ch["content"])
                ch["embedding_dim"] = len(query_vec)

    has_chroma = _use_chromadb(cfg) and not fallback_active
    storage = "chromadb" if has_chroma else "turso-db"
    if active_embedder.provider_kind == "lightweight_hash_128":
        label = f"{storage}+lightweight-hash-128+hybrid-lexical"
    elif active_embedder.provider_kind == "onnx_minilm_int8":
        label = f"{storage}+onnx-quint8/{active_embedder.model_name}"
    elif active_embedder.provider_kind == "huggingface_inference_api":
        label = f"{storage}+huggingface-inference/{active_embedder.model_name}"
    else:
        label = f"{storage}+local/{active_embedder.model_name}"

    meta = {
        "retrieval_backend": label,
        "fallback_active": fallback_active,
        "fallback_reason": fallback_reason,
        "embedding_provider": getattr(active_embedder, "provider_kind", "custom"),
        "embedding_model": active_embedder.model_name,
        "embedding_dim": len(query_vec),
        "is_semantic_embeddings": bool(getattr(active_embedder, "is_semantic", False)),
        "reindexed_doc_ids": reindexed_doc_ids,
    }
    return active_embedder, query_vec, meta


def _score_sql_chunks_into(
    chunks: Sequence[Dict[str, Any]],
    query_vec: Sequence[float],
    scored_by_uid: Dict[str, Dict[str, Any]],
) -> None:
    """Compute exact cosine similarity over authorized SQLite/Turso chunks."""
    for c in chunks:
        vec = c.get("embedding") or []
        if len(vec) != len(query_vec):
            raise PrivateRAGError(
                f"Vector dimension mismatch aborted safely ({len(vec)} vs {len(query_vec)})."
            )
        sim = max(0.0, min(1.0, cosine_similarity(query_vec, vec)))
        uid = str(c["chunk_uid"])
        prev = scored_by_uid.get(uid)
        item = _format_chunk_item(
            chunk_uid=uid,
            doc_id=int(c["document_id"]),
            source_name=str(c["original_filename"]),
            document_type=str(c["file_type"]),
            source_type=str(c["source_type"]),
            section_name=str(c.get("section_name") or ""),
            page_number=int(c["page_number"]) if c.get("page_number") is not None else None,
            chunk_index=int(c["chunk_index"]),
            content=str(c["content"]),
            similarity=sim,
            category=str(c.get("section_name") or c["source_type"]),
        )
        if prev is None or item["similarity"] > prev["similarity"]:
            scored_by_uid[uid] = item


def _retrieve_private_chunks_internal(
    *,
    user_id: int,
    query: str,
    source_types: Sequence[str],
    document_ids: Optional[Sequence[int]] = None,
    resume_id: Optional[int] = None,
    top_k: Optional[int] = None,
    min_similarity: Optional[float] = None,
    settings: Optional[Settings] = None,
) -> Tuple[List[Dict[str, Any]], float, Dict[str, Any]]:
    """Retrieve strictly user-owned private chunks + exact active provider telemetry."""
    t0 = time.perf_counter()
    cfg = settings or get_settings()
    limit_k = max(1, min(int(top_k or cfg.RAG_TOP_K), 12))
    threshold = float(cfg.RAG_MIN_SIMILARITY if min_similarity is None else min_similarity)

    authorized_chunks = get_authorized_rag_chunks(
        user_id=user_id,
        document_ids=document_ids,
        source_types=source_types,
        resume_id=resume_id,
    )
    if not authorized_chunks:
        return [], round((time.perf_counter() - t0) * 1000, 2), {"retrieval_backend": get_retrieval_backend_label(cfg), "fallback_active": False}

    active_embedder, query_vec, backend_meta = _reconcile_provider_and_vectors(
        query=query,
        authorized_chunks=authorized_chunks,
        cfg=cfg,
    )
    broad_intent = is_summary_or_broad_query(query)

    scored_by_uid: Dict[str, Dict[str, Any]] = {}
    auth_doc_ids_by_col: Dict[str, List[int]] = {}
    for c in authorized_chunks:
        col_name = c.get("chroma_collection") or collection_for_source_type(
            c["source_type"], getattr(active_embedder, "provider_kind", None)
        )
        auth_doc_ids_by_col.setdefault(col_name, []).append(int(c["document_id"]))

    if _use_chromadb(cfg) and not backend_meta["fallback_active"]:
        for col_name, doc_ids in auth_doc_ids_by_col.items():
            unique_doc_ids = sorted(set(doc_ids))
            col_chunks = [
                c for c in authorized_chunks
                if (c.get("chroma_collection") or collection_for_source_type(c["source_type"], getattr(active_embedder, "provider_kind", None))) == col_name
            ]
            _rehydrate_chroma_if_missing(
                collection_name=col_name,
                authorized_chunks=col_chunks,
                cfg=cfg,
            )
            col = _get_chroma_collection(cfg.resolved_chroma_dir, col_name)
            total_in_col = col.count()
            if total_in_col == 0:
                continue

            where_filter: Dict[str, Any] = (
                {"$and": [{"user_id": int(user_id)}, {"document_id": unique_doc_ids[0]}]}
                if len(unique_doc_ids) == 1
                else {"$and": [{"user_id": int(user_id)}, {"document_id": {"$in": unique_doc_ids}}]}
            )
            n_req = min(max(limit_k * 3, len(col_chunks) if broad_intent else 10), total_in_col)
            try:
                result = col.query(
                    query_embeddings=[query_vec],
                    n_results=max(1, n_req),
                    where=where_filter,
                    include=["documents", "metadatas", "distances"],
                )
            except Exception as exc:
                logger.warning("Chroma query failed for %s (%s); scoring SQL chunks cleanly.", col_name, exc)
                _score_sql_chunks_into(col_chunks, query_vec, scored_by_uid)
                continue
            docs = (result.get("documents") or [[]])[0]
            metas = (result.get("metadatas") or [[]])[0]
            dists = (result.get("distances") or [[]])[0]
            for doc_text, meta, dist in zip(docs, metas, dists):
                if int(meta.get("user_id", -1)) != int(user_id):
                    continue
                doc_id = int(meta.get("document_id", 0))
                if doc_id not in unique_doc_ids:
                    continue
                sim = max(0.0, min(1.0, 1.0 - float(dist)))
                uid = str(meta.get("chunk_id") or "")
                item = _format_chunk_item(
                    chunk_uid=uid,
                    doc_id=doc_id,
                    source_name=str(meta.get("document_name") or "Document"),
                    document_type=str(meta.get("document_type") or ""),
                    source_type=str(meta.get("source_type") or "document"),
                    section_name=str(meta.get("section_name") or ""),
                    page_number=int(meta["page_number"]) if meta.get("page_number") is not None else None,
                    chunk_index=int(meta.get("chunk_index", 0)),
                    content=str(doc_text or ""),
                    similarity=sim,
                    category=str(meta.get("section_name") or meta.get("source_type") or "document"),
                )
                prev = scored_by_uid.get(uid)
                if prev is None or item["similarity"] > prev["similarity"]:
                    scored_by_uid[uid] = item
    else:
        _score_sql_chunks_into(authorized_chunks, query_vec, scored_by_uid)

    candidates = list(scored_by_uid.values())
    pruned = score_and_prune_chunks(
        query=query,
        candidates=candidates,
        top_k=limit_k,
        min_similarity=threshold,
        broad_intent=broad_intent,
        adaptive=True,
    )

    if broad_intent:
        chosen_by_uid: Dict[str, Dict[str, Any]] = {item["chunk_uid"]: item for item in pruned}
        max_broad = min(14, len(authorized_chunks))
        for c in authorized_chunks:
            if len(chosen_by_uid) >= max_broad:
                break
            uid = str(c["chunk_uid"])
            if uid not in chosen_by_uid:
                base_sim = scored_by_uid[uid]["similarity"] if uid in scored_by_uid else 0.0
                chosen_by_uid[uid] = _format_chunk_item(
                    chunk_uid=uid,
                    doc_id=int(c["document_id"]),
                    source_name=str(c["original_filename"]),
                    document_type=str(c["file_type"]),
                    source_type=str(c["source_type"]),
                    section_name=str(c.get("section_name") or ""),
                    page_number=int(c["page_number"]) if c.get("page_number") is not None else None,
                    chunk_index=int(c["chunk_index"]),
                    content=str(c["content"]),
                    similarity=base_sim,
                    category=str(c.get("section_name") or c["source_type"]),
                )
        final_chunks = sorted(
            chosen_by_uid.values(),
            key=lambda x: (x["document_id"], x["chunk_index"]),
        )
    else:
        final_chunks = pruned

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    return final_chunks, duration_ms, backend_meta


def retrieve_private_chunks(
    *,
    user_id: int,
    query: str,
    source_types: Sequence[str],
    document_ids: Optional[Sequence[int]] = None,
    resume_id: Optional[int] = None,
    top_k: Optional[int] = None,
    min_similarity: Optional[float] = None,
    settings: Optional[Settings] = None,
) -> Tuple[List[Dict[str, Any]], float]:
    """Retrieve strictly user-owned private document/resume chunks via ChromaDB or DB cosine fallback."""
    chunks, duration_ms, _ = _retrieve_private_chunks_internal(
        user_id=user_id,
        query=query,
        source_types=source_types,
        document_ids=document_ids,
        resume_id=resume_id,
        top_k=top_k,
        min_similarity=min_similarity,
        settings=settings,
    )
    return chunks, duration_ms


def retrieve_for_assistant_mode(
    *,
    user_id: int,
    mode: str,
    query: str,
    resume_id: Optional[int] = None,
    document_ids: Optional[Sequence[int]] = None,
    has_jd_text: bool = False,
    recent_history: Sequence[Dict[str, Any]] = (),
    top_k: Optional[int] = None,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Execute mode-specific retrieval across isolated private and shared collections."""
    cfg = settings or get_settings()
    rewritten_query = contextualize_followup_query(query, recent_history)
    private_chunks: List[Dict[str, Any]] = []
    shared_chunks: List[Dict[str, Any]] = []
    private_meta: Dict[str, Any] = {
        "retrieval_backend": get_retrieval_backend_label(cfg),
        "fallback_active": False,
        "fallback_reason": "",
    }
    t0 = time.perf_counter()

    if mode == "general":
        try:
            raw_shared = retrieve_shared_kb_chunks(
                query=rewritten_query,
                top_k=int(top_k or cfg.RAG_TOP_K),
                settings=cfg,
            )
            for idx, item in enumerate(raw_shared):
                shared_chunks.append(
                    _format_chunk_item(
                        chunk_uid=f"kb_{item.get('source_path', item.get('source_name', 'kb'))}_{item.get('chunk_index', idx)}",
                        doc_id=0,
                        source_name=str(item.get("source_name") or "Knowledge Base"),
                        document_type="txt",
                        source_type="knowledge_base",
                        section_name=str(item.get("category") or "general"),
                        page_number=None,
                        chunk_index=int(item.get("chunk_index", idx)),
                        content=str(item.get("content") or ""),
                        similarity=float(item.get("similarity", 0.0)),
                        category=str(item.get("category") or "general"),
                    )
                )
        except Exception as exc:
            logger.warning("Shared KB retrieval unavailable: %s", exc)
            shared_chunks = []

    elif mode == "resume":
        if resume_id is None:
            raise PrivateRAGError("Please select a resume before asking questions in Chat with Resume mode.")
        ensure_resume_indexed(user_id=user_id, resume_id=int(resume_id), settings=cfg)
        private_chunks, _, private_meta = _retrieve_private_chunks_internal(
            user_id=user_id,
            query=rewritten_query,
            source_types=("resume",),
            resume_id=int(resume_id),
            top_k=top_k,
            settings=cfg,
        )

    elif mode == "documents":
        clean_doc_ids = [int(x) for x in (document_ids or []) if int(x) > 0]
        if resume_id is not None:
            res_doc = ensure_resume_indexed(user_id=user_id, resume_id=int(resume_id), settings=cfg)
            clean_doc_ids.append(int(res_doc["id"]))
        if not clean_doc_ids and not has_jd_text:
            raise PrivateRAGError("Please select or upload at least one document for Chat with Documents mode.")
        if clean_doc_ids:
            private_chunks, _, private_meta = _retrieve_private_chunks_internal(
                user_id=user_id,
                query=rewritten_query,
                source_types=("document", "job_description", "resume"),
                document_ids=sorted(set(clean_doc_ids)),
                top_k=top_k,
                settings=cfg,
            )

    elif mode == "mentor":
        if resume_id is not None:
            res_doc = ensure_resume_indexed(user_id=user_id, resume_id=int(resume_id), settings=cfg)
            r_chunks, _, private_meta = _retrieve_private_chunks_internal(
                user_id=user_id,
                query=rewritten_query,
                source_types=("resume",),
                document_ids=[int(res_doc["id"])],
                top_k=min(int(top_k or cfg.RAG_TOP_K), 4),
                settings=cfg,
            )
            private_chunks.extend(r_chunks)
        clean_doc_ids = [int(x) for x in (document_ids or []) if int(x) > 0]
        if clean_doc_ids:
            d_chunks, _, d_meta = _retrieve_private_chunks_internal(
                user_id=user_id,
                query=rewritten_query,
                source_types=("document", "job_description"),
                document_ids=sorted(set(clean_doc_ids)),
                top_k=3,
                settings=cfg,
            )
            private_chunks.extend(d_chunks)
            if d_meta.get("fallback_active"):
                private_meta = d_meta
        try:
            raw_shared = retrieve_shared_kb_chunks(
                query=rewritten_query,
                top_k=3,
                settings=cfg,
            )
            for idx, item in enumerate(raw_shared):
                shared_chunks.append(
                    _format_chunk_item(
                        chunk_uid=f"kb_{item.get('source_path', item.get('source_name', 'kb'))}_{item.get('chunk_index', idx)}",
                        doc_id=0,
                        source_name=str(item.get("source_name") or "Knowledge Base"),
                        document_type="txt",
                        source_type="knowledge_base",
                        section_name=str(item.get("category") or "general"),
                        page_number=None,
                        chunk_index=int(item.get("chunk_index", idx)),
                        content=str(item.get("content") or ""),
                        similarity=float(item.get("similarity", 0.0)),
                        category=str(item.get("category") or "general"),
                    )
                )
        except Exception:
            shared_chunks = []
    else:
        raise PrivateRAGError(f"Unsupported assistant mode: {mode}")

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    return {
        "mode": mode,
        "rewritten_query": rewritten_query,
        "private_chunks": private_chunks,
        "shared_chunks": shared_chunks,
        "all_chunks": private_chunks + shared_chunks,
        "retrieval_duration_ms": duration_ms,
        "retrieval_backend": private_meta.get("retrieval_backend") or get_retrieval_backend_label(cfg),
        "fallback_active": bool(private_meta.get("fallback_active", False)),
        "fallback_reason": str(private_meta.get("fallback_reason") or ""),
        "embedding_provider": str(private_meta.get("embedding_provider") or getattr(get_embedding_provider(cfg), "provider_kind", "")),
        "embedding_dim": int(private_meta.get("embedding_dim") or getattr(get_embedding_provider(cfg), "expected_dim", 0) or 0),
        "is_semantic_embeddings": bool(private_meta.get("is_semantic_embeddings", getattr(get_embedding_provider(cfg), "is_semantic", False))),
        "reindexed_doc_ids": list(private_meta.get("reindexed_doc_ids") or []),
    }


_SKILL_TOKEN_STOPWORDS = frozenset(
    {
        "and", "or", "the", "with", "for", "from", "into", "using", "build", "work",
        "experience", "years", "year", "role", "required", "preferred", "strong",
        "skills", "knowledge", "good", "excellent", "ability", "team", "develop",
    }
)


def compute_explainable_jd_coverage(
    *,
    resume_text: str,
    profile_skills: Sequence[str],
    jd_keywords: Sequence[str],
) -> Dict[str, Any]:
    """Compute a transparent, explainable keyword/requirement coverage ratio (not hiring probability)."""
    haystack = (resume_text or "").lower() + "\n" + " ".join(s.lower() for s in profile_skills)
    normalized_reqs: List[str] = []
    seen = set()
    for item in jd_keywords:
        cleaned = str(item or "").strip()
        low = cleaned.lower()
        if cleaned and low not in seen and low not in _SKILL_TOKEN_STOPWORDS:
            seen.add(low)
            normalized_reqs.append(cleaned)

    matched: List[str] = []
    missing: List[str] = []
    for req in normalized_reqs:
        if req.lower() in haystack:
            matched.append(req)
        else:
            missing.append(req)

    total = len(normalized_reqs)
    pct = round((len(matched) / total) * 100, 1) if total > 0 else 0.0
    return {
        "matched_count": len(matched),
        "total_extracted_requirements": total,
        "coverage_percentage": pct,
        "formula": "matched_extracted_requirements / total_extracted_requirements * 100 (coverage metric, not hiring probability)",
        "matched_requirements": matched,
        "missing_requirements": missing,
    }
