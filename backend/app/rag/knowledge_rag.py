import hashlib
import importlib.util
import logging
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from app.config import Settings, get_settings
from app.rag.embeddings import chunk_document, cosine_similarity, get_embedding_provider
from app.services.resume_extractor import validate_and_extract_resume

logger = logging.getLogger("vidyamitra.rag.knowledge")

COLLECTION_NAME = "vidyamitra_knowledge"
SUPPORTED_KB_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}


class KnowledgeBaseError(Exception):
    """Raised when knowledge base loading, indexing, or retrieval fails."""


def _use_chromadb(cfg: Settings) -> bool:
    backend = (cfg.RAG_BACKEND or "auto").strip().lower()
    if backend == "lightweight":
        return False
    return importlib.util.find_spec("chromadb") is not None


def _load_file_text(file_path: Path) -> str:
    ext = file_path.suffix.lower()
    if ext in (".txt", ".md"):
        return file_path.read_text(encoding="utf-8", errors="ignore").strip()
    if ext in (".pdf", ".docx"):
        _, _, extracted = validate_and_extract_resume(
            file_path.name, file_path.read_bytes(), max_size_bytes=10 * 1024 * 1024
        )
        return extracted
    return ""


def _get_collection(chroma_dir: Path):
    try:
        os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
        import chromadb

        client = chromadb.PersistentClient(path=str(chroma_dir))
        return client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
    except Exception as exc:
        raise KnowledgeBaseError("Unable to initialize ChromaDB collection.") from exc


def _load_kb_chunks_lightweight(kb_path: Path, category: Optional[str] = None) -> List[Dict[str, Any]]:
    if not kb_path.exists():
        return []
    items: List[Dict[str, Any]] = []
    for file_path in sorted(kb_path.rglob("*")):
        if not file_path.is_file() or file_path.suffix.lower() not in SUPPORTED_KB_EXTENSIONS:
            continue
        rel_path = file_path.relative_to(kb_path).as_posix()
        doc_cat = file_path.relative_to(kb_path).parts[0] if len(file_path.relative_to(kb_path).parts) > 1 else "general"
        if category and doc_cat != category:
            continue
        text = _load_file_text(file_path)
        if not text:
            continue
        for idx, chunk in enumerate(chunk_document(text)):
            items.append(
                {
                    "content": chunk,
                    "source_name": file_path.name,
                    "source_path": rel_path,
                    "category": doc_cat,
                    "chunk_index": idx,
                }
            )
    return items


