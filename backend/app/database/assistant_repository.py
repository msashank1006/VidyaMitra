import json
from typing import Any, Dict, List, Optional

from app.database.connection import db_connection, db_transaction, execute_batch
from app.database.repository import utc_now_iso, validate_json_text


def _format_chat_row(row: Any) -> Dict[str, Any]:
    item = dict(row)
    item["citations"] = json.loads(item.pop("citations_json") or "[]")
    raw_meta = item.pop("retrieval_meta_json", "{}") or "{}"
    try:
        parsed_meta = json.loads(raw_meta)
        item["retrieval_details"] = parsed_meta if isinstance(parsed_meta, dict) and parsed_meta else None
    except (TypeError, json.JSONDecodeError):
        item["retrieval_details"] = None
    item.setdefault("conversation_id", None)
    item.setdefault("mode", "general")
    return item


def save_chat_turn(
    user_id: int,
    role: str,
    message: str,
    citations: Optional[List[Dict[str, Any]]] = None,
    model_used: str = "",
    conversation_id: Optional[int] = None,
    mode: str = "general",
    retrieval_details: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist a chat message, verified citations, and retrieval metadata in chat_history."""
    now = utc_now_iso()
    citations_json = validate_json_text(citations or [])
    retrieval_meta_json = validate_json_text(retrieval_details or {})
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO chat_history (
                user_id, role, message, citations_json, model_used, created_at,
                conversation_id, mode, retrieval_meta_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                user_id,
                role,
                message,
                citations_json,
                model_used,
                now,
                conversation_id,
                mode,
                retrieval_meta_json,
            ),
        )
        msg_id = int(cursor.lastrowid)
        if conversation_id is not None:
            conn.execute(
                "UPDATE assistant_conversations SET updated_at = ? WHERE id = ? AND user_id = ?;",
                (now, conversation_id, user_id),
            )
        row = conn.execute(
            "SELECT * FROM chat_history WHERE id = ? AND user_id = ?;",
            (msg_id, user_id),
        ).fetchone()
        return _format_chat_row(row)


def get_chat_history_for_user(
    user_id: int,
    limit: int = 50,
    conversation_id: Optional[int] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return ordered chat history for user_id (optionally scoped to conversation_id)."""
    with db_connection(db_path) as conn:
        if conversation_id is not None:
            sql = """
                SELECT * FROM (
                    SELECT * FROM chat_history
                    WHERE user_id = ? AND conversation_id = ?
                    ORDER BY id DESC LIMIT ?
                ) sub ORDER BY id ASC;
            """
            params = (user_id, conversation_id, limit)
        else:
            sql = """
                SELECT * FROM (
                    SELECT * FROM chat_history
                    WHERE user_id = ?
                    ORDER BY id DESC LIMIT ?
                ) sub ORDER BY id ASC;
            """
            params = (user_id, limit)
        (cursor,) = execute_batch(conn, ((sql, params),), auto_close=True)
        return [_format_chat_row(r) for r in cursor.fetchall()]


def clear_chat_history_for_user(
    user_id: int,
    conversation_id: Optional[int] = None,
    db_path: Optional[str] = None,
) -> int:
    """Delete chat messages owned by user_id (optionally scoped to one conversation)."""
    with db_transaction(db_path) as conn:
        if conversation_id is not None:
            cursor = conn.execute(
                "DELETE FROM chat_history WHERE user_id = ? AND conversation_id = ?;",
                (user_id, conversation_id),
            )
        else:
            cursor = conn.execute("DELETE FROM chat_history WHERE user_id = ?;", (user_id,))
        return int(cursor.rowcount)
