from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional, Sequence

from app.database.connection import db_connection, db_transaction, execute_batch
from app.database.exceptions import DatabaseIntegrityError


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _create_default_student_profile(
    user_id: int, db_path: Optional[str] = None
) -> Dict[str, Any]:
    """Create and return the initial empty student_profiles row inside a write transaction."""
    now = _utc_now_iso()
    with db_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO student_profiles (
                user_id, education, target_role, career_interests,
                available_hours_per_week, bio, created_at, updated_at
            ) VALUES (?, '', '', '', 0, '', ?, ?);
            """,
            (user_id, now, now),
        )
        row = conn.execute(
            "SELECT * FROM student_profiles WHERE user_id = ?;",
            (user_id,),
        ).fetchone()
        return dict(row)


def get_full_profile(user_id: int, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Fetch user account summary, student profile (creating default only if absent), and skills."""
    with db_connection(db_path) as conn:
        c_user, c_prof, c_skills = execute_batch(
            conn,
            (
                (
                    """
                    SELECT id, full_name, email, mobile_number, is_mobile_verified, account_status
                    FROM users WHERE id = ?;
                    """,
                    (user_id,),
                ),
                ("SELECT * FROM student_profiles WHERE user_id = ?;", (user_id,)),
                (
                    """
                    SELECT id, skill_name, normalized_name, category, source, created_at
                    FROM skills
                    WHERE user_id = ?
                    ORDER BY category ASC, skill_name COLLATE NOCASE ASC;
                    """,
                    (user_id,),
                ),
            ),
            auto_close=True,
        )
        user_row = c_user.fetchone()
        if user_row is None:
            raise ValueError("User not found.")
        profile_row = c_prof.fetchone()
        skill_rows = c_skills.fetchall()

    profile_dict = (
        dict(profile_row)
        if profile_row is not None
        else _create_default_student_profile(user_id, db_path=db_path)
    )
    return {
        "user": dict(user_row),
        "profile": profile_dict,
        "skills": [dict(s) for s in skill_rows],
    }


def get_user_avatar_meta(user_id: int, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Return avatar_filename and avatar_updated_at for user_id."""
    with db_connection(db_path) as conn:
        (cursor,) = execute_batch(
            conn,
            (("SELECT avatar_filename, avatar_updated_at FROM student_profiles WHERE user_id = ?;", (user_id,)),),
            auto_close=True,
        )
        row = cursor.fetchone()
        if row is None:
            return {"avatar_filename": "", "avatar_updated_at": None}
        return {
            "avatar_filename": row["avatar_filename"] or "",
            "avatar_updated_at": row["avatar_updated_at"],
        }


def update_user_avatar(
    user_id: int, avatar_filename: str, db_path: Optional[str] = None
) -> Dict[str, Any]:
    """Atomically store or clear user's avatar_filename and return previous filename + timestamp."""
    now = _utc_now_iso()
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT avatar_filename FROM student_profiles WHERE user_id = ?;",
            (user_id,),
        ).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO student_profiles (
                    user_id, education, target_role, career_interests,
                    available_hours_per_week, bio, avatar_filename, avatar_updated_at,
                    created_at, updated_at
                ) VALUES (?, '', '', '', 0, '', ?, ?, ?, ?);
                """,
                (user_id, avatar_filename, now if avatar_filename else None, now, now),
            )
            previous_filename = ""
        else:
            previous_filename = row["avatar_filename"] or ""
            conn.execute(
                """
                UPDATE student_profiles
                SET avatar_filename = ?, avatar_updated_at = ?, updated_at = ?
                WHERE user_id = ?;
                """,
                (avatar_filename, now if avatar_filename else None, now, user_id),
            )
    return {
        "previous_filename": previous_filename,
        "avatar_filename": avatar_filename,
        "avatar_updated_at": now if avatar_filename else None,
    }


def update_student_profile_fields(
    user_id: int,
    full_name: Optional[str],
    profile_updates: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Atomically update allowed user full_name and student_profiles fields for user_id."""
    now = _utc_now_iso()
    allowed_columns = {
        "location",
        "bio",
        "college",
        "education",
        "branch",
        "current_year",
        "graduation_year",
        "academic_score",
        "score_scale",
        "target_role",
        "preferred_industry",
        "career_interests",
        "experience_level",
        "preferred_work_location",
        "available_hours_per_week",
        "github_url",
        "linkedin_url",
        "portfolio_url",
    }

    with db_transaction(db_path) as conn:
        if full_name is not None:
            conn.execute(
                "UPDATE users SET full_name = ?, updated_at = ? WHERE id = ?;",
                (full_name.strip(), now, user_id),
            )

        existing = conn.execute(
            "SELECT id FROM student_profiles WHERE user_id = ?;",
            (user_id,),
        ).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO student_profiles (
                    user_id, education, target_role, career_interests,
                    available_hours_per_week, bio, created_at, updated_at
                ) VALUES (?, '', '', '', 0, '', ?, ?);
                """,
                (user_id, now, now),
            )

        filtered = {k: v for k, v in profile_updates.items() if k in allowed_columns}
        if filtered:
            set_clauses = [f"{col} = ?" for col in filtered]
            set_clauses.append("updated_at = ?")
            params: List[Any] = list(filtered.values()) + [now, user_id]
            sql = f"UPDATE student_profiles SET {', '.join(set_clauses)} WHERE user_id = ?;"
            conn.execute(sql, params)

    return get_full_profile(user_id, db_path=db_path)


def list_user_skills(user_id: int, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return all skills owned by user_id."""
    with db_connection(db_path) as conn:
        (cursor,) = execute_batch(
            conn,
            (
                (
                    """
                    SELECT id, skill_name, normalized_name, category, source, created_at
                    FROM skills
                    WHERE user_id = ?
                    ORDER BY category ASC, skill_name COLLATE NOCASE ASC;
                    """,
                    (user_id,),
                ),
            ),
            auto_close=True,
        )
        return [dict(r) for r in cursor.fetchall()]


