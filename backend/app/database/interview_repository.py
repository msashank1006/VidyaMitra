import json
from typing import Any, Dict, List, Optional, Sequence

from app.database.connection import db_connection, db_transaction, execute_batch
from app.database.repository import utc_now_iso, validate_json_text

ALLOWED_LIFECYCLE_TRANSITIONS = {
    "created": {"pre_check", "ready", "in_progress", "cancelled", "failed"},
    "pre_check": {"pre_check", "ready", "in_progress", "cancelled", "failed"},
    "ready": {"in_progress", "cancelled", "failed"},
    "in_progress": {"in_progress", "processing", "completed", "interrupted", "cancelled", "failed"},
    "processing": {"completed", "interrupted", "failed"},
    "interrupted": {"in_progress", "processing", "completed", "cancelled", "failed"},
    "completed": {"completed"},
    "cancelled": {"cancelled"},
    "failed": {"failed", "pre_check", "ready"},
}


def _safe_json_loads(raw: Optional[str], fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return fallback


def create_interview_with_questions(
    user_id: int,
    job_role: str,
    interview_type: str,
    difficulty: str,
    questions: List[Any],
    interview_mode: str = "text",
    duration_minutes: int = 15,
    language: str = "en",
    use_resume: bool = False,
    job_description: str = "",
    config_payload: Optional[Dict[str, Any]] = None,
    rubric_version: str = "v3-semantic-hybrid",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Create an interview session and its generated question rows atomically."""
    now = utc_now_iso()
    db_type = "hr" if interview_type in ("hr", "behavioral") else "technical"
    initial_lifecycle = "in_progress" if interview_mode == "text" else "created"
    started_at = now if interview_mode == "text" else None
    config_json = validate_json_text(config_payload or {})
    default_format = "typed_explanation" if interview_mode == "text" else "voice_explanation"

    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO interview_sessions (
                user_id, job_role, interview_type, category_label, difficulty,
                status, lifecycle_status, interview_mode, duration_minutes,
                language, use_resume, job_description, config_json,
                started_at, rubric_version, created_at
            ) VALUES (?, ?, ?, ?, ?, 'in_progress', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                user_id,
                job_role,
                db_type,
                interview_type,
                difficulty,
                initial_lifecycle,
                interview_mode,
                int(duration_minutes),
                language,
                1 if use_resume else 0,
                job_description,
                config_json,
                started_at,
                rubric_version,
                now,
            ),
        )
        session_id = int(cursor.lastrowid)
        for idx, item in enumerate(questions, start=1):
            if isinstance(item, dict):
                q_text = str(item.get("question_text") or "").strip()
                a_fmt = str(item.get("answer_format") or default_format).strip()
                p_lang = str(item.get("programming_language") or "").strip()
            else:
                q_text = str(item).strip()
                a_fmt = default_format
                p_lang = ""
            conn.execute(
                """
                INSERT INTO interview_answers (
                    session_id, user_id, question_number, question_text,
                    answer_format, programming_language, scoring_rubric_version,
                    user_answer, score, evaluation_json, model_used, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, '', NULL, '{}', '', ?);
                """,
                (session_id, user_id, idx, q_text, a_fmt, p_lang, rubric_version, now),
            )
    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def get_interview_question_row(
    session_id: int, question_number: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT a.*, s.job_role, s.interview_type, s.category_label, s.difficulty,
                   s.status AS session_status, s.lifecycle_status, s.interview_mode,
                   s.config_json, s.use_resume, s.job_description
            FROM interview_answers a
            JOIN interview_sessions s ON s.id = a.session_id AND s.user_id = a.user_id
            WHERE a.session_id = ? AND a.question_number = ? AND a.user_id = ?;
            """,
            (session_id, question_number, user_id),
        ).fetchone()
        return dict(row) if row else None


def save_interview_consent(
    session_id: int,
    user_id: int,
    consent_payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    consent_json = validate_json_text(consent_payload)
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT lifecycle_status FROM interview_sessions WHERE id = ? AND user_id = ?;",
            (session_id, user_id),
        ).fetchone()
        if row is None:
            return None
        current = row["lifecycle_status"]
        if current not in ("created", "pre_check", "ready"):
            raise ValueError(f"Cannot update consent when session is in '{current}' state.")
        next_status = "pre_check" if current == "created" else current
        conn.execute(
            """
            UPDATE interview_sessions
            SET consent_json = ?, consent_accepted_at = ?, lifecycle_status = ?
            WHERE id = ? AND user_id = ?;
            """,
            (consent_json, now, next_status, session_id, user_id),
        )
    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def save_system_check_result(
    session_id: int,
    user_id: int,
    checks_payload: Dict[str, Any],
    room_check_status: str,
    mandatory_passed: bool,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    checks_json = validate_json_text(checks_payload)
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT lifecycle_status FROM interview_sessions WHERE id = ? AND user_id = ?;",
            (session_id, user_id),
        ).fetchone()
        if row is None:
            return None
        current = row["lifecycle_status"]
        if current not in ("created", "pre_check", "ready", "failed"):
            raise ValueError(f"Cannot save system checks in '{current}' state.")
        next_status = "ready" if mandatory_passed else "pre_check"
        conn.execute(
            """
            UPDATE interview_sessions
            SET system_check_json = ?, room_check_status = ?, lifecycle_status = ?
            WHERE id = ? AND user_id = ?;
            """,
            (checks_json, room_check_status, next_status, session_id, user_id),
        )
    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def begin_interview_session(
    session_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT lifecycle_status, interview_mode, consent_accepted_at FROM interview_sessions WHERE id = ? AND user_id = ?;",
            (session_id, user_id),
        ).fetchone()
        if row is None:
            return None
        current = row["lifecycle_status"]
        if current == "in_progress":
            return get_interview_session_detail(session_id, user_id, db_path=db_path)
        if row["interview_mode"] != "text" and not row["consent_accepted_at"]:
            raise ValueError("Explicit interview consent is required before starting.")
        if current not in ("ready", "pre_check", "created", "interrupted"):
            raise ValueError(f"Cannot begin interview from '{current}' state.")
        conn.execute(
            """
            UPDATE interview_sessions
            SET lifecycle_status = 'in_progress',
                started_at = COALESCE(started_at, ?)
            WHERE id = ? AND user_id = ?;
            """,
            (now, session_id, user_id),
        )
    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def save_interview_answer_evaluation(
    session_id: int,
    question_number: int,
    user_id: int,
    user_answer: str,
    score: int,
    evaluation_payload: Dict[str, Any],
    model_used: str,
    transcript_text: str = "",
    original_transcript: str = "",
    answer_format: Optional[str] = None,
    typed_answer: str = "",
    submitted_code: str = "",
    programming_language: str = "",
    code_evaluation_payload: Optional[Dict[str, Any]] = None,
    transcription_quality_flags: Optional[Dict[str, Any]] = None,
    scoring_rubric_version: str = "v3-semantic-hybrid",
    audio_metadata: Optional[Dict[str, Any]] = None,
    speech_metrics: Optional[Dict[str, Any]] = None,
    auto_complete_session: bool = True,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Atomically store answer evaluation and optionally complete session if all questions answered."""
    eval_json = validate_json_text(evaluation_payload)
    tech_json = validate_json_text(evaluation_payload)
    code_eval_json = validate_json_text(code_evaluation_payload or evaluation_payload.get("code_evaluation") or {})
    flags_json = validate_json_text(transcription_quality_flags or {})
    audio_json = validate_json_text(audio_metadata or {})
    speech_json = validate_json_text(speech_metrics or {})
    now = utc_now_iso()
    effective_transcript = transcript_text if transcript_text != "" else (original_transcript or user_answer)
    preserved_original = original_transcript if original_transcript != "" else effective_transcript
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE interview_answers
            SET user_answer = ?,
                transcript_text = ?,
                original_transcript = CASE
                    WHEN COALESCE(original_transcript, '') = '' THEN ?
                    ELSE original_transcript
                END,
                answer_format = COALESCE(?, answer_format),
                typed_answer = ?,
                submitted_code = ?,
                programming_language = CASE
                    WHEN ? != '' THEN ?
                    ELSE programming_language
                END,
                technical_evaluation_json = ?,
                code_evaluation_json = ?,
                transcription_quality_flags_json = ?,
                scoring_rubric_version = ?,
                audio_metadata_json = ?,
                speech_metrics_json = ?,
                score = ?,
                evaluation_json = ?,
                model_used = ?,
                is_skipped = 0,
                answered_at = ?
            WHERE session_id = ? AND question_number = ? AND user_id = ?
              AND user_answer = '' AND is_skipped = 0;
            """,
            (
                user_answer,
                effective_transcript,
                preserved_original,
                answer_format,
                typed_answer,
                submitted_code,
                programming_language,
                programming_language,
                tech_json,
                code_eval_json,
                flags_json,
                scoring_rubric_version,
                audio_json,
                speech_json,
                score,
                eval_json,
                model_used,
                now,
                session_id,
                question_number,
                user_id,
            ),
        )
        if cursor.rowcount != 1:
            raise ValueError("This question has already been answered or skipped.")

        if auto_complete_session:
            unanswered = conn.execute(
                """
                SELECT COUNT(*) FROM interview_answers
                WHERE session_id = ? AND user_id = ? AND user_answer = '' AND is_skipped = 0;
                """,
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
                    SET status = 'completed',
                        lifecycle_status = 'completed',
                        evaluation_status = 'completed',
                        overall_score = ?,
                        completed_at = ?,
                        ended_at = COALESCE(ended_at, ?)
                    WHERE id = ? AND user_id = ?;
                    """,
                    (overall, now, now, session_id, user_id),
                )

    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def mark_question_skipped(
    session_id: int,
    question_number: int,
    user_id: int,
    reason: str = "skipped_by_candidate",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    now = utc_now_iso()
    meta_json = validate_json_text({"skip_reason": reason})
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE interview_answers
            SET is_skipped = 1,
                audio_metadata_json = ?,
                answered_at = ?
            WHERE session_id = ? AND question_number = ? AND user_id = ?
              AND user_answer = '' AND is_skipped = 0;
            """,
            (meta_json, now, session_id, question_number, user_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("Question cannot be skipped after it is already answered or skipped.")
    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def append_followup_question(
    session_id: int,
    user_id: int,
    question_text: str,
    answer_format: str = "voice_explanation",
    db_path: Optional[str] = None,
) -> Optional[int]:
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT COALESCE(MAX(question_number), 0) AS max_num FROM interview_answers WHERE session_id = ? AND user_id = ?;",
            (session_id, user_id),
        ).fetchone()
        next_num = int(row["max_num"]) + 1 if row else 1
        conn.execute(
            """
            INSERT INTO interview_answers (
                session_id, user_id, question_number, question_text, answer_format,
                user_answer, score, evaluation_json, model_used, created_at
            ) VALUES (?, ?, ?, ?, ?, '', NULL, '{}', '', ?);
            """,
            (session_id, user_id, next_num, question_text, answer_format, now),
        )
        return next_num


def record_monitoring_events_batch(
    session_id: int,
    user_id: int,
    events: List[Dict[str, Any]],
    db_path: Optional[str] = None,
) -> int:
    """Insert monitoring events idempotently using event_uid to debounce duplicates."""
    now = utc_now_iso()
    inserted = 0
    with db_transaction(db_path) as conn:
        sess = conn.execute(
            "SELECT 1 FROM interview_sessions WHERE id = ? AND user_id = ?;",
            (session_id, user_id),
        ).fetchone()
        if sess is None:
            raise ValueError("Interview session not found.")

        for evt in events:
            meta_json = validate_json_text(evt.get("metadata") or {})
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO interview_monitoring_events (
                    event_uid, session_id, user_id, event_type, severity,
                    question_number, duration_ms, metadata_json, occurred_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    evt["event_uid"],
                    session_id,
                    user_id,
                    evt["event_type"],
                    evt.get("severity", "info"),
                    evt.get("question_number"),
                    evt.get("duration_ms"),
                    meta_json,
                    evt["occurred_at"],
                    now,
                ),
            )
            if cursor.rowcount == 1:
                inserted += 1
    return inserted


def list_monitoring_events(
    session_id: int, user_id: int, db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT event_uid, event_type, severity, question_number, duration_ms, metadata_json, occurred_at
            FROM interview_monitoring_events
            WHERE session_id = ? AND user_id = ?
            ORDER BY occurred_at ASC, id ASC;
            """,
            (session_id, user_id),
        ).fetchall()
        return [
            {
                "event_uid": r["event_uid"],
                "event_type": r["event_type"],
                "severity": r["severity"],
                "question_number": r["question_number"],
                "duration_ms": r["duration_ms"],
                "metadata": _safe_json_loads(r["metadata_json"], {}),
                "occurred_at": r["occurred_at"],
            }
            for r in rows
        ]


def complete_interview_with_report(
    session_id: int,
    user_id: int,
    overall_score: Optional[int],
    report_payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    report_json = validate_json_text(report_payload)
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT id FROM interview_sessions WHERE id = ? AND user_id = ?;",
            (session_id, user_id),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            """
            UPDATE interview_sessions
            SET status = 'completed',
                lifecycle_status = 'completed',
                evaluation_status = 'completed',
                overall_score = ?,
                final_report_json = ?,
                completed_at = COALESCE(completed_at, ?),
                ended_at = COALESCE(ended_at, ?)
            WHERE id = ? AND user_id = ?;
            """,
            (overall_score, report_json, now, now, session_id, user_id),
        )
    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def update_session_lifecycle(
    session_id: int,
    user_id: int,
    next_lifecycle: str,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT lifecycle_status FROM interview_sessions WHERE id = ? AND user_id = ?;",
            (session_id, user_id),
        ).fetchone()
        if row is None:
            return None
        current = row["lifecycle_status"]
        allowed = ALLOWED_LIFECYCLE_TRANSITIONS.get(current, set())
        if next_lifecycle not in allowed:
            raise ValueError(f"Invalid session state transition from '{current}' to '{next_lifecycle}'.")
        ended_at = now if next_lifecycle in ("completed", "cancelled", "interrupted", "failed") else None
        conn.execute(
            """
            UPDATE interview_sessions
            SET lifecycle_status = ?,
                ended_at = COALESCE(?, ended_at)
            WHERE id = ? AND user_id = ?;
            """,
            (next_lifecycle, ended_at, session_id, user_id),
        )
    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def save_reassessed_answer(
    session_id: int,
    question_number: int,
    user_id: int,
    corrected_transcript: str,
    score: int,
    evaluation_payload: Dict[str, Any],
    model_used: str,
    submitted_code: Optional[str] = None,
    programming_language: Optional[str] = None,
    transcription_quality_flags: Optional[Dict[str, Any]] = None,
    note: str = "Post-interview transcription correction",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    eval_json = validate_json_text(evaluation_payload)
    code_eval_json = validate_json_text(evaluation_payload.get("code_evaluation") or {})
    flags_json = validate_json_text(transcription_quality_flags or {})
    now = utc_now_iso()
    with db_transaction(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM interview_answers WHERE session_id = ? AND question_number = ? AND user_id = ?;",
            (session_id, question_number, user_id),
        ).fetchone()
        if existing is None:
            raise ValueError("Interview answer not found.")

        history = _safe_json_loads(existing["reassessment_history_json"] if "reassessment_history_json" in existing.keys() else "[]", [])
        if not isinstance(history, list):
            history = []

        prev_original = (
            existing["original_transcript"]
            if "original_transcript" in existing.keys() and existing["original_transcript"]
            else (existing["transcript_text"] or existing["user_answer"] or "")
        )
        history.append(
            {
                "reassessed_at": now,
                "previous_score": existing["score"],
                "previous_transcript": existing["transcript_text"] or existing["user_answer"] or "",
                "new_score": score,
                "new_transcript": corrected_transcript,
                "note": note,
            }
        )
        history_json = validate_json_text(history)

        next_code = submitted_code if submitted_code is not None else (existing["submitted_code"] if "submitted_code" in existing.keys() else "")
        next_lang = programming_language if programming_language is not None else (existing["programming_language"] if "programming_language" in existing.keys() else "")
        combined_user_answer = corrected_transcript if not next_code else f"{corrected_transcript}\n\n[{next_lang or 'code'}]\n{next_code}"

        cursor = conn.execute(
            """
            UPDATE interview_answers
            SET user_answer = ?,
                transcript_text = ?,
                original_transcript = ?,
                submitted_code = ?,
                programming_language = ?,
                score = ?,
                evaluation_json = ?,
                technical_evaluation_json = ?,
                code_evaluation_json = ?,
                transcription_quality_flags_json = ?,
                reassessment_history_json = ?,
                model_used = ?,
                reassessment_requested = 1,
                answered_at = ?
            WHERE session_id = ? AND question_number = ? AND user_id = ?;
            """,
            (
                combined_user_answer,
                corrected_transcript,
                prev_original,
                next_code,
                next_lang,
                score,
                eval_json,
                eval_json,
                code_eval_json,
                flags_json,
                history_json,
                model_used,
                now,
                session_id,
                question_number,
                user_id,
            ),
        )
        if cursor.rowcount != 1:
            raise ValueError("Interview answer not found.")
    return get_interview_session_detail(session_id, user_id, db_path=db_path)


def delete_interview_session(
    session_id: int, user_id: int, db_path: Optional[str] = None
) -> bool:
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM interview_sessions WHERE id = ? AND user_id = ?;",
            (session_id, user_id),
        )
        return cursor.rowcount == 1


def _assemble_interview_session(
    sess: Any, q_rows: Sequence[Any], evt_count: int
) -> Dict[str, Any]:
    questions = []
    for q in q_rows:
        keys = set(q.keys())
        ev = _safe_json_loads(q["evaluation_json"], {})
        code_ev = _safe_json_loads(
            q["code_evaluation_json"] if "code_evaluation_json" in keys else "{}", {}
        )
        if not code_ev and isinstance(ev, dict) and isinstance(ev.get("code_evaluation"), dict):
            code_ev = ev.get("code_evaluation")
        sm = _safe_json_loads(
            q["speech_metrics_json"] if "speech_metrics_json" in keys else "{}", {}
        )
        am = _safe_json_loads(
            q["audio_metadata_json"] if "audio_metadata_json" in keys else "{}", {}
        )
        qflags = _safe_json_loads(
            q["transcription_quality_flags_json"]
            if "transcription_quality_flags_json" in keys
            else "{}",
            {},
        )
        rhist = _safe_json_loads(
            q["reassessment_history_json"] if "reassessment_history_json" in keys else "[]", []
        )
        t_text = q["transcript_text"] if "transcript_text" in keys else q["user_answer"]
        orig_t = (
            q["original_transcript"]
            if ("original_transcript" in keys and q["original_transcript"])
            else t_text
        )
        questions.append(
            {
                "id": q["id"],
                "question_number": q["question_number"],
                "question_text": q["question_text"],
                "answer_format": (
                    q["answer_format"]
                    if ("answer_format" in keys and q["answer_format"])
                    else "voice_explanation"
                ),
                "typed_answer": q["typed_answer"] if "typed_answer" in keys else "",
                "submitted_code": q["submitted_code"] if "submitted_code" in keys else "",
                "programming_language": (
                    q["programming_language"] if "programming_language" in keys else ""
                ),
                "user_answer": q["user_answer"],
                "transcript_text": t_text,
                "original_transcript": orig_t,
                "score": q["score"],
                "evaluation": ev if ev and "score" in ev else None,
                "code_evaluation": (
                    code_ev if isinstance(code_ev, dict) and code_ev else None
                ),
                "speech_metrics": sm if sm else None,
                "audio_metadata": am if am else None,
                "transcription_quality_flags": (
                    qflags if isinstance(qflags, dict) and qflags else None
                ),
                "reassessment_history": rhist if isinstance(rhist, list) else [],
                "scoring_rubric_version": (
                    q["scoring_rubric_version"]
                    if ("scoring_rubric_version" in keys and q["scoring_rubric_version"])
                    else "v2"
                ),
                "is_skipped": bool(q["is_skipped"]) if "is_skipped" in keys else False,
                "reassessment_requested": (
                    bool(q["reassessment_requested"])
                    if "reassessment_requested" in keys
                    else False
                ),
                "answered_at": q["answered_at"] if "answered_at" in keys else None,
                "created_at": q["created_at"],
            }
        )
    data = dict(sess)
    data["use_resume"] = bool(data.get("use_resume", 0))
    data["config"] = _safe_json_loads(data.get("config_json"), {})
    data["system_check"] = _safe_json_loads(data.get("system_check_json"), {})
    final_rep = _safe_json_loads(data.get("final_report_json"), {})
    data["final_report"] = final_rep if final_rep else None
    data["monitoring_events_count"] = int(evt_count)
    data["questions"] = questions
    return data


def get_interview_session_detail(
    session_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        c_sess, c_q, c_evt = execute_batch(
            conn,
            (
                (
                    "SELECT * FROM interview_sessions WHERE id = ? AND user_id = ?;",
                    (session_id, user_id),
                ),
                (
                    "SELECT * FROM interview_answers WHERE session_id = ? AND user_id = ? ORDER BY question_number ASC;",
                    (session_id, user_id),
                ),
                (
                    "SELECT COUNT(*) FROM interview_monitoring_events WHERE session_id = ? AND user_id = ?;",
                    (session_id, user_id),
                ),
            ),
            auto_close=True,
        )
        sess = c_sess.fetchone()
        if sess is None:
            return None
        q_rows = c_q.fetchall()
        evt_count_row = c_evt.fetchone()
        return _assemble_interview_session(
            sess, q_rows, int(evt_count_row[0]) if evt_count_row else 0
        )


def list_interview_sessions_for_user(
    user_id: int, db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        c_sess, c_q, c_evt = execute_batch(
            conn,
            (
                ("SELECT * FROM interview_sessions WHERE user_id = ? ORDER BY id DESC;", (user_id,)),
                (
                    "SELECT * FROM interview_answers WHERE user_id = ? ORDER BY session_id DESC, question_number ASC;",
                    (user_id,),
                ),
                (
                    "SELECT session_id, COUNT(*) AS cnt FROM interview_monitoring_events WHERE user_id = ? GROUP BY session_id;",
                    (user_id,),
                ),
            ),
            auto_close=True,
        )
        sess_rows = c_sess.fetchall()
        answers_by_sess: Dict[int, List[Any]] = {}
        for q in c_q.fetchall():
            answers_by_sess.setdefault(int(q["session_id"]), []).append(q)
        events_by_sess = {int(r["session_id"]): int(r["cnt"]) for r in c_evt.fetchall()}
        return [
            _assemble_interview_session(
                s,
                answers_by_sess.get(int(s["id"]), []),
                events_by_sess.get(int(s["id"]), 0),
            )
            for s in sess_rows
        ]
