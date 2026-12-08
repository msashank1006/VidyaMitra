from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional

from app.database.connection import db_connection, db_transaction, execute_batch, is_using_turso
from app.database.exceptions import InvalidJSONDataError
from app.database.schema import REQUIRED_TABLES


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def normalize_email(email: str) -> str:
    """Normalize an email address for consistent uniqueness checks."""
    return email.strip().lower()


def validate_json_text(payload: Any) -> str:
    """Validate and serialize structured AI/application payloads to JSON text."""
    if payload is None:
        raise InvalidJSONDataError("JSON payload cannot be null.")
    if isinstance(payload, str):
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise InvalidJSONDataError("Invalid JSON string payload.") from exc
        if not isinstance(parsed, (dict, list)):
            raise InvalidJSONDataError("JSON payload must be a JSON object or array.")
        return json.dumps(parsed)
    if not isinstance(payload, (dict, list)):
        raise InvalidJSONDataError("JSON payload must be a dictionary or list.")
    try:
        return json.dumps(payload)
    except (TypeError, ValueError) as exc:
        raise InvalidJSONDataError("Payload cannot be serialized to JSON.") from exc


def check_database_health(db_path: Optional[str] = None) -> Dict[str, Any]:
    """Verify database connectivity via SELECT 1 and confirm required schema tables exist."""
    with db_connection(db_path) as conn:
        ver_row = None
        try:
            c_ping, c_tables, c_ver = execute_batch(
                conn,
                (
                    ("SELECT 1 AS ok;", ()),
                    ("SELECT name FROM sqlite_master WHERE type = 'table';", ()),
                    ("SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations;", ()),
                ),
                auto_close=True,
            )
            ping = c_ping.fetchone()
            rows = c_tables.fetchall()
            ver_row = c_ver.fetchone()
        except sqlite3.Error as exc:
            if "no such table" not in str(exc).lower():
                raise
            c_ping, c_tables = execute_batch(
                conn,
                (
                    ("SELECT 1 AS ok;", ()),
                    ("SELECT name FROM sqlite_master WHERE type = 'table';", ()),
                ),
                auto_close=True,
            )
            ping = c_ping.fetchone()
            rows = c_tables.fetchall()

        if not ping or ping["ok"] != 1:
            return {"ready": False, "schema_version": 0, "missing_tables": list(REQUIRED_TABLES)}

        existing_tables = {row["name"] for row in rows}
        missing = [table for table in REQUIRED_TABLES if table not in existing_tables]

        schema_version = 0
        if "schema_migrations" in existing_tables and ver_row is not None:
            schema_version = int(ver_row["version"])

        return {
            "ready": len(missing) == 0 and schema_version >= 1,
            "database": "turso_libsql" if is_using_turso(db_path) else "sqlite",
            "schema_version": schema_version,
            "missing_tables": missing,
        }


def create_user(
    full_name: str,
    email: str,
    mobile_number: str,
    password_hash: str,
    account_status: str = "pending",
    is_mobile_verified: int = 0,
    db_path: Optional[str] = None,
) -> int:
    """Insert a new user record using parameterized SQL and return its ID."""
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO users (
                full_name, email, mobile_number, password_hash,
                is_mobile_verified, account_status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                full_name.strip(),
                normalize_email(email),
                mobile_number.strip(),
                password_hash,
                is_mobile_verified,
                account_status,
                now,
                now,
            ),
        )
        return int(cursor.lastrowid)


def get_user_by_id(user_id: int, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Fetch a user by primary key."""
    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE id = ?;",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def get_user_by_email(email: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Fetch a user by normalized email address."""
    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ?;",
            (normalize_email(email),),
        ).fetchone()
        return dict(row) if row else None