def add_user_skill(
    user_id: int,
    skill_name: str,
    category: str = "technical",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Insert a normalized skill for user_id, rejecting duplicates."""
    cleaned = skill_name.strip()
    normalized = " ".join(cleaned.lower().split())
    now = _utc_now_iso()

    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO skills (
                user_id, resume_id, skill_name, normalized_name,
                category, source, created_at
            ) VALUES (?, NULL, ?, ?, ?, 'manual', ?);
            """,
            (user_id, cleaned, normalized, category, now),
        )
        skill_id = int(cursor.lastrowid)
        row = conn.execute(
            "SELECT id, skill_name, normalized_name, category, source, created_at FROM skills WHERE id = ? AND user_id = ?;",
            (skill_id, user_id),
        ).fetchone()
        if row is None:
            raise DatabaseIntegrityError("Failed to verify created skill.")
        return dict(row)


def delete_user_skill(user_id: int, skill_id: int, db_path: Optional[str] = None) -> bool:
    """Delete a skill only if owned by user_id."""
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM skills WHERE id = ? AND user_id = ?;",
            (skill_id, user_id),
        )
        return cursor.rowcount > 0


def _build_recent_activity(
    *,
    resume_rows: Sequence[Any],
    analysis_rows: Sequence[Any],
    gap_rows: Sequence[Any],
    interview_rows: Sequence[Any],
    plan_rows: Sequence[Any],
    profile_row: Optional[Any],
) -> List[Dict[str, str]]:
    activities: List[Dict[str, str]] = []
    for row in resume_rows[:3]:
        activities.append(
            {
                "type": "resume_upload",
                "description": f"Uploaded resume: {row['original_filename']}",
                "timestamp": row["uploaded_at"],
            }
        )
    for row in analysis_rows[:3]:
        role_txt = row["target_role"] or "General"
        activities.append(
            {
                "type": "resume_analysis",
                "description": f"Resume evaluated ({role_txt}): {row['overall_score']}/100",
                "timestamp": row["created_at"],
            }
        )
    for row in gap_rows[:2]:
        activities.append(
            {
                "type": "skill_gap",
                "description": f"Analyzed skill gaps for {row['target_role']}",
                "timestamp": row["created_at"],
            }
        )
    for row in interview_rows[:2]:
        activities.append(
            {
                "type": "interview",
                "description": f"{row['interview_type'].title()} interview ({row['job_role']}) — {row['status']}",
                "timestamp": row["created_at"],
            }
        )
    for row in plan_rows[:2]:
        activities.append(
            {
                "type": "career_plan",
                "description": f"Created career roadmap for {row['recommended_role']}",
                "timestamp": row["created_at"],
            }
        )
    if profile_row and profile_row["updated_at"] != profile_row["created_at"]:
        activities.append(
            {
                "type": "profile_update",
                "description": "Updated student profile details",
                "timestamp": profile_row["updated_at"],
            }
        )
    activities.sort(key=lambda item: item["timestamp"], reverse=True)
    return activities[:8]


