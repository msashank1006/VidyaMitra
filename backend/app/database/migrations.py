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

    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_resumes_id_user ON resumes (id, user_id);")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_interview_sessions_id_user ON interview_sessions (id, user_id);")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_career_plans_id_user ON career_plans (id, user_id);")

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


def _migration_v3_auth_and_sessions(conn: sqlite3.Connection) -> None:
    """Add session rotation, password reset tokens, rate limits, and OTP challenge metadata."""
    existing_otp_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(otp_verifications);").fetchall()
    }
    if "challenge_id" not in existing_otp_cols:
        conn.execute("ALTER TABLE otp_verifications ADD COLUMN challenge_id TEXT;")
    if "delivery_status" not in existing_otp_cols:
        conn.execute(
            "ALTER TABLE otp_verifications ADD COLUMN delivery_status TEXT NOT NULL DEFAULT 'pending';"
        )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_otp_challenge_id ON otp_verifications (challenge_id);"
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL UNIQUE,
            user_id INTEGER NOT NULL,
            family_id TEXT NOT NULL,
            refresh_token_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            revoked_at TEXT,
            revoke_reason TEXT NOT NULL DEFAULT '',
            last_used_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_auth_sessions_user_id ON auth_sessions (user_id);"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_auth_sessions_family_id ON auth_sessions (family_id);"
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS password_reset_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_id TEXT NOT NULL UNIQUE,
            user_id INTEGER NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            is_consumed INTEGER NOT NULL DEFAULT 0 CHECK (is_consumed IN (0, 1)),
            consumed_at TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_password_reset_user_id ON password_reset_tokens (user_id);"
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_rate_limits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bucket_key TEXT NOT NULL UNIQUE,
            attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
            window_started_at TEXT NOT NULL,
            blocked_until TEXT,
            updated_at TEXT NOT NULL
        );
        """
    )


def _migration_v4_extended_student_profile(conn: sqlite3.Connection) -> None:
    """Add extended personal, academic, and career fields to student_profiles."""
    existing_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(student_profiles);").fetchall()
    }
    new_columns = (
        ("location", "TEXT NOT NULL DEFAULT ''"),
        ("college", "TEXT NOT NULL DEFAULT ''"),
        ("branch", "TEXT NOT NULL DEFAULT ''"),
        ("current_year", "TEXT NOT NULL DEFAULT ''"),
        ("graduation_year", "INTEGER"),
        ("academic_score", "REAL"),
        ("score_scale", "TEXT NOT NULL DEFAULT 'cgpa_10'"),
        ("preferred_industry", "TEXT NOT NULL DEFAULT ''"),
        ("experience_level", "TEXT NOT NULL DEFAULT ''"),
        ("preferred_work_location", "TEXT NOT NULL DEFAULT ''"),
        ("github_url", "TEXT NOT NULL DEFAULT ''"),
        ("linkedin_url", "TEXT NOT NULL DEFAULT ''"),
        ("portfolio_url", "TEXT NOT NULL DEFAULT ''"),
    )
    for col_name, col_def in new_columns:
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE student_profiles ADD COLUMN {col_name} {col_def};")


def _migration_v5_consumed_widget_tokens(conn: sqlite3.Connection) -> None:
    """Create replay-prevention table for consumed MSG91 OTP Widget access tokens."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS consumed_widget_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_hash TEXT NOT NULL UNIQUE,
            challenge_id TEXT NOT NULL,
            purpose TEXT NOT NULL,
            mobile_number TEXT NOT NULL,
            consumed_at TEXT NOT NULL
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_consumed_widget_challenge ON consumed_widget_tokens (challenge_id);"
    )


