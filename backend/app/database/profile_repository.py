from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.database.connection import db_connection, db_transaction
from app.database.exceptions import DatabaseIntegrityError


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_full_profile(user_id: int, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Fetch user account summary, student profile (creating default if absent), and skills."""
    now = _utc_now_iso()
    with db_transaction(db_path) as conn:
        user_row = conn.execute(
            """
            SELECT id, full_name, email, mobile_number, is_mobile_verified, account_status
            FROM users WHERE id = ?;
            """,
            (user_id,),
        ).fetchone()
        if user_row is None:
            raise ValueError("User not found.")

        profile_row = conn.execute(
            "SELECT * FROM student_profiles WHERE user_id = ?;",
            (user_id,),
        ).fetchone()

        if profile_row is None:
            conn.execute(
                """
                INSERT INTO student_profiles (
                    user_id, education, target_role, career_interests,
                    available_hours_per_week, bio, created_at, updated_at
                ) VALUES (?, '', '', '', 0, '', ?, ?);
                """,
                (user_id, now, now),
            )
            profile_row = conn.execute(
                "SELECT * FROM student_profiles WHERE user_id = ?;",
                (user_id,),
            ).fetchone()

        skill_rows = conn.execute(
            """
            SELECT id, skill_name, normalized_name, category, source, created_at
            FROM skills
            WHERE user_id = ?
            ORDER BY category ASC, skill_name COLLATE NOCASE ASC;
            """,
            (user_id,),
        ).fetchall()

    profile_dict = dict(profile_row)
    user_dict = dict(user_row)
    return {
        "user": user_dict,
        "profile": profile_dict,
        "skills": [dict(s) for s in skill_rows],
    }


def get_user_avatar_meta(user_id: int, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Return avatar_filename and avatar_updated_at for user_id."""
    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT avatar_filename, avatar_updated_at FROM student_profiles WHERE user_id = ?;",
            (user_id,),
        ).fetchone()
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
        rows = conn.execute(
            """
            SELECT id, skill_name, normalized_name, category, source, created_at
            FROM skills
            WHERE user_id = ?
            ORDER BY category ASC, skill_name COLLATE NOCASE ASC;
            """,
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]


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