def _assemble_dashboard_aggregates(
    *,
    resumes_count: int,
    analyses_count: int,
    latest_analysis: Optional[Any],
    skill_rows: Sequence[Any],
    skill_gaps_count: int,
    interview_agg: Optional[Any],
    career_plans_count: int,
    tasks_row: Optional[Any],
    recent_activity: List[Dict[str, str]],
) -> Dict[str, Any]:
    skills_count = len(skill_rows)
    technical_skills_count = sum(1 for r in skill_rows if r["category"] == "technical")
    soft_skills_count = sum(1 for r in skill_rows if r["category"] == "soft")

    avg_score_raw = interview_agg["avg_score"] if interview_agg else None
    avg_interview_score = round(float(avg_score_raw), 1) if avg_score_raw is not None else None

    return {
        "resumes_count": resumes_count,
        "analyses_count": analyses_count,
        "latest_resume_score": int(latest_analysis["overall_score"]) if latest_analysis else None,
        "latest_resume_role": latest_analysis["target_role"] if latest_analysis else "",
        "skills_count": skills_count,
        "technical_skills_count": technical_skills_count,
        "soft_skills_count": soft_skills_count,
        "skill_gaps_count": skill_gaps_count,
        "interview_sessions_count": int(interview_agg["total_count"] or 0) if interview_agg else 0,
        "completed_interviews_count": int(interview_agg["completed_count"] or 0) if interview_agg else 0,
        "average_interview_score": avg_interview_score,
        "career_plans_count": career_plans_count,
        "total_learning_tasks": int(tasks_row["total_tasks"] or 0) if tasks_row else 0,
        "completed_learning_tasks": int(tasks_row["completed_tasks"] or 0) if tasks_row else 0,
        "recent_activity": recent_activity,
    }


_DASHBOARD_AGG_STATEMENTS = (
    ("SELECT COUNT(*) AS cnt FROM resumes WHERE user_id = ?;", True),
    ("SELECT COUNT(*) AS cnt FROM resume_analyses WHERE user_id = ?;", True),
    (
        "SELECT overall_score, target_role, created_at FROM resume_analyses WHERE user_id = ? ORDER BY id DESC LIMIT 1;",
        True,
    ),
    ("SELECT COUNT(*) AS cnt FROM skill_gaps WHERE user_id = ?;", True),
    (
        """
        SELECT
            COUNT(*) AS total_count,
            COALESCE(SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_count,
            AVG(CASE WHEN status = 'completed' AND overall_score IS NOT NULL THEN overall_score END) AS avg_score
        FROM interview_sessions WHERE user_id = ?;
        """,
        True,
    ),
    ("SELECT COUNT(*) AS cnt FROM career_plans WHERE user_id = ?;", True),
    (
        """
        SELECT
            COUNT(*) AS total_tasks,
            COALESCE(SUM(CASE WHEN is_completed = 1 THEN 1 ELSE 0 END), 0) AS completed_tasks
        FROM learning_tasks
        WHERE user_id = ?;
        """,
        True,
    ),
    ("SELECT original_filename, uploaded_at FROM resumes WHERE user_id = ? ORDER BY id DESC LIMIT 3;", True),
    ("SELECT overall_score, target_role, created_at FROM resume_analyses WHERE user_id = ? ORDER BY id DESC LIMIT 3;", True),
    ("SELECT target_role, created_at FROM skill_gaps WHERE user_id = ? ORDER BY id DESC LIMIT 2;", True),
    ("SELECT job_role, interview_type, status, created_at FROM interview_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 2;", True),
    ("SELECT recommended_role, created_at FROM career_plans WHERE user_id = ? ORDER BY id DESC LIMIT 2;", True),
)


