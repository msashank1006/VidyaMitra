import json
from typing import Any, Dict, List, Optional

from app.database.connection import db_connection, db_transaction, execute_batch
from app.database.repository import utc_now_iso, validate_json_text


def get_candidate_verified_skills(
    user_id: int, resume_id: Optional[int] = None, db_path: Optional[str] = None
) -> List[str]:
    """Collect normalized unique skills from the user's profile and resume analysis."""
    seen = {}
    if resume_id is not None:
        analysis_query = (
            "SELECT report_json FROM resume_analyses WHERE resume_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1;",
            (resume_id, user_id),
        )
    else:
        analysis_query = (
            "SELECT report_json FROM resume_analyses WHERE user_id = ? ORDER BY id DESC LIMIT 1;",
            (user_id,),
        )

    with db_connection(db_path) as conn:
        c_skills, c_analysis = execute_batch(
            conn,
            (
                ("SELECT skill_name FROM skills WHERE user_id = ?;", (user_id,)),
                analysis_query,
            ),
            auto_close=True,
        )
        for row in c_skills.fetchall():
            key = row["skill_name"].strip().lower()
            if key and key not in seen:
                seen[key] = row["skill_name"].strip()

        analysis = c_analysis.fetchone()
        if analysis:
            try:
                parsed = json.loads(analysis["report_json"])
                for s in (parsed.get("technical_skills") or []) + (parsed.get("soft_skills") or []):
                    key = str(s).strip().lower()
                    if key and key not in seen:
                        seen[key] = str(s).strip()
            except (json.JSONDecodeError, TypeError):
                pass

    return list(seen.values())


def save_skill_gap_record(
    user_id: int,
    target_role: str,
    report: Dict[str, Any],
    model_used: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist a validated skill gap report in skill_gaps."""
    now = utc_now_iso()
    matched_json = validate_json_text(report.get("matched_skills", []))
    missing_json = validate_json_text(report.get("missing_skills", []))
    uncertain_json = validate_json_text(report.get("uncertain_skills", []))
    rec_payload = {
        "required_technical_skills": report.get("required_technical_skills", []),
        "required_soft_skills": report.get("required_soft_skills", []),
        "priority_gaps": report.get("priority_gaps", []),
        "learning_recommendations": report.get("learning_recommendations", []),
        "suggested_projects": report.get("suggested_projects", []),
    }
    rec_json = validate_json_text(rec_payload)

    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO skill_gaps (
                user_id, target_role, matched_skills_json, missing_skills_json,
                uncertain_skills_json, recommendations_json, model_used, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (user_id, target_role, matched_json, missing_json, uncertain_json, rec_json, model_used, now),
        )
        gap_id = int(cursor.lastrowid)
        row = conn.execute(
            "SELECT * FROM skill_gaps WHERE id = ? AND user_id = ?;",
            (gap_id, user_id),
        ).fetchone()
        return _row_to_gap_record(dict(row))


def list_skill_gaps_for_user(user_id: int, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """List saved skill gap analyses for user_id (newest first)."""
    with db_connection(db_path) as conn:
        (cursor,) = execute_batch(
            conn,
            (("SELECT * FROM skill_gaps WHERE user_id = ? ORDER BY id DESC;", (user_id,)),),
            auto_close=True,
        )
        return [_row_to_gap_record(dict(r)) for r in cursor.fetchall()]


def _row_to_gap_record(row: Dict[str, Any]) -> Dict[str, Any]:
    matched = json.loads(row["matched_skills_json"])
    missing = json.loads(row["missing_skills_json"])
    uncertain = json.loads(row["uncertain_skills_json"])
    recs = json.loads(row["recommendations_json"])
    req_total = len(recs.get("required_technical_skills", [])) + len(recs.get("required_soft_skills", []))
    denom = max(req_total, len(matched) + len(missing), 1)
    match_pct = min(int(round((len(matched) / denom) * 100)), 100)

    return {
        "id": row["id"],
        "target_role": row["target_role"],
        "match_percentage": match_pct,
        "verified_skills": matched,
        "model_used": row["model_used"],
        "created_at": row["created_at"],
        "report": {
            "required_technical_skills": recs.get("required_technical_skills", []),
            "required_soft_skills": recs.get("required_soft_skills", []),
            "matched_skills": matched,
            "missing_skills": missing,
            "uncertain_skills": uncertain,
            "priority_gaps": recs.get("priority_gaps", []),
            "learning_recommendations": recs.get("learning_recommendations", []),
            "suggested_projects": recs.get("suggested_projects", []),
        },
    }
