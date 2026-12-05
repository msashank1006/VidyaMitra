import json
from typing import Any, Dict, List, Optional

from app.database.connection import db_connection, db_transaction
from app.database.repository import utc_now_iso, validate_json_text


def create_interview_with_questions(
    user_id: int,
    job_role: str,
    interview_type: str,
    difficulty: str,
    questions: List[str],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Create an interview session and its generated question rows atomically."""
    now = utc_now_iso()
    # Map behavioral/dsa to allowed DB CHECK ('technical','hr') while preserving prompt context
    db_type = "hr" if interview_type in ("hr", "behavioral") else "technical"
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO interview_sessions (
                user_id, job_role, interview_type, difficulty, status, created_at
            ) VALUES (?, ?, ?, ?, 'in_progress', ?);
            """,
            (user_id, job_role, db_type, difficulty, now),
        )
        session_id = int(cursor.lastrowid)
        for idx, q_text in enumerate(questions, start=1):
            conn.execute(
                """
                INSERT INTO interview_answers (
                    session_id, user_id, question_number, question_text,
                    user_answer, score, evaluation_json, model_used, created_at
                ) VALUES (?, ?, ?, ?, '', NULL, '{}', '', ?);
                """,
                (session_id, user_id, idx, q_text, now),
            )
    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def get_interview_question_row(
    session_id: int, question_number: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT a.*, s.job_role, s.interview_type, s.difficulty, s.status AS session_status
            FROM interview_answers a
            JOIN interview_sessions s ON s.id = a.session_id AND s.user_id = a.user_id
            WHERE a.session_id = ? AND a.question_number = ? AND a.user_id = ?;
            """,
            (session_id, question_number, user_id),
        ).fetchone()
        return dict(row) if row else None


def save_interview_answer_evaluation(
    session_id: int,
    question_number: int,
    user_id: int,
    user_answer: str,
    score: int,
    evaluation_payload: Dict[str, Any],
    model_used: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Atomically store answer evaluation and complete session if all questions answered."""
    eval_json = validate_json_text(evaluation_payload)
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE interview_answers
            SET user_answer = ?, score = ?, evaluation_json = ?, model_used = ?
            WHERE session_id = ? AND question_number = ? AND user_id = ? AND user_answer = '';
            """,
            (user_answer, score, eval_json, model_used, session_id, question_number, user_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("This question has already been answered.")

        unanswered = conn.execute(
            "SELECT COUNT(*) FROM interview_answers WHERE session_id = ? AND user_id = ? AND user_answer = '';",
            (session_id, user_id),
        ).fetchone()[0]

        if int(unanswered) == 0:
            avg_row = conn.execute(
                "SELECT AVG(score) FROM interview_answers WHERE session_id = ? AND user_id = ? AND score IS NOT NULL;",
                (session_id, user_id),
            ).fetchone()
            overall = int(round(float(avg_row[0]))) if avg_row and avg_row[0] is not None else 0
            conn.execute(
                """
                UPDATE interview_sessions
                SET status = 'completed', overall_score = ?, completed_at = ?
                WHERE id = ? AND user_id = ?;
                """,
                (overall, now, session_id, user_id),
            )

    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def get_interview_session_detail(
    session_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        sess = conn.execute(
            "SELECT * FROM interview_sessions WHERE id = ? AND user_id = ?;",
            (session_id, user_id),
        ).fetchone()
        if sess is None:
            return None
        q_rows = conn.execute(
            "SELECT * FROM interview_answers WHERE session_id = ? AND user_id = ? ORDER BY question_number ASC;",
            (session_id, user_id),
        ).fetchall()
        questions = []
        for q in q_rows:
            ev = json.loads(q["evaluation_json"]) if q["evaluation_json"] else {}
            questions.append(
                {
                    "id": q["id"],
                    "question_number": q["question_number"],
                    "question_text": q["question_text"],
                    "user_answer": q["user_answer"],
                    "score": q["score"],
                    "evaluation": ev if ev and "score" in ev else None,
                    "created_at": q["created_at"],
                }
            )
        data = dict(sess)
        data["questions"] = questions
        return data


def list_interview_sessions_for_user(user_id: int, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id FROM interview_sessions WHERE user_id = ? ORDER BY id DESC;",
            (user_id,),
        ).fetchall()
        return [get_interview_session_detail(int(r["id"]), user_id, db_path=db_path) for r in rows]
