import json
from typing import Any, Dict, List, Optional, Sequence

from app.database.connection import db_connection, db_transaction, execute_batch
from app.database.repository import utc_now_iso, validate_json_text


def _row_to_rag_doc(row: Any, include_text: bool = False) -> Dict[str, Any]:
    item = dict(row)
    if not include_text:
        item.pop("extracted_text", None)
    return item


def _row_to_conversation(row: Any) -> Dict[str, Any]:
    item = dict(row)
    raw_ids = item.pop("selected_document_ids_json", "[]")
    try:
        parsed = json.loads(raw_ids) if raw_ids else []
        item["selected_document_ids"] = [int(x) for x in parsed if isinstance(x, (int, str)) and str(x).isdigit()]
    except (ValueError, TypeError, json.JSONDecodeError):
        item["selected_document_ids"] = []
    return item


def create_rag_document(
    *,
    user_id: int,
    source_type: str,
    original_filename: str,
    stored_filename: str,
    file_type: str,
    file_size_bytes: int,
    content_hash: str = "",
    resume_id: Optional[int] = None,
    status: str = "uploading",
    extracted_text: str = "",
    doc_version: int = 1,
    chroma_collection: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO rag_documents (
                user_id, source_type, resume_id, original_filename, stored_filename,
                file_type, file_size_bytes, content_hash, doc_version, status,
                error_message, extracted_text, chunk_count, embedding_model,
                chunk_size_chars, chunk_overlap_chars, chroma_collection,
                created_at, updated_at, indexed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, 0, '', 0, 0, ?, ?, ?, NULL);
            """,
            (
                user_id,
                source_type,
                resume_id,
                original_filename,
                stored_filename,
                file_type,
                int(file_size_bytes),
                content_hash,
                int(doc_version),
                status,
                extracted_text,
                chroma_collection,
                now,
                now,
            ),
        )
        doc_id = int(cursor.lastrowid)
        row = conn.execute(
            "SELECT * FROM rag_documents WHERE id = ? AND user_id = ?;",
            (doc_id, user_id),
        ).fetchone()
        return _row_to_rag_doc(row, include_text=True)


def update_rag_document_state(
    *,
    doc_id: int,
    user_id: int,
    status: str,
    error_message: str = "",
    content_hash: Optional[str] = None,
    extracted_text: Optional[str] = None,
    chunk_count: Optional[int] = None,
    embedding_model: Optional[str] = None,
    chunk_size_chars: Optional[int] = None,
    chunk_overlap_chars: Optional[int] = None,
    chroma_collection: Optional[str] = None,
    doc_version: Optional[int] = None,
    mark_indexed: bool = False,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    now = utc_now_iso()
    fields: List[str] = ["status = ?", "error_message = ?", "updated_at = ?"]
    params: List[Any] = [status, error_message[:500], now]

    optional_pairs = (
        ("content_hash", content_hash),
        ("extracted_text", extracted_text),
        ("chunk_count", chunk_count),
        ("embedding_model", embedding_model),
        ("chunk_size_chars", chunk_size_chars),
        ("chunk_overlap_chars", chunk_overlap_chars),
        ("chroma_collection", chroma_collection),
        ("doc_version", doc_version),
    )
    for col, val in optional_pairs:
        if val is not None:
            fields.append(f"{col} = ?")
            params.append(val)
    if mark_indexed:
        fields.append("indexed_at = ?")
        params.append(now)

    params.extend([doc_id, user_id])
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            f"UPDATE rag_documents SET {', '.join(fields)} WHERE id = ? AND user_id = ?;",
            params,
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM rag_documents WHERE id = ? AND user_id = ?;",
            (doc_id, user_id),
        ).fetchone()
        return _row_to_rag_doc(row, include_text=False) if row else None


def save_rag_document_chunks(
    *,
    doc_id: int,
    user_id: int,
    chunks: Sequence[Dict[str, Any]],
    doc_version: int,
    db_path: Optional[str] = None,
) -> None:
    """Replace stored chunks and serialized embeddings for an owned rag_document atomically."""
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        conn.execute(
            "DELETE FROM rag_document_chunks WHERE document_id = ? AND user_id = ?;",
            (doc_id, user_id),
        )
        for chunk in chunks:
            emb = chunk.get("embedding") or []
            emb_json = json.dumps([round(float(x), 6) for x in emb]) if emb else "[]"
            page_num = chunk.get("page_number")
            conn.execute(
                """
                INSERT INTO rag_document_chunks (
                    document_id, user_id, chunk_uid, chunk_index, section_name,
                    page_number, content, embedding_json, embedding_dim, doc_version, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    doc_id,
                    user_id,
                    str(chunk["chunk_uid"]),
                    int(chunk["chunk_index"]),
                    str(chunk.get("section_name") or ""),
                    int(page_num) if page_num is not None else None,
                    str(chunk["content"]),
                    emb_json,
                    len(emb),
                    int(doc_version),
                    now,
                ),
            )