def _migration_v6_video_voice_interviews(conn: sqlite3.Connection) -> None:
    """Extend interview tables for voice/video modes, consent, system checks, speech analytics, and monitoring events."""
    sess_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(interview_sessions);").fetchall()
    }
    session_additions = (
        ("interview_mode", "TEXT NOT NULL DEFAULT 'text'"),
        ("category_label", "TEXT NOT NULL DEFAULT 'technical'"),
        ("lifecycle_status", "TEXT NOT NULL DEFAULT 'in_progress' CHECK (lifecycle_status IN ('created', 'pre_check', 'ready', 'in_progress', 'processing', 'completed', 'interrupted', 'cancelled', 'failed'))"),
        ("duration_minutes", "INTEGER NOT NULL DEFAULT 15"),
        ("language", "TEXT NOT NULL DEFAULT 'en'"),
        ("use_resume", "INTEGER NOT NULL DEFAULT 0"),
        ("job_description", "TEXT NOT NULL DEFAULT ''"),
        ("config_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("consent_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("consent_accepted_at", "TEXT"),
        ("system_check_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("room_check_status", "TEXT NOT NULL DEFAULT 'not_started'"),
        ("started_at", "TEXT"),
        ("ended_at", "TEXT"),
        ("final_report_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("evaluation_status", "TEXT NOT NULL DEFAULT 'pending'"),
        ("rubric_version", "TEXT NOT NULL DEFAULT 'v2'"),
    )
    for col_name, col_def in session_additions:
        if col_name not in sess_cols:
            conn.execute(f"ALTER TABLE interview_sessions ADD COLUMN {col_name} {col_def};")

    ans_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(interview_answers);").fetchall()
    }
    answer_additions = (
        ("transcript_text", "TEXT NOT NULL DEFAULT ''"),
        ("audio_metadata_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("speech_metrics_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("is_skipped", "INTEGER NOT NULL DEFAULT 0"),
        ("reassessment_requested", "INTEGER NOT NULL DEFAULT 0"),
        ("answered_at", "TEXT"),
    )
    for col_name, col_def in answer_additions:
        if col_name not in ans_cols:
            conn.execute(f"ALTER TABLE interview_answers ADD COLUMN {col_name} {col_def};")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS interview_monitoring_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_uid TEXT NOT NULL UNIQUE,
            session_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'info' CHECK (severity IN ('info', 'warning')),
            question_number INTEGER,
            duration_ms INTEGER,
            metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
            occurred_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (session_id, user_id) REFERENCES interview_sessions (id, user_id) ON DELETE CASCADE
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_interview_events_session_user ON interview_monitoring_events (session_id, user_id);"
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_interview_events_owner_insert
        BEFORE INSERT ON interview_monitoring_events
        FOR EACH ROW
        WHEN NOT EXISTS (
            SELECT 1 FROM interview_sessions WHERE id = NEW.session_id AND user_id = NEW.user_id
        )
        BEGIN
            SELECT RAISE(ABORT, 'FOREIGN KEY constraint failed: interview_monitoring_events ownership mismatch');
        END;
        """
    )


def _migration_v7_student_avatar(conn: sqlite3.Connection) -> None:
    """Add profile picture metadata columns to student_profiles."""
    existing_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(student_profiles);").fetchall()
    }
    if "avatar_filename" not in existing_cols:
        conn.execute("ALTER TABLE student_profiles ADD COLUMN avatar_filename TEXT NOT NULL DEFAULT '';")
    if "avatar_updated_at" not in existing_cols:
        conn.execute("ALTER TABLE student_profiles ADD COLUMN avatar_updated_at TEXT;")


def _migration_v8_hybrid_semantic_interviews(conn: sqlite3.Connection) -> None:
    """Extend interview_answers for hybrid coding formats, concept/code evaluations, transcript integrity, and reassessment history."""
    ans_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(interview_answers);").fetchall()
    }
    answer_additions = (
        ("answer_format", "TEXT NOT NULL DEFAULT 'voice_explanation'"),
        ("typed_answer", "TEXT NOT NULL DEFAULT ''"),
        ("submitted_code", "TEXT NOT NULL DEFAULT ''"),
        ("programming_language", "TEXT NOT NULL DEFAULT ''"),
        ("original_transcript", "TEXT NOT NULL DEFAULT ''"),
        ("technical_evaluation_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("code_evaluation_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("transcription_quality_flags_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("reassessment_history_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("scoring_rubric_version", "TEXT NOT NULL DEFAULT 'v3-semantic-hybrid'"),
    )
    for col_name, col_def in answer_additions:
        if col_name not in ans_cols:
            conn.execute(f"ALTER TABLE interview_answers ADD COLUMN {col_name} {col_def};")

    # Backfill original_transcript on historical rows without modifying transcripts or scores
    conn.execute(
        """
        UPDATE interview_answers
        SET original_transcript = CASE
            WHEN COALESCE(transcript_text, '') != '' THEN transcript_text
            ELSE user_answer
        END
        WHERE original_transcript = '' AND (COALESCE(transcript_text, '') != '' OR COALESCE(user_answer, '') != '');
        """
    )


def _migration_v9_private_document_rag(conn: sqlite3.Connection) -> None:
    """Add private RAG document metadata, persisted chunks, and multi-conversation tracking."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS rag_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            source_type TEXT NOT NULL CHECK (source_type IN ('resume', 'document', 'job_description')),
            resume_id INTEGER,
            original_filename TEXT NOT NULL,
            stored_filename TEXT NOT NULL DEFAULT '',
            file_type TEXT NOT NULL CHECK (file_type IN ('pdf', 'docx', 'txt')),
            file_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (file_size_bytes >= 0),
            content_hash TEXT NOT NULL DEFAULT '',
            doc_version INTEGER NOT NULL DEFAULT 1 CHECK (doc_version >= 1),
            status TEXT NOT NULL DEFAULT 'uploading' CHECK (
                status IN ('uploading', 'extracting', 'chunking', 'embedding', 'indexing', 'ready', 'failed')
            ),
            error_message TEXT NOT NULL DEFAULT '',
            extracted_text TEXT NOT NULL DEFAULT '',
            chunk_count INTEGER NOT NULL DEFAULT 0 CHECK (chunk_count >= 0),
            embedding_model TEXT NOT NULL DEFAULT '',
            chunk_size_chars INTEGER NOT NULL DEFAULT 0,
            chunk_overlap_chars INTEGER NOT NULL DEFAULT 0,
            chroma_collection TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            indexed_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
            FOREIGN KEY (resume_id) REFERENCES resumes (id) ON DELETE CASCADE
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rag_docs_user_id ON rag_documents (user_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rag_docs_user_resume ON rag_documents (user_id, resume_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rag_docs_user_hash ON rag_documents (user_id, content_hash);")
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_rag_docs_resume_owner_insert
        BEFORE INSERT ON rag_documents
        FOR EACH ROW
        WHEN NEW.resume_id IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM resumes WHERE id = NEW.resume_id AND user_id = NEW.user_id
            )
        BEGIN
            SELECT RAISE(ABORT, 'FOREIGN KEY constraint failed: rag_documents.resume_id ownership mismatch');
        END;
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_rag_docs_resume_owner_update
        BEFORE UPDATE OF resume_id, user_id ON rag_documents
        FOR EACH ROW
        WHEN NEW.resume_id IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM resumes WHERE id = NEW.resume_id AND user_id = NEW.user_id
            )
        BEGIN
            SELECT RAISE(ABORT, 'FOREIGN KEY constraint failed: rag_documents.resume_id ownership mismatch');
        END;
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS rag_document_chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            chunk_uid TEXT NOT NULL UNIQUE,
            chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
            section_name TEXT NOT NULL DEFAULT '',
            page_number INTEGER,
            content TEXT NOT NULL,
            embedding_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(embedding_json)),
            embedding_dim INTEGER NOT NULL DEFAULT 0,
            doc_version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            FOREIGN KEY (document_id) REFERENCES rag_documents (id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc_id ON rag_document_chunks (document_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rag_chunks_user_id ON rag_document_chunks (user_id);")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS assistant_conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL DEFAULT 'New Career Chat',
            mode TEXT NOT NULL DEFAULT 'general' CHECK (mode IN ('general', 'resume', 'documents', 'mentor')),
            selected_resume_id INTEGER,
            selected_document_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(selected_document_ids_json)),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
            FOREIGN KEY (selected_resume_id) REFERENCES resumes (id) ON DELETE SET NULL
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_assistant_conv_user ON assistant_conversations (user_id, updated_at);"
    )

    chat_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(chat_history);").fetchall()
    }
    if "conversation_id" not in chat_cols:
        conn.execute("ALTER TABLE chat_history ADD COLUMN conversation_id INTEGER;")
    if "mode" not in chat_cols:
        conn.execute("ALTER TABLE chat_history ADD COLUMN mode TEXT NOT NULL DEFAULT 'general';")
    if "retrieval_meta_json" not in chat_cols:
        conn.execute(
            "ALTER TABLE chat_history ADD COLUMN retrieval_meta_json TEXT NOT NULL DEFAULT '{}';"
        )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_chat_history_conv_id ON chat_history (conversation_id, user_id);"
    )


MIGRATIONS: Tuple[Tuple[int, str, Callable[[sqlite3.Connection], None]], ...] = (
    (1, "initial_vidyamitra_schema", _migration_v1_initial_schema),
    (2, "enforce_ownership_and_json_constraints", _migration_v2_ownership_and_json_constraints),
    (3, "auth_sessions_reset_and_rate_limits", _migration_v3_auth_and_sessions),
    (4, "extended_student_profile_fields", _migration_v4_extended_student_profile),
    (5, "consumed_widget_tokens_replay_guard", _migration_v5_consumed_widget_tokens),
    (6, "video_voice_interview_system", _migration_v6_video_voice_interviews),
    (7, "student_avatar_metadata", _migration_v7_student_avatar),
    (8, "hybrid_semantic_interviews", _migration_v8_hybrid_semantic_interviews),
    (9, "private_document_rag_and_conversations", _migration_v9_private_document_rag),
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
