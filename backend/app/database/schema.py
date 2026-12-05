"""SQLite DDL schema definitions for all 12 VidyaMitra application tables."""

REQUIRED_TABLES = (
    "users",
    "student_profiles",
    "resumes",
    "resume_analyses",
    "skills",
    "skill_gaps",
    "interview_sessions",
    "interview_answers",
    "career_plans",
    "learning_tasks",
    "chat_history",
    "otp_verifications",
)

MIGRATIONS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);
"""

CREATE_TABLES_SQL = (
    """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        full_name TEXT NOT NULL CHECK (length(trim(full_name)) >= 2),
        email TEXT NOT NULL UNIQUE COLLATE NOCASE,
        mobile_number TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL CHECK (length(password_hash) > 0),
        is_mobile_verified INTEGER NOT NULL DEFAULT 0 CHECK (is_mobile_verified IN (0, 1)),
        account_status TEXT NOT NULL DEFAULT 'pending' CHECK (account_status IN ('pending', 'active', 'suspended')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS student_profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL UNIQUE,
        education TEXT NOT NULL DEFAULT '',
        target_role TEXT NOT NULL DEFAULT '',
        career_interests TEXT NOT NULL DEFAULT '',
        available_hours_per_week INTEGER NOT NULL DEFAULT 0 CHECK (available_hours_per_week >= 0 AND available_hours_per_week <= 168),
        bio TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS resumes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        original_filename TEXT NOT NULL,
        stored_filename TEXT NOT NULL UNIQUE,
        file_type TEXT NOT NULL CHECK (file_type IN ('pdf', 'docx')),
        file_size_bytes INTEGER NOT NULL CHECK (file_size_bytes > 0),
        extracted_text TEXT NOT NULL DEFAULT '',
        is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        uploaded_at TEXT NOT NULL,
        UNIQUE (id, user_id),
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS resume_analyses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        resume_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        target_role TEXT NOT NULL DEFAULT '',
        overall_score INTEGER NOT NULL CHECK (overall_score >= 0 AND overall_score <= 100),
        report_json TEXT NOT NULL CHECK (json_valid(report_json)),
        model_used TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        FOREIGN KEY (resume_id, user_id) REFERENCES resumes (id, user_id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS skills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        resume_id INTEGER,
        skill_name TEXT NOT NULL,
        normalized_name TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'technical' CHECK (category IN ('technical', 'soft', 'domain', 'tool', 'other')),
        source TEXT NOT NULL DEFAULT 'resume' CHECK (source IN ('resume', 'profile', 'manual')),
        created_at TEXT NOT NULL,
        UNIQUE (user_id, normalized_name),
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
        FOREIGN KEY (resume_id) REFERENCES resumes (id) ON DELETE SET NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS skill_gaps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        target_role TEXT NOT NULL,
        matched_skills_json TEXT NOT NULL CHECK (json_valid(matched_skills_json)),
        missing_skills_json TEXT NOT NULL CHECK (json_valid(missing_skills_json)),
        uncertain_skills_json TEXT NOT NULL CHECK (json_valid(uncertain_skills_json)),
        recommendations_json TEXT NOT NULL CHECK (json_valid(recommendations_json)),
        model_used TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS interview_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        job_role TEXT NOT NULL,
        interview_type TEXT NOT NULL CHECK (interview_type IN ('technical', 'hr')),
        difficulty TEXT NOT NULL CHECK (difficulty IN ('beginner', 'intermediate', 'advanced')),
        status TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress', 'completed')),
        overall_score INTEGER CHECK (overall_score IS NULL OR (overall_score >= 0 AND overall_score <= 100)),
        created_at TEXT NOT NULL,
        completed_at TEXT,
        UNIQUE (id, user_id),
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS interview_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        question_number INTEGER NOT NULL CHECK (question_number >= 1),
        question_text TEXT NOT NULL,
        user_answer TEXT NOT NULL DEFAULT '',
        score INTEGER CHECK (score IS NULL OR (score >= 0 AND score <= 100)),
        evaluation_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(evaluation_json)),
        model_used TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        FOREIGN KEY (session_id, user_id) REFERENCES interview_sessions (id, user_id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS career_plans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        recommended_role TEXT NOT NULL,
        timeframe TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        roadmap_json TEXT NOT NULL CHECK (json_valid(roadmap_json)),
        model_used TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (id, user_id),
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS learning_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        plan_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        milestone_type TEXT NOT NULL DEFAULT 'weekly' CHECK (milestone_type IN ('weekly', 'monthly', 'project', 'placement')),
        milestone_order INTEGER NOT NULL DEFAULT 1 CHECK (milestone_order >= 1),
        is_completed INTEGER NOT NULL DEFAULT 0 CHECK (is_completed IN (0, 1)),
        completed_at TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (plan_id, user_id) REFERENCES career_plans (id, user_id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS chat_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
        message TEXT NOT NULL,
        citations_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(citations_json)),
        model_used TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS otp_verifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        mobile_number TEXT NOT NULL,
        purpose TEXT NOT NULL CHECK (purpose IN ('registration', 'password_reset', 'mobile_change')),
        otp_hash TEXT NOT NULL CHECK (length(otp_hash) > 0),
        expires_at TEXT NOT NULL,
        attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
        max_attempts INTEGER NOT NULL DEFAULT 5 CHECK (max_attempts >= 1),
        resend_count INTEGER NOT NULL DEFAULT 0 CHECK (resend_count >= 0),
        last_sent_at TEXT NOT NULL,
        is_consumed INTEGER NOT NULL DEFAULT 0 CHECK (is_consumed IN (0, 1)),
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    );
    """,
)

CREATE_TRIGGERS_SQL = (
    """
    CREATE TRIGGER IF NOT EXISTS trg_skills_owner_insert
    BEFORE INSERT ON skills
    FOR EACH ROW
    WHEN NEW.resume_id IS NOT NULL
        AND NOT EXISTS (
            SELECT 1 FROM resumes WHERE id = NEW.resume_id AND user_id = NEW.user_id
        )
    BEGIN
        SELECT RAISE(ABORT, 'FOREIGN KEY constraint failed: skills.resume_id must belong to skills.user_id');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_skills_owner_update
    BEFORE UPDATE OF resume_id, user_id ON skills
    FOR EACH ROW
    WHEN NEW.resume_id IS NOT NULL
        AND NOT EXISTS (
            SELECT 1 FROM resumes WHERE id = NEW.resume_id AND user_id = NEW.user_id
        )
    BEGIN
        SELECT RAISE(ABORT, 'FOREIGN KEY constraint failed: skills.resume_id must belong to skills.user_id');
    END;
    """,
)

CREATE_INDEXES_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_resumes_user_id ON resumes (user_id);",
    "CREATE INDEX IF NOT EXISTS idx_resume_analyses_user_id ON resume_analyses (user_id);",
    "CREATE INDEX IF NOT EXISTS idx_resume_analyses_resume_id ON resume_analyses (resume_id);",
    "CREATE INDEX IF NOT EXISTS idx_skills_user_id ON skills (user_id);",
    "CREATE INDEX IF NOT EXISTS idx_skill_gaps_user_id ON skill_gaps (user_id);",
    "CREATE INDEX IF NOT EXISTS idx_interview_sessions_user_id ON interview_sessions (user_id);",
    "CREATE INDEX IF NOT EXISTS idx_interview_answers_session_id ON interview_answers (session_id);",
    "CREATE INDEX IF NOT EXISTS idx_career_plans_user_id ON career_plans (user_id);",
    "CREATE INDEX IF NOT EXISTS idx_learning_tasks_plan_id ON learning_tasks (plan_id);",
    "CREATE INDEX IF NOT EXISTS idx_chat_history_user_id ON chat_history (user_id);",
    "CREATE INDEX IF NOT EXISTS idx_otp_mobile_purpose ON otp_verifications (mobile_number, purpose, is_consumed);",
)