def update_user_account_status(
    user_id: int,
    account_status: str,
    is_mobile_verified: Optional[int] = None,
    db_path: Optional[str] = None,
) -> bool:
    """Update a user's account status and optional verification flag."""
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        if is_mobile_verified is None:
            cursor = conn.execute(
                "UPDATE users SET account_status = ?, updated_at = ? WHERE id = ?;",
                (account_status, now, user_id),
            )
        else:
            cursor = conn.execute(
                """
                UPDATE users
                SET account_status = ?, is_mobile_verified = ?, updated_at = ?
                WHERE id = ?;
                """,
                (account_status, is_mobile_verified, now, user_id),
            )
        return cursor.rowcount > 0


def delete_user(user_id: int, db_path: Optional[str] = None) -> bool:
    """Delete a user (cascading to user-owned child records)."""
    with db_transaction(db_path) as conn:
        cursor = conn.execute("DELETE FROM users WHERE id = ?;", (user_id,))
        return cursor.rowcount > 0


def upsert_student_profile(
    user_id: int,
    education: str = "",
    target_role: str = "",
    career_interests: str = "",
    available_hours_per_week: int = 0,
    bio: str = "",
    db_path: Optional[str] = None,
) -> int:
    """Create or update the student profile owned by user_id."""
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO student_profiles (
                user_id, education, target_role, career_interests,
                available_hours_per_week, bio, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                education = excluded.education,
                target_role = excluded.target_role,
                career_interests = excluded.career_interests,
                available_hours_per_week = excluded.available_hours_per_week,
                bio = excluded.bio,
                updated_at = excluded.updated_at;
            """,
            (
                user_id,
                education,
                target_role,
                career_interests,
                available_hours_per_week,
                bio,
                now,
                now,
            ),
        )
        row = conn.execute(
            "SELECT id FROM student_profiles WHERE user_id = ?;",
            (user_id,),
        ).fetchone()
        return int(row["id"])


def get_student_profile(user_id: int, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Fetch the student profile owned by user_id."""
    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM student_profiles WHERE user_id = ?;",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def create_otp_verification(
    mobile_number: str,
    purpose: str,
    otp_hash: str,
    expires_at: str,
    user_id: Optional[int] = None,
    max_attempts: int = 5,
    db_path: Optional[str] = None,
) -> int:
    """Store a protected OTP digest (never plaintext OTP)."""
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO otp_verifications (
                user_id, mobile_number, purpose, otp_hash, expires_at,
                attempt_count, max_attempts, resend_count, last_sent_at,
                is_consumed, created_at
            ) VALUES (?, ?, ?, ?, ?, 0, ?, 0, ?, 0, ?);
            """,
            (user_id, mobile_number.strip(), purpose, otp_hash, expires_at, max_attempts, now, now),
        )
        return int(cursor.lastrowid)


def create_resume(
    user_id: int,
    original_filename: str,
    stored_filename: str,
    file_type: str,
    file_size_bytes: int,
    extracted_text: str = "",
    db_path: Optional[str] = None,
) -> int:
    """Create a resume record owned by user_id."""
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO resumes (
                user_id, original_filename, stored_filename, file_type,
                file_size_bytes, extracted_text, is_active, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?);
            """,
            (user_id, original_filename, stored_filename, file_type, file_size_bytes, extracted_text, now),
        )
        return int(cursor.lastrowid)