def ingest_knowledge_base(
    knowledge_dir: Optional[Path] = None,
    chroma_dir: Optional[Path] = None,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Idempotently load, chunk, embed, and upsert trusted career documents into ChromaDB."""
    cfg = settings or get_settings()
    kb_path = (knowledge_dir or cfg.resolved_knowledge_dir).resolve()

    if not kb_path.exists():
        raise KnowledgeBaseError("Knowledge base directory does not exist.")

    if not _use_chromadb(cfg):
        chunks = _load_kb_chunks_lightweight(kb_path)
        unique_files = {c["source_path"] for c in chunks}
        return {
            "indexed_files": len(unique_files),
            "skipped_unchanged_files": 0,
            "total_chunks": len(chunks),
        }

    vec_path = (chroma_dir or cfg.resolved_chroma_dir).resolve()
    collection = _get_collection(vec_path)
    embedder = get_embedding_provider(cfg)

    indexed_files = 0
    skipped_files = 0
    total_chunks = 0

    for file_path in sorted(kb_path.rglob("*")):
        if not file_path.is_file() or file_path.suffix.lower() not in SUPPORTED_KB_EXTENSIONS:
            continue

        rel_path = file_path.relative_to(kb_path).as_posix()
        category = file_path.relative_to(kb_path).parts[0] if len(file_path.relative_to(kb_path).parts) > 1 else "general"
        text = _load_file_text(file_path)
        if not text:
            continue

        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        existing = collection.get(where={"source_path": rel_path}, include=["metadatas"])
        existing_ids = existing.get("ids") or []
        existing_metas = existing.get("metadatas") or []

        if existing_ids and existing_metas and existing_metas[0].get("content_hash") == content_hash:
            skipped_files += 1
            total_chunks += len(existing_ids)
            continue

        if existing_ids:
            collection.delete(ids=existing_ids)

        chunks = chunk_document(text)
        if not chunks:
            continue

        vectors = embedder.embed_texts(chunks)
        chunk_ids = [f"{rel_path}::chunk_{idx}" for idx in range(len(chunks))]
        metadatas = [
            {
                "source_name": file_path.name,
                "source_path": rel_path,
                "category": category,
                "chunk_index": idx,
                "content_hash": content_hash,
            }
            for idx in range(len(chunks))
        ]
        collection.upsert(
            ids=chunk_ids,
            documents=chunks,
            embeddings=vectors,
            metadatas=metadatas,
        )
        indexed_files += 1
        total_chunks += len(chunks)

    return {
        "indexed_files": indexed_files,
        "skipped_unchanged_files": skipped_files,
        "total_chunks": total_chunks,
    }


def list_indexed_documents(
    chroma_dir: Optional[Path] = None,
    settings: Optional[Settings] = None,
) -> List[Dict[str, Any]]:
    """List distinct documents currently indexed in ChromaDB (or knowledge directory in lightweight mode)."""
    cfg = settings or get_settings()
    if not _use_chromadb(cfg):
        by_src: Dict[str, Dict[str, Any]] = {}
        for item in _load_kb_chunks_lightweight(cfg.resolved_knowledge_dir):
            src = item["source_path"]
            if src not in by_src:
                by_src[src] = {
                    "source_name": item["source_name"],
                    "source_path": src,
                    "category": item["category"],
                    "chunks": 0,
                }
            by_src[src]["chunks"] += 1
        return list(by_src.values())

    collection = _get_collection((chroma_dir or cfg.resolved_chroma_dir).resolve())
    data = collection.get(include=["metadatas"])
    by_source: Dict[str, Dict[str, Any]] = {}
    for meta in data.get("metadatas") or []:
        src = meta.get("source_path", "unknown")
        if src not in by_source:
            by_source[src] = {
                "source_name": meta.get("source_name", src),
                "source_path": src,
                "category": meta.get("category", "general"),
                "chunks": 0,
            }
        by_source[src]["chunks"] += 1
    return list(by_source.values())


def retrieve_relevant_chunks(
    query: str,
    top_k: int = 4,
    category: Optional[str] = None,
    chroma_dir: Optional[Path] = None,
    settings: Optional[Settings] = None,
) -> List[Dict[str, Any]]:
    """Retrieve top-k semantically relevant knowledge base chunks with citations."""
    cfg = settings or get_settings()

    if not _use_chromadb(cfg):
        candidates = _load_kb_chunks_lightweight(cfg.resolved_knowledge_dir, category=category)
        if not candidates:
            return []
        embedder = get_embedding_provider(cfg)
        q_vec = embedder.embed_query(query)
        q_tokens = set(re.findall(r"[a-z0-9_+#]+", (query or "").lower()))
        scored = []
        for item in candidates:
            c_vec = embedder.embed_query(item["content"])
            cos = cosine_similarity(q_vec, c_vec)
            c_tokens = set(re.findall(r"[a-z0-9_+#]+", item["content"].lower()))
            overlap = len(q_tokens & c_tokens) / max(1, len(q_tokens))
            sim = round(max(0.0, min(1.0, (cos * 0.7) + (overlap * 0.3))), 4)
            scored.append({**item, "similarity": sim})
        scored.sort(key=lambda x: x["similarity"], reverse=True)
        return scored[: max(top_k, 1)]

    vec_path = (chroma_dir or cfg.resolved_chroma_dir).resolve()
    collection = _get_collection(vec_path)
    if collection.count() == 0:
        return []

    embedder = get_embedding_provider(cfg)
    query_vec = embedder.embed_query(query)
    where_filter = {"category": category} if category else None

    result = collection.query(
        query_embeddings=[query_vec],
        n_results=min(max(top_k, 1), collection.count()),
        where=where_filter,
        include=["documents", "metadatas", "distances"],
    )

    docs = (result.get("documents") or [[]])[0]
    metas = (result.get("metadatas") or [[]])[0]
    dists = (result.get("distances") or [[]])[0]

    chunks: List[Dict[str, Any]] = []
    for doc, meta, dist in zip(docs, metas, dists):
        similarity = round(max(0.0, 1.0 - float(dist)), 4)
        chunks.append(
            {
                "content": doc,
                "source_name": meta.get("source_name", "unknown"),
                "source_path": meta.get("source_path", ""),
                "category": meta.get("category", "general"),
                "chunk_index": int(meta.get("chunk_index", 0)),
                "similarity": similarity,
            }
        )
    return chunks


if __name__ == "__main__":
    summary = ingest_knowledge_base()
    print(
        f"Knowledge base indexed: indexed_files={summary['indexed_files']}, "
        f"skipped_unchanged={summary['skipped_unchanged_files']}, "
        f"total_chunks={summary['total_chunks']}"
    )
