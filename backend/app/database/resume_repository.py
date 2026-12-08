from typing import Any, Dict, List, Optional

from app.database.connection import db_connection, db_transaction, execute_batch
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
        (cursor,) = execute_batch(
            conn,
            (
                (
                    """
                    SELECT id, original_filename, file_type, file_size_bytes,
                           length(extracted_text) AS text_length, is_active, uploaded_at
                    FROM resumes
                    WHERE user_id = ?
                    ORDER BY id DESC;
                    """,
                    (user_id,),
                ),
            ),
            auto_close=True,
        )
        return [dict(r) for r in cursor.fetchall()]


def get_resume_detail_for_user(
    resume_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Fetch a resume including extracted text only if owned by user_id."""
    with db_connection(db_path) as conn:
        (cursor,) = execute_batch(
            conn,
            (
                (
                    """
                    SELECT id, original_filename, stored_filename, file_type,
                           file_size_bytes, extracted_text, is_active, uploaded_at
                    FROM resumes
                    WHERE id = ? AND user_id = ?;
                    """,
                    (resume_id, user_id),
                ),
            ),
            auto_close=True,
        )
        row = cursor.fetchone()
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


def save_resume_analysis_record(
    resume_id: int,
    user_id: int,
    target_role: str,
    overall_score: int,
    report_payload: Dict[str, Any],
    model_used: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate JSON and persist a resume evaluation report in resume_analyses."""
    import json
    from app.database.repository import validate_json_text

    report_json = validate_json_text(report_payload)
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO resume_analyses (
                resume_id, user_id, target_role, overall_score,
                report_json, model_used, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (resume_id, user_id, target_role, overall_score, report_json, model_used, now),
        )
        analysis_id = int(cursor.lastrowid)
        row = conn.execute(
            """
            SELECT a.id, a.resume_id, r.original_filename, a.target_role,
                   a.overall_score, a.report_json, a.model_used, a.created_at
            FROM resume_analyses a
            JOIN resumes r ON r.id = a.resume_id
            WHERE a.id = ? AND a.user_id = ?;
            """,
            (analysis_id, user_id),
        ).fetchone()
        data = dict(row)
        data["report"] = json.loads(data.pop("report_json"))
        return data


def get_latest_analysis_for_resume(
    resume_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Fetch the latest saved resume analysis owned by user_id."""
    import json

    with db_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT a.id, a.resume_id, r.original_filename, a.target_role,
                   a.overall_score, a.report_json, a.model_used, a.created_at
            FROM resume_analyses a
            JOIN resumes r ON r.id = a.resume_id
            WHERE a.resume_id = ? AND a.user_id = ?
            ORDER BY a.id DESC LIMIT 1;
            """,
            (resume_id, user_id),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["report"] = json.loads(data.pop("report_json"))
        return data


def list_analyses_for_user(user_id: int, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """List all saved resume evaluations for user_id (newest first)."""
    import json

    with db_connection(db_path) as conn:
        (cursor,) = execute_batch(
            conn,
            (
                (
                    """
                    SELECT a.id, a.resume_id, r.original_filename, a.target_role,
                           a.overall_score, a.report_json, a.model_used, a.created_at
                    FROM resume_analyses a
                    JOIN resumes r ON r.id = a.resume_id
                    WHERE a.user_id = ?
                    ORDER BY a.id DESC;
                    """,
                    (user_id,),
                ),
            ),
            auto_close=True,
        )
        results = []
        for r in cursor.fetchall():
            item = dict(r)
            item["report"] = json.loads(item.pop("report_json"))
            results.append(item)
        return results
