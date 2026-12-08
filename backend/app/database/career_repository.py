import json
from typing import Any, Dict, List, Optional, Sequence

from app.database.connection import db_connection, db_transaction, execute_batch
from app.database.repository import utc_now_iso, validate_json_text


def save_career_plan_with_tasks(
    user_id: int,
    recommended_role: str,
    timeframe: str,
    reason: str,
    roadmap_payload: Dict[str, Any],
    model_used: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist a generated career plan and its learning_tasks atomically."""
    roadmap_json = validate_json_text(roadmap_payload)
    now = utc_now_iso()
    milestones = roadmap_payload.get("weekly_milestones", [])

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
        plan_id = int(cursor.lastrowid)

        for idx, m in enumerate(milestones, start=1):
            m_type = m.get("milestone_type", "weekly")
            if m_type not in ("weekly", "monthly", "project", "placement"):
                m_type = "weekly"
            conn.execute(
                """
                INSERT INTO learning_tasks (
                    plan_id, user_id, title, description,
                    milestone_type, milestone_order, is_completed, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, ?);
                """,
                (
                    plan_id,
                    user_id,
                    str(m.get("title", f"Week {idx} Milestone")),
                    str(m.get("description", "")),
                    m_type,
                    idx,
                    now,
                ),
            )

    return get_career_plan_detail(plan_id, user_id, db_path=db_path)


def _assemble_career_plan(row: Any, task_rows: Sequence[Any]) -> Dict[str, Any]:
    tasks = [
        {
            "id": t["id"],
            "plan_id": t["plan_id"],
            "title": t["title"],
            "description": t["description"],
            "milestone_type": t["milestone_type"],
            "milestone_order": t["milestone_order"],
            "is_completed": bool(t["is_completed"]),
            "completed_at": t["completed_at"],
            "created_at": t["created_at"],
        }
        for t in task_rows
    ]
    completed = sum(1 for t in tasks if t["is_completed"])
    pct = int(round((completed / len(tasks)) * 100)) if tasks else 0
    data = dict(row)
    data["roadmap"] = json.loads(data.pop("roadmap_json"))
    data["tasks"] = tasks
    data["completion_percentage"] = pct
    return data


def get_career_plan_detail(
    plan_id: int, user_id: int, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        c_plan, c_tasks = execute_batch(
            conn,
            (
                ("SELECT * FROM career_plans WHERE id = ? AND user_id = ?;", (plan_id, user_id)),
                (
                    "SELECT * FROM learning_tasks WHERE plan_id = ? AND user_id = ? ORDER BY milestone_order ASC;",
                    (plan_id, user_id),
                ),
            ),
            auto_close=True,
        )
        row = c_plan.fetchone()
        if row is None:
            return None
        return _assemble_career_plan(row, c_tasks.fetchall())


def list_career_plans_for_user(user_id: int, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    with db_connection(db_path) as conn:
        c_plans, c_tasks = execute_batch(
            conn,
            (
                ("SELECT * FROM career_plans WHERE user_id = ? ORDER BY id DESC;", (user_id,)),
                (
                    "SELECT * FROM learning_tasks WHERE user_id = ? ORDER BY plan_id DESC, milestone_order ASC;",
                    (user_id,),
                ),
            ),
            auto_close=True,
        )
        plan_rows = c_plans.fetchall()
        tasks_by_plan: Dict[int, List[Any]] = {}
        for t in c_tasks.fetchall():
            tasks_by_plan.setdefault(int(t["plan_id"]), []).append(t)
        return [
            _assemble_career_plan(p, tasks_by_plan.get(int(p["id"]), []))
            for p in plan_rows
        ]


def update_learning_task_completion(
    task_id: int, user_id: int, is_completed: bool, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    now = utc_now_iso()
    completed_at = now if is_completed else None
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE learning_tasks
            SET is_completed = ?, completed_at = ?
            WHERE id = ? AND user_id = ?;
            """,
            (1 if is_completed else 0, completed_at, task_id, user_id),
        )
        if cursor.rowcount != 1:
            return None
        row = conn.execute(
            "SELECT * FROM learning_tasks WHERE id = ? AND user_id = ?;",
            (task_id, user_id),
        ).fetchone()
        return {
            "id": row["id"],
            "plan_id": row["plan_id"],
            "title": row["title"],
            "description": row["description"],
            "milestone_type": row["milestone_type"],
            "milestone_order": row["milestone_order"],
            "is_completed": bool(row["is_completed"]),
            "completed_at": row["completed_at"],
            "created_at": row["created_at"],
        }