def get_dashboard_aggregates(user_id: int, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Aggregate real SQLite records for the authenticated user's dashboard."""
    with db_connection(db_path) as conn:
        resumes_count = int(
            conn.execute("SELECT COUNT(*) FROM resumes WHERE user_id = ?;", (user_id,)).fetchone()[0]
        )
        analyses_count = int(
            conn.execute("SELECT COUNT(*) FROM resume_analyses WHERE user_id = ?;", (user_id,)).fetchone()[0]
        )
        latest_analysis = conn.execute(
            """
            SELECT overall_score, target_role, created_at
            FROM resume_analyses
            WHERE user_id = ?
            ORDER BY id DESC LIMIT 1;
            """,
            (user_id,),
        ).fetchone()

        skill_rows = conn.execute(
            "SELECT category FROM skills WHERE user_id = ?;",
            (user_id,),
        ).fetchall()
        skills_count = len(skill_rows)
        technical_skills_count = sum(1 for r in skill_rows if r["category"] == "technical")
        soft_skills_count = sum(1 for r in skill_rows if r["category"] == "soft")

        skill_gaps_count = int(
            conn.execute("SELECT COUNT(*) FROM skill_gaps WHERE user_id = ?;", (user_id,)).fetchone()[0]
        )

        interview_total = int(
            conn.execute("SELECT COUNT(*) FROM interview_sessions WHERE user_id = ?;", (user_id,)).fetchone()[0]
        )
        interview_completed = int(
            conn.execute(
                "SELECT COUNT(*) FROM interview_sessions WHERE user_id = ? AND status = 'completed';",
                (user_id,),
            ).fetchone()[0]
        )
        avg_interview_row = conn.execute(
            """
            SELECT AVG(overall_score) AS avg_score
            FROM interview_sessions
            WHERE user_id = ? AND status = 'completed' AND overall_score IS NOT NULL;
            """,
            (user_id,),
        ).fetchone()
        avg_interview_score = (
            round(float(avg_interview_row["avg_score"]), 1)
            if avg_interview_row and avg_interview_row["avg_score"] is not None
            else None
        )

        career_plans_count = int(
            conn.execute("SELECT COUNT(*) FROM career_plans WHERE user_id = ?;", (user_id,)).fetchone()[0]
        )
        tasks_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_tasks,
                COALESCE(SUM(CASE WHEN is_completed = 1 THEN 1 ELSE 0 END), 0) AS completed_tasks
            FROM learning_tasks
            WHERE user_id = ?;
            """,
            (user_id,),
        ).fetchone()

        # Recent activity from actual stored records
        activities: List[Dict[str, str]] = []
        for row in conn.execute(
            "SELECT original_filename AS title, uploaded_at AS ts FROM resumes WHERE user_id = ? ORDER BY id DESC LIMIT 3;",
            (user_id,),
        ).fetchall():
            activities.append({"type": "resume_upload", "description": f"Uploaded resume: {row['title']}", "timestamp": row["ts"]})

        for row in conn.execute(
            "SELECT overall_score, target_role, created_at AS ts FROM resume_analyses WHERE user_id = ? ORDER BY id DESC LIMIT 3;",
            (user_id,),
        ).fetchall():
            role_txt = row["target_role"] or "General"
            activities.append(
                {
                    "type": "resume_analysis",
                    "description": f"Resume evaluated ({role_txt}): {row['overall_score']}/100",
                    "timestamp": row["ts"],
                }
            )

        for row in conn.execute(
            "SELECT target_role, created_at AS ts FROM skill_gaps WHERE user_id = ? ORDER BY id DESC LIMIT 2;",
            (user_id,),
        ).fetchall():
            activities.append({"type": "skill_gap", "description": f"Analyzed skill gaps for {row['target_role']}", "timestamp": row["ts"]})

        for row in conn.execute(
            "SELECT job_role, interview_type, status, created_at AS ts FROM interview_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 2;",
            (user_id,),
        ).fetchall():
            activities.append(
                {
                    "type": "interview",
                    "description": f"{row['interview_type'].title()} interview ({row['job_role']}) — {row['status']}",
                    "timestamp": row["ts"],
                }
            )

        for row in conn.execute(
            "SELECT recommended_role, created_at AS ts FROM career_plans WHERE user_id = ? ORDER BY id DESC LIMIT 2;",
            (user_id,),
        ).fetchall():
            activities.append(
                {
                    "type": "career_plan",
                    "description": f"Created career roadmap for {row['recommended_role']}",
                    "timestamp": row["ts"],
                }
            )

        prof_row = conn.execute(
            "SELECT updated_at, created_at FROM student_profiles WHERE user_id = ?;",
            (user_id,),
        ).fetchone()
        if prof_row and prof_row["updated_at"] != prof_row["created_at"]:
            activities.append(
                {
                    "type": "profile_update",
                    "description": "Updated student profile details",
                    "timestamp": prof_row["updated_at"],
                }
            )

        activities.sort(key=lambda item: item["timestamp"], reverse=True)

        return {
            "resumes_count": resumes_count,
            "analyses_count": analyses_count,
            "latest_resume_score": int(latest_analysis["overall_score"]) if latest_analysis else None,
            "latest_resume_role": latest_analysis["target_role"] if latest_analysis else "",
            "skills_count": skills_count,
            "technical_skills_count": technical_skills_count,
            "soft_skills_count": soft_skills_count,
            "skill_gaps_count": skill_gaps_count,
            "interview_sessions_count": interview_total,
            "completed_interviews_count": interview_completed,
            "average_interview_score": avg_interview_score,
            "career_plans_count": career_plans_count,
            "total_learning_tasks": int(tasks_row["total_tasks"]) if tasks_row else 0,
            "completed_learning_tasks": int(tasks_row["completed_tasks"]) if tasks_row else 0,
            "recent_activity": activities[:8],
        }