def get_resume_for_user(
    resume_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Fetch a resume only if owned by user_id (prevents cross-user access)."""
    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM resumes WHERE id = ? AND user_id = ?;",
            (resume_id, user_id),
        ).fetchone()
        return dict(row) if row else None


def create_resume_analysis(
    resume_id: int,
    user_id: int,
    target_role: str,
    overall_score: int,
    report_payload: Any,
    model_used: str = "",
    db_path: Optional[str] = None,
) -> int:
    """Validate JSON report payload and store resume analysis."""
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
        return int(cursor.lastrowid)


def create_skill(
    user_id: int,
    skill_name: str,
    category: str = "technical",
    source: str = "resume",
    resume_id: Optional[int] = None,
    db_path: Optional[str] = None,
) -> int:
    """Insert a normalized skill record for a user."""
    now = utc_now_iso()
    normalized = skill_name.strip().lower()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO skills (
                user_id, resume_id, skill_name, normalized_name,
                category, source, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (user_id, resume_id, skill_name.strip(), normalized, category, source, now),
        )
        return int(cursor.lastrowid)


def create_skill_gap(
    user_id: int,
    target_role: str,
    matched_skills: Any,
    missing_skills: Any,
    uncertain_skills: Any,
    recommendations: Any,
    model_used: str = "",
    db_path: Optional[str] = None,
) -> int:
    """Validate JSON fields and store a skill gap analysis record."""
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO skill_gaps (
                user_id, target_role, matched_skills_json, missing_skills_json,
                uncertain_skills_json, recommendations_json, model_used, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                user_id,
                target_role,
                validate_json_text(matched_skills),
                validate_json_text(missing_skills),
                validate_json_text(uncertain_skills),
                validate_json_text(recommendations),
                model_used,
                now,
            ),
        )
        return int(cursor.lastrowid)


def create_interview_session(
    user_id: int,
    job_role: str,
    interview_type: str,
    difficulty: str,
    db_path: Optional[str] = None,
) -> int:
    """Create a mock interview session for user_id."""
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO interview_sessions (
                user_id, job_role, interview_type, difficulty, status, created_at
            ) VALUES (?, ?, ?, ?, 'in_progress', ?);
            """,
            (user_id, job_role, interview_type, difficulty, now),
        )
        return int(cursor.lastrowid)


def create_interview_answer(
    session_id: int,
    user_id: int,
    question_number: int,
    question_text: str,
    user_answer: str = "",
    score: Optional[int] = None,
    evaluation_payload: Any = None,
    model_used: str = "",
    db_path: Optional[str] = None,
) -> int:
    """Store an interview question/answer evaluation for a session."""
    eval_json = validate_json_text(evaluation_payload if evaluation_payload is not None else {})
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO interview_answers (
                session_id, user_id, question_number, question_text,
                user_answer, score, evaluation_json, model_used, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                session_id,
                user_id,
                question_number,
                question_text,
                user_answer,
                score,
                eval_json,
                model_used,
                now,
            ),
        )
        return int(cursor.lastrowid)


def create_career_plan(
    user_id: int,
    recommended_role: str,
    roadmap_payload: Any,
    timeframe: str = "",
    reason: str = "",
    model_used: str = "",
    db_path: Optional[str] = None,
) -> int:
    """Store a structured career plan for user_id."""
    roadmap_json = validate_json_text(roadmap_payload)
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO career_plans (
                user_id, recommended_role, timeframe, reason,
                roadmap_json, model_used, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (user_id, recommended_role, timeframe, reason, roadmap_json, model_used, now, now),
        )
        return int(cursor.lastrowid)


def create_learning_task(
    plan_id: int,
    user_id: int,
    title: str,
    description: str = "",
    milestone_type: str = "weekly",
    milestone_order: int = 1,
    db_path: Optional[str] = None,
) -> int:
    """Create a learning task under a career plan."""
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO learning_tasks (
                plan_id, user_id, title, description,
                milestone_type, milestone_order, is_completed, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?);
            """,
            (plan_id, user_id, title, description, milestone_type, milestone_order, now),
        )
        return int(cursor.lastrowid)


def create_chat_message(
    user_id: int,
    role: str,
    message: str,
    citations: Any = None,
    model_used: str = "",
    db_path: Optional[str] = None,
) -> int:
    """Store a chat message in chat_history."""
    citations_json = validate_json_text(citations if citations is not None else [])
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO chat_history (
                user_id, role, message, citations_json, model_used, created_at
            ) VALUES (?, ?, ?, ?, ?, ?);
            """,
            (user_id, role, message, citations_json, model_used, now),
        )
        return int(cursor.lastrowid)


def get_user_chat_history(user_id: int, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retrieve ordered chat messages owned by user_id."""
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM chat_history WHERE user_id = ? ORDER BY id ASC;",
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]
