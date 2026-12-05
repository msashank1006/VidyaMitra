from typing import Any, Dict, List, Optional

from app.database.connection import db_connection, db_transaction
from app.database.repository import utc_now_iso


def save_resume_record(
    user_id: int,
    original_filename: str,
    stored_filename: str,
    file_type: str,
    file_size_bytes: int,
    extracted_text: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Insert an uploaded resume record owned by user_id."""
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO resumes (
                user_id, original_filename, stored_filename, file_type,
                file_size_bytes, extracted_text, is_active, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?);
            """,
            (
                user_id,
                original_filename,
                stored_filename,
                file_type,
                file_size_bytes,
                extracted_text,
                now,
            ),
        )
        resume_id = int(cursor.lastrowid)
        row = conn.execute(
            """
            SELECT id, original_filename, file_type, file_size_bytes,
                   extracted_text, is_active, uploaded_at
            FROM resumes WHERE id = ? AND user_id = ?;
            """,
            (resume_id, user_id),
        ).fetchone()
        return dict(row)


def list_resumes_for_user(user_id: int, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """List resumes owned by user_id (newest first)."""
    with db_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, original_filename, file_type, file_size_bytes,
                   length(extracted_text) AS text_length, is_active, uploaded_at
            FROM resumes
            WHERE user_id = ?
            ORDER BY id DESC;
            """,
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_resume_detail_for_user(
    resume_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Fetch a resume including extracted text only if owned by user_id."""
    with db_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, original_filename, stored_filename, file_type,
                   file_size_bytes, extracted_text, is_active, uploaded_at
            FROM resumes
            WHERE id = ? AND user_id = ?;
            """,
            (resume_id, user_id),
        ).fetchone()
        return dict(row) if row else None


def delete_resume_record(
    resume_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[str]:
    """Delete a resume owned by user_id and return stored_filename for disk cleanup."""
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT stored_filename FROM resumes WHERE id = ? AND user_id = ?;",
            (resume_id, user_id),
        ).fetchone()
        if row is None:
            return None
        stored = row["stored_filename"]
        conn.execute(
            "DELETE FROM resumes WHERE id = ? AND user_id = ?;",
            (resume_id, user_id),
        )
        return stored
