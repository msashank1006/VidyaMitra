from datetime import datetime, timezone
import logging
import sqlite3
from typing import Callable, Optional, Tuple

from app.database.connection import db_connection, db_transaction
from app.database.exceptions import DatabaseError, DatabaseMigrationError
from app.database.schema import (
    CREATE_INDEXES_SQL,
    CREATE_TABLES_SQL,
    CREATE_TRIGGERS_SQL,
    MIGRATIONS_TABLE_SQL,
)

logger = logging.getLogger("vidyamitra.database.migrations")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _migration_v1_initial_schema(conn: sqlite3.Connection) -> None:
    """Create the initial 12 application tables, triggers, and indexes."""
    for ddl in CREATE_TABLES_SQL:
        conn.execute(ddl)
    for trg_ddl in CREATE_TRIGGERS_SQL:
        conn.execute(trg_ddl)
    for idx_ddl in CREATE_INDEXES_SQL:
        conn.execute(idx_ddl)


def _migration_v2_ownership_and_json_constraints(conn: sqlite3.Connection) -> None:
    """Ensure ownership triggers and composite constraints exist on upgraded DBs."""
    for trg_ddl in CREATE_TRIGGERS_SQL:
        conn.execute(trg_ddl)

    # Ensure unique (id, user_id) indexes exist on parent tables for composite FKs
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_resumes_id_user ON resumes (id, user_id);")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_interview_sessions_id_user ON interview_sessions (id, user_id);")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_career_plans_id_user ON career_plans (id, user_id);")

    # Add cross-user ownership triggers for legacy v1 child tables if not rebuilt
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_resume_analyses_owner_insert
        BEFORE INSERT ON resume_analyses
        FOR EACH ROW
        WHEN NOT EXISTS (
            SELECT 1 FROM resumes WHERE id = NEW.resume_id AND user_id = NEW.user_id
        )
        BEGIN
            SELECT RAISE(ABORT, 'FOREIGN KEY constraint failed: resume_analyses ownership mismatch');
        END;
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_interview_answers_owner_insert
        BEFORE INSERT ON interview_answers
        FOR EACH ROW
        WHEN NOT EXISTS (
            SELECT 1 FROM interview_sessions WHERE id = NEW.session_id AND user_id = NEW.user_id
        )
        BEGIN
            SELECT RAISE(ABORT, 'FOREIGN KEY constraint failed: interview_answers ownership mismatch');
        END;
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_learning_tasks_owner_insert
        BEFORE INSERT ON learning_tasks
        FOR EACH ROW
        WHEN NOT EXISTS (
            SELECT 1 FROM career_plans WHERE id = NEW.plan_id AND user_id = NEW.user_id
        )
        BEGIN
            SELECT RAISE(ABORT, 'FOREIGN KEY constraint failed: learning_tasks ownership mismatch');
        END;
        """
    )


MIGRATIONS: Tuple[Tuple[int, str, Callable[[sqlite3.Connection], None]], ...] = (
    (1, "initial_vidyamitra_schema", _migration_v1_initial_schema),
    (2, "enforce_ownership_and_json_constraints", _migration_v2_enforce_ownership := _migration_v2_ownership_and_json_constraints),
)


def initialize_database(db_path: Optional[str] = None) -> int:
    """Safely initialize the database and apply any pending versioned migrations."""
    try:
        with db_transaction(db_path) as conn:
            conn.execute(MIGRATIONS_TABLE_SQL)
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS current_version FROM schema_migrations;"
            ).fetchone()
            current_version = int(row["current_version"]) if row else 0

            for version, name, migration_fn in MIGRATIONS:
                if version > current_version:
                    logger.info("Applying database migration v%s (%s)", version, name)
                    migration_fn(conn)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?);",
                        (version, name, _utc_now()),
                    )
                    current_version = version

            return current_version
    except DatabaseError as exc:
        raise DatabaseMigrationError(f"Database initialization failed: {exc}") from exc
    except Exception as exc:
        raise DatabaseMigrationError("Database initialization failed unexpectedly.") from exc


def get_schema_version(db_path: Optional[str] = None) -> int:
    """Return the latest applied schema migration version, or 0 if uninitialized."""
    with db_connection(db_path) as conn:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations';"
        ).fetchone()
        if not exists:
            return 0
        row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS current_version FROM schema_migrations;"
        ).fetchone()
        return int(row["current_version"]) if row else 0
