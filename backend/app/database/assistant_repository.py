import json
from typing import Any, Dict, List, Optional

from app.database.connection import db_connection, db_transaction, execute_batch
from app.database.repository import utc_now_iso, validate_json_text


def save_chat_turn(
    user_id: int,
    role: str,
    message: str,
    citations: Optional[List[Dict[str, Any]]] = None,
    model_used: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist a chat message and verified citations in chat_history."""
    now = utc_now_iso()
    citations_json = validate_json_text(citations or [])
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO chat_history (
                user_id, role, message, citations_json, model_used, created_at
            ) VALUES (?, ?, ?, ?, ?, ?);
            """,
            (user_id, role, message, citations_json, model_used, now),
        )
        msg_id = int(cursor.lastrowid)
        row = conn.execute(
            "SELECT * FROM chat_history WHERE id = ? AND user_id = ?;",
            (msg_id, user_id),
        ).fetchone()
        item = dict(row)
        item["citations"] = json.loads(item.pop("citations_json"))
        return item


def get_chat_history_for_user(
    user_id: int, limit: int = 50, db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Return ordered chat history for user_id."""
    with db_connection(db_path) as conn:
        (cursor,) = execute_batch(
            conn,
            (
                (
                    """
                    SELECT * FROM (
                        SELECT * FROM chat_history WHERE user_id = ? ORDER BY id DESC LIMIT ?
                    ) sub ORDER BY id ASC;
                    """,
                    (user_id, limit),
                ),
            ),
            auto_close=True,
        )
        results = []
        for r in cursor.fetchall():
            item = dict(r)
            item["citations"] = json.loads(item.pop("citations_json"))
            results.append(item)
        return results


def clear_chat_history_for_user(user_id: int, db_path: Optional[str] = None) -> int:
    """Delete all chat messages owned by user_id."""
    with db_transaction(db_path) as conn:
        cursor = conn.execute("DELETE FROM chat_history WHERE user_id = ?;", (user_id,))
        return int(cursor.rowcount)