def get_dashboard_aggregates(user_id: int, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Aggregate real SQLite records for the authenticated user's dashboard in a single pipeline batch."""
    statements = [(sql, (user_id,)) for sql, _ in _DASHBOARD_AGG_STATEMENTS] + [
        ("SELECT category FROM skills WHERE user_id = ?;", (user_id,)),
        ("SELECT updated_at, created_at FROM student_profiles WHERE user_id = ?;", (user_id,)),
    ]
    with db_connection(db_path) as conn:
        cursors = execute_batch(conn, statements, auto_close=True)
        resumes_count = int(cursors[0].fetchone()[0])
        analyses_count = int(cursors[1].fetchone()[0])
        latest_analysis = cursors[2].fetchone()
        skill_gaps_count = int(cursors[3].fetchone()[0])
        interview_agg = cursors[4].fetchone()
        career_plans_count = int(cursors[5].fetchone()[0])
        tasks_row = cursors[6].fetchone()
        act_resumes = cursors[7].fetchall()
        act_analyses = cursors[8].fetchall()
        act_gaps = cursors[9].fetchall()
        act_interviews = cursors[10].fetchall()
        act_plans = cursors[11].fetchall()
        skill_rows = cursors[12].fetchall()
        prof_row = cursors[13].fetchone()

    recent_activity = _build_recent_activity(
        resume_rows=act_resumes,
        analysis_rows=act_analyses,
        gap_rows=act_gaps,
        interview_rows=act_interviews,
        plan_rows=act_plans,
        profile_row=prof_row,
    )
    return _assemble_dashboard_aggregates(
        resumes_count=resumes_count,
        analyses_count=analyses_count,
        latest_analysis=latest_analysis,
        skill_rows=skill_rows,
        skill_gaps_count=skill_gaps_count,
        interview_agg=interview_agg,
        career_plans_count=career_plans_count,
        tasks_row=tasks_row,
        recent_activity=recent_activity,
    )


def get_dashboard_bundle(user_id: int, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Fetch profile, skills, and dashboard aggregates in one single database round-trip."""
    statements = [
        (
            "SELECT id, full_name, email, mobile_number, is_mobile_verified, account_status FROM users WHERE id = ?;",
            (user_id,),
        ),
        ("SELECT * FROM student_profiles WHERE user_id = ?;", (user_id,)),
        (
            "SELECT id, skill_name, normalized_name, category, source, created_at FROM skills WHERE user_id = ? ORDER BY category ASC, skill_name COLLATE NOCASE ASC;",
            (user_id,),
        ),
    ] + [(sql, (user_id,)) for sql, _ in _DASHBOARD_AGG_STATEMENTS]

    with db_connection(db_path) as conn:
        cursors = execute_batch(conn, statements, auto_close=True)
        user_row = cursors[0].fetchone()
        if user_row is None:
            raise ValueError("User not found.")
        profile_row = cursors[1].fetchone()
        skill_rows = cursors[2].fetchall()

        resumes_count = int(cursors[3].fetchone()[0])
        analyses_count = int(cursors[4].fetchone()[0])
        latest_analysis = cursors[5].fetchone()
        skill_gaps_count = int(cursors[6].fetchone()[0])
        interview_agg = cursors[7].fetchone()
        career_plans_count = int(cursors[8].fetchone()[0])
        tasks_row = cursors[9].fetchone()
        act_resumes = cursors[10].fetchall()
        act_analyses = cursors[11].fetchall()
        act_gaps = cursors[12].fetchall()
        act_interviews = cursors[13].fetchall()
        act_plans = cursors[14].fetchall()

    profile_dict = (
        dict(profile_row)
        if profile_row is not None
        else _create_default_student_profile(user_id, db_path=db_path)
    )
    recent_activity = _build_recent_activity(
        resume_rows=act_resumes,
        analysis_rows=act_analyses,
        gap_rows=act_gaps,
        interview_rows=act_interviews,
        plan_rows=act_plans,
        profile_row=profile_dict,
    )
    stats = _assemble_dashboard_aggregates(
        resumes_count=resumes_count,
        analyses_count=analyses_count,
        latest_analysis=latest_analysis,
        skill_rows=skill_rows,
        skill_gaps_count=skill_gaps_count,
        interview_agg=interview_agg,
        career_plans_count=career_plans_count,
        tasks_row=tasks_row,
        recent_activity=recent_activity,
    )
    return {
        "user": dict(user_row),
        "profile": profile_dict,
        "skills": [dict(s) for s in skill_rows],
        "stats": stats,
    }


def get_progress_bundle(user_id: int, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Fetch all data needed for Progress Tracker in one single database round-trip without N+1 joins."""
    statements = (
        (
            "SELECT id, full_name, email, mobile_number, is_mobile_verified, account_status FROM users WHERE id = ?;",
            (user_id,),
        ),
        ("SELECT * FROM student_profiles WHERE user_id = ?;", (user_id,)),
        (
            "SELECT id, skill_name, normalized_name, category, source, created_at FROM skills WHERE user_id = ? ORDER BY category ASC, skill_name COLLATE NOCASE ASC;",
            (user_id,),
        ),
        (
            "SELECT original_filename, uploaded_at FROM resumes WHERE user_id = ? ORDER BY id DESC LIMIT 3;",
            (user_id,),
        ),
        (
            """
            SELECT a.overall_score, a.target_role, a.created_at, r.original_filename
            FROM resume_analyses a
            JOIN resumes r ON r.id = a.resume_id
            WHERE a.user_id = ?
            ORDER BY a.id DESC;
            """,
            (user_id,),
        ),
        (
            """
            SELECT id, target_role, matched_skills_json, missing_skills_json, recommendations_json, created_at
            FROM skill_gaps
            WHERE user_id = ?
            ORDER BY id DESC;
            """,
            (user_id,),
        ),
        (
            """
            SELECT id, job_role, interview_type, status, overall_score, completed_at, created_at
            FROM interview_sessions
            WHERE user_id = ?
            ORDER BY id DESC;
            """,
            (user_id,),
        ),
        (
            """
            SELECT
                COUNT(*) AS total_tasks,
                COALESCE(SUM(CASE WHEN is_completed = 1 THEN 1 ELSE 0 END), 0) AS completed_tasks
            FROM learning_tasks
            WHERE user_id = ?;
            """,
            (user_id,),
        ),
        (
            "SELECT recommended_role, created_at FROM career_plans WHERE user_id = ? ORDER BY id DESC LIMIT 2;",
            (user_id,),
        ),
    )

    with db_connection(db_path) as conn:
        cursors = execute_batch(conn, statements, auto_close=True)
        user_row = cursors[0].fetchone()
        if user_row is None:
            raise ValueError("User not found.")
        profile_row = cursors[1].fetchone()
        skill_rows = cursors[2].fetchall()
        resume_rows = cursors[3].fetchall()
        analysis_rows = cursors[4].fetchall()
        gap_rows = cursors[5].fetchall()
        interview_rows = cursors[6].fetchall()
        tasks_row = cursors[7].fetchone()
        plan_rows = cursors[8].fetchall()

    profile_dict = (
        dict(profile_row)
        if profile_row is not None
        else _create_default_student_profile(user_id, db_path=db_path)
    )

    gaps_summary: List[Dict[str, Any]] = []
    for row in gap_rows:
        matched = json.loads(row["matched_skills_json"])
        missing = json.loads(row["missing_skills_json"])
        recs = json.loads(row["recommendations_json"])
        req_total = len(recs.get("required_technical_skills", [])) + len(recs.get("required_soft_skills", []))
        denom = max(req_total, len(matched) + len(missing), 1)
        match_pct = min(int(round((len(matched) / denom) * 100)), 100)
        gaps_summary.append(
            {
                "id": row["id"],
                "target_role": row["target_role"],
                "match_percentage": match_pct,
                "created_at": row["created_at"],
            }
        )

    scored_interviews = [
        int(r["overall_score"])
        for r in interview_rows
        if r["status"] == "completed" and r["overall_score"] is not None
    ]
    avg_interview_score = (
        round(sum(scored_interviews) / len(scored_interviews), 1)
        if scored_interviews
        else 0.0
    )

    recent_activity = _build_recent_activity(
        resume_rows=resume_rows,
        analysis_rows=analysis_rows,
        gap_rows=gap_rows,
        interview_rows=interview_rows,
        plan_rows=plan_rows,
        profile_row=profile_dict,
    )

    return {
        "user": dict(user_row),
        "profile": profile_dict,
        "skills": [dict(s) for s in skill_rows],
        "analyses": [dict(a) for a in analysis_rows],
        "gaps": gaps_summary,
        "interviews": [dict(s) for s in interview_rows],
        "average_interview_score": avg_interview_score,
        "total_learning_tasks": int(tasks_row["total_tasks"] or 0) if tasks_row else 0,
        "completed_learning_tasks": int(tasks_row["completed_tasks"] or 0) if tasks_row else 0,
        "recent_activity": recent_activity,
    }