def get_ready_document_by_hash(
    *,
    user_id: int,
    content_hash: str,
    source_type: str,
    resume_id: Optional[int] = None,
    embedding_model: Optional[str] = None,
    chunk_size_chars: Optional[int] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return an existing ready rag_document if exact content_hash & indexing config match."""
    if not content_hash:
        return None
    with db_connection(db_path) as conn:
        if resume_id is not None:
            row = conn.execute(
                """
                SELECT * FROM rag_documents
                WHERE user_id = ? AND source_type = ? AND resume_id = ?
                  AND content_hash = ? AND status = 'ready'
                ORDER BY id DESC LIMIT 1;
                """,
                (user_id, source_type, resume_id, content_hash),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT * FROM rag_documents
                WHERE user_id = ? AND source_type = ? AND content_hash = ? AND status = 'ready'
                ORDER BY id DESC LIMIT 1;
                """,
                (user_id, source_type, content_hash),
            ).fetchone()
        if row is None:
            return None
        if embedding_model and row["embedding_model"] != embedding_model:
            return None
        if chunk_size_chars and int(row["chunk_size_chars"]) != int(chunk_size_chars):
            return None
        return _row_to_rag_doc(row, include_text=False)


def get_user_rag_document(
    doc_id: int, user_id: int, include_text: bool = False, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        (cur,) = execute_batch(
            conn,
            (("SELECT * FROM rag_documents WHERE id = ? AND user_id = ?;", (doc_id, user_id)),),
            auto_close=True,
        )
        row = cur.fetchone()
        return _row_to_rag_doc(row, include_text=include_text) if row else None


def get_user_rag_document_by_resume(
    resume_id: int, user_id: int, include_text: bool = False, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        (cur,) = execute_batch(
            conn,
            (
                (
                    "SELECT * FROM rag_documents WHERE resume_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1;",
                    (resume_id, user_id),
                ),
            ),
            auto_close=True,
        )
        row = cur.fetchone()
        return _row_to_rag_doc(row, include_text=include_text) if row else None


def list_user_rag_documents(
    user_id: int,
    source_types: Optional[Sequence[str]] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        if source_types:
            placeholders = ", ".join("?" for _ in source_types)
            sql = (
                f"SELECT id, user_id, source_type, resume_id, original_filename, stored_filename, "
                f"file_type, file_size_bytes, content_hash, doc_version, status, error_message, "
                f"chunk_count, embedding_model, chunk_size_chars, chunk_overlap_chars, "
                f"chroma_collection, created_at, updated_at, indexed_at "
                f"FROM rag_documents WHERE user_id = ? AND source_type IN ({placeholders}) "
                f"ORDER BY updated_at DESC, id DESC;"
            )
            params: List[Any] = [user_id] + list(source_types)
        else:
            sql = (
                "SELECT id, user_id, source_type, resume_id, original_filename, stored_filename, "
                "file_type, file_size_bytes, content_hash, doc_version, status, error_message, "
                "chunk_count, embedding_model, chunk_size_chars, chunk_overlap_chars, "
                "chroma_collection, created_at, updated_at, indexed_at "
                "FROM rag_documents WHERE user_id = ? ORDER BY updated_at DESC, id DESC;"
            )
            params = [user_id]
        (cur,) = execute_batch(conn, ((sql, params),), auto_close=True)
        return [dict(r) for r in cur.fetchall()]


def get_authorized_rag_chunks(
    *,
    user_id: int,
    document_ids: Optional[Sequence[int]] = None,
    source_types: Optional[Sequence[str]] = None,
    resume_id: Optional[int] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Fetch chunks strictly owned by user_id and filtered by authorized document constraints."""
    clauses = ["c.user_id = ?", "d.user_id = ?", "d.status = 'ready'"]
    params: List[Any] = [user_id, user_id]

    if document_ids is not None:
        clean_ids = [int(x) for x in document_ids]
        if not clean_ids:
            return []
        placeholders = ", ".join("?" for _ in clean_ids)
        clauses.append(f"d.id IN ({placeholders})")
        params.extend(clean_ids)

    if source_types:
        placeholders = ", ".join("?" for _ in source_types)
        clauses.append(f"d.source_type IN ({placeholders})")
        params.extend(list(source_types))

    if resume_id is not None:
        clauses.append("d.resume_id = ?")
        params.append(int(resume_id))

    where_sql = " AND ".join(clauses)
    sql = f"""
        SELECT
            c.id, c.document_id, c.user_id, c.chunk_uid, c.chunk_index,
            c.section_name, c.page_number, c.content, c.embedding_json,
            c.embedding_dim, c.doc_version, c.created_at,
            d.original_filename, d.file_type, d.source_type, d.resume_id,
            d.chroma_collection, d.embedding_model
        FROM rag_document_chunks c
        JOIN rag_documents d ON d.id = c.document_id AND d.user_id = c.user_id
        WHERE {where_sql}
        ORDER BY c.document_id ASC, c.chunk_index ASC;
    """
    with db_connection(db_path) as conn:
        (cur,) = execute_batch(conn, ((sql, params),), auto_close=True)
        rows = []
        for r in cur.fetchall():
            item = dict(r)
            raw_vec = item.pop("embedding_json", "[]")
            try:
                item["embedding"] = json.loads(raw_vec) if raw_vec else []
            except (TypeError, json.JSONDecodeError):
                item["embedding"] = []
            rows.append(item)
        return rows


def get_authorized_chunk_by_uid(
    user_id: int, doc_id: int, chunk_uid: str, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    sql = """
        SELECT
            c.id, c.document_id, c.user_id, c.chunk_uid, c.chunk_index,
            c.section_name, c.page_number, c.content, c.doc_version, c.created_at,
            d.original_filename, d.file_type, d.source_type, d.resume_id
        FROM rag_document_chunks c
        JOIN rag_documents d ON d.id = c.document_id AND d.user_id = c.user_id
        WHERE c.user_id = ? AND c.document_id = ? AND c.chunk_uid = ?;
    """
    with db_connection(db_path) as conn:
        (cur,) = execute_batch(conn, ((sql, (user_id, doc_id, chunk_uid)),), auto_close=True)
        row = cur.fetchone()
        return dict(row) if row else None


def delete_rag_document(
    doc_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Delete an owned rag_document (cascading chunks) and return metadata needed for vector/file cleanup."""
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM rag_documents WHERE id = ? AND user_id = ?;",
            (doc_id, user_id),
        ).fetchone()
        if row is None:
            return None
        meta = _row_to_rag_doc(row, include_text=False)
        conn.execute("DELETE FROM rag_documents WHERE id = ? AND user_id = ?;", (doc_id, user_id))
        return meta


def delete_rag_documents_by_resume(
    resume_id: int, user_id: int, db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    with db_transaction(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM rag_documents WHERE resume_id = ? AND user_id = ?;",
            (resume_id, user_id),
        ).fetchall()
        metas = [_row_to_rag_doc(r, include_text=False) for r in rows]
        if metas:
            conn.execute(
                "DELETE FROM rag_documents WHERE resume_id = ? AND user_id = ?;",
                (resume_id, user_id),
            )
        return metas


# --- Multi-Conversation Persistence ---


def create_assistant_conversation(
    *,
    user_id: int,
    title: str = "New Career Chat",
    mode: str = "general",
    selected_resume_id: Optional[int] = None,
    selected_document_ids: Optional[Sequence[int]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    now = utc_now_iso()
    clean_title = (title or "New Career Chat").strip()[:120] or "New Career Chat"
    clean_docs = [int(x) for x in (selected_document_ids or [])]
    docs_json = validate_json_text(clean_docs)
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO assistant_conversations (
                user_id, title, mode, selected_resume_id, selected_document_ids_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (user_id, clean_title, mode, selected_resume_id, docs_json, now, now),
        )
        conv_id = int(cursor.lastrowid)
        row = conn.execute(
            "SELECT * FROM assistant_conversations WHERE id = ? AND user_id = ?;",
            (conv_id, user_id),
        ).fetchone()
        return _row_to_conversation(row)


def list_assistant_conversations(
    user_id: int, db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        (cur,) = execute_batch(
            conn,
            (
                (
                    "SELECT * FROM assistant_conversations WHERE user_id = ? ORDER BY updated_at DESC, id DESC;",
                    (user_id,),
                ),
            ),
            auto_close=True,
        )
        return [_row_to_conversation(r) for r in cur.fetchall()]


def get_assistant_conversation(
    conv_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        (cur,) = execute_batch(
            conn,
            (
                (
                    "SELECT * FROM assistant_conversations WHERE id = ? AND user_id = ?;",
                    (conv_id, user_id),
                ),
            ),
            auto_close=True,
        )
        row = cur.fetchone()
        return _row_to_conversation(row) if row else None


def update_assistant_conversation(
    *,
    conv_id: int,
    user_id: int,
    title: Optional[str] = None,
    mode: Optional[str] = None,
    selected_resume_id: Optional[int] = None,
    update_resume_id: bool = False,
    selected_document_ids: Optional[Sequence[int]] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    now = utc_now_iso()
    sets = ["updated_at = ?"]
    params: List[Any] = [now]

    if title is not None:
        cleaned = title.strip()[:120]
        if cleaned:
            sets.append("title = ?")
            params.append(cleaned)
    if mode is not None:
        sets.append("mode = ?")
        params.append(mode)
    if update_resume_id:
        sets.append("selected_resume_id = ?")
        params.append(selected_resume_id)
    if selected_document_ids is not None:
        sets.append("selected_document_ids_json = ?")
        params.append(validate_json_text([int(x) for x in selected_document_ids]))

    params.extend([conv_id, user_id])
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            f"UPDATE assistant_conversations SET {', '.join(sets)} WHERE id = ? AND user_id = ?;",
            params,
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM assistant_conversations WHERE id = ? AND user_id = ?;",
            (conv_id, user_id),
        ).fetchone()
        return _row_to_conversation(row) if row else None


def delete_assistant_conversation(
    conv_id: int, user_id: int, db_path: Optional[str] = None
) -> bool:
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT id FROM assistant_conversations WHERE id = ? AND user_id = ?;",
            (conv_id, user_id),
        ).fetchone()
        if row is None:
            return False
        conn.execute(
            "DELETE FROM chat_history WHERE conversation_id = ? AND user_id = ?;",
            (conv_id, user_id),
        )
        conn.execute(
            "DELETE FROM assistant_conversations WHERE id = ? AND user_id = ?;",
            (conv_id, user_id),
        )
        return True
