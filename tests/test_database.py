import sqlite3
import sys
from pathlib import Path
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.connection import db_connection, db_transaction, get_db_connection  # noqa: E402
from app.database.exceptions import (  # noqa: E402
    DatabaseIntegrityError,
    DatabaseLockError,
    DatabaseMigrationError,
    InvalidJSONDataError,
)
from app.database.migrations import get_schema_version, initialize_database  # noqa: E402
from app.database.repository import (  # noqa: E402
    check_database_health,
    create_career_plan,
    create_chat_message,
    create_interview_answer,
    create_interview_session,
    create_learning_task,
    create_otp_verification,
    create_resume,
    create_resume_analysis,
    create_skill,
    create_skill_gap,
    create_user,
    delete_user,
    get_resume_for_user,
    get_student_profile,
    get_user_by_email,
    get_user_by_id,
    get_user_chat_history,
    update_user_account_status,
    upsert_student_profile,
)
from app.database.schema import REQUIRED_TABLES  # noqa: E402


# --- A. Database Initialization ---


def test_initialize_creates_file_and_all_12_tables(tmp_path):
    db_file = tmp_path / "test_init.db"
    version = initialize_database(str(db_file))

    assert db_file.exists()
    assert version == 8
    assert get_schema_version(str(db_file)) == 8

    health = check_database_health(str(db_file))
    assert health["ready"] is True
    assert health["schema_version"] == 8
    assert health["missing_tables"] == []

    with db_connection(str(db_file)) as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table';"
        ).fetchall()
        table_names = {r["name"] for r in rows}
        for table in REQUIRED_TABLES:
            assert table in table_names
        assert "schema_migrations" in table_names


def test_repeatable_initialization_preserves_existing_records(tmp_path):
    db_file = tmp_path / "test_repeat.db"
    initialize_database(str(db_file))
    user_id = create_user(
        full_name="Asha Sharma",
        email="Asha@Example.com",
        mobile_number="+919876543210",
        password_hash="argon2id$hashed_secret",
        db_path=str(db_file),
    )

    # Re-run initialization repeatedly
    assert initialize_database(str(db_file)) == 8
    assert initialize_database(str(db_file)) == 8

    user = get_user_by_id(user_id, db_path=str(db_file))
    assert user is not None
    assert user["email"] == "asha@example.com"


def test_pragmas_foreign_keys_and_wal_enabled(tmp_path):
    db_file = tmp_path / "test_pragmas.db"
    initialize_database(str(db_file))

    with db_connection(str(db_file)) as conn:
        fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        jm = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert fk == 1
        assert jm.lower() == "wal"


# --- B. SQL Operations (CRUD, Parameterized, Duplicate & Invalid Input) ---


def test_crud_operations_across_core_tables(tmp_path):
    db_file = str(tmp_path / "test_crud.db")
    initialize_database(db_file)

    # INSERT
    uid = create_user("Rahul Verma", "rahul@example.com", "+919000000001", "hash123", db_path=db_file)
    pid = upsert_student_profile(uid, education="B.Tech CSE", target_role="Backend Developer", available_hours_per_week=12, db_path=db_file)
    rid = create_resume(uid, "resume.pdf", "stored_1.pdf", "pdf", 20480, "Python FastAPI SQL", db_path=db_file)
    aid = create_resume_analysis(rid, uid, "Backend Developer", 82, {"overall_score": 82, "strengths": ["Python"]}, "llama-3", db_path=db_file)
    sid = create_skill(uid, "Python", "technical", "resume", rid, db_path=db_file)
    gid = create_skill_gap(uid, "Backend Developer", ["Python"], ["Docker"], [], {"priority": ["Docker"]}, "llama-3", db_path=db_file)
    isid = create_interview_session(uid, "Backend Developer", "technical", "intermediate", db_path=db_file)
    iaid = create_interview_answer(isid, uid, 1, "What is REST?", "Representational State Transfer", 85, {"score": 85}, "llama-3", db_path=db_file)
    cpid = create_career_plan(uid, "Backend Developer", {"weeks": 4}, "1 month", "Strong Python base", "llama-3", db_path=db_file)
    ltid = create_learning_task(cpid, uid, "Build FastAPI CRUD API", "Practice SQLite", "weekly", 1, db_path=db_file)
    cmid = create_chat_message(uid, "user", "How do I improve my resume?", [], "", db_path=db_file)
    oid = create_otp_verification("+919000000001", "registration", "sha256_otp_digest", "2099-01-01T00:00:00+00:00", user_id=uid, db_path=db_file)

    assert all(x > 0 for x in (uid, pid, rid, aid, sid, gid, isid, iaid, cpid, ltid, cmid, oid))

    # SELECT & UPDATE
    assert get_student_profile(uid, db_path=db_file)["target_role"] == "Backend Developer"
    assert update_user_account_status(uid, "active", is_mobile_verified=1, db_path=db_file) is True
    assert get_user_by_email("RAHUL@example.com", db_path=db_file)["account_status"] == "active"
    assert len(get_user_chat_history(uid, db_path=db_file)) == 1

    # DELETE
    assert delete_user(uid, db_path=db_file) is True
    assert get_user_by_id(uid, db_path=db_file) is None


def test_duplicate_email_and_invalid_json_rejected(tmp_path):
    db_file = str(tmp_path / "test_dup.db")
    initialize_database(db_file)

    uid = create_user("User One", "dup@example.com", "+919000000002", "hash1", db_path=db_file)

    with pytest.raises(DatabaseIntegrityError):
        create_user("User Two", "DUP@example.com", "+919000000003", "hash2", db_path=db_file)

    rid = create_resume(uid, "cv.pdf", "cv_1.pdf", "pdf", 1024, db_path=db_file)
    with pytest.raises(InvalidJSONDataError):
        create_resume_analysis(rid, uid, "Role", 70, "{invalid-json", db_path=db_file)


# --- C. Data Integrity & Ownership ---


def test_foreign_key_enforcement_and_cascade_delete(tmp_path):
    db_file = str(tmp_path / "test_fk.db")
    initialize_database(db_file)

    # Invalid foreign key must be rejected
    with pytest.raises(DatabaseIntegrityError):
        upsert_student_profile(user_id=99999, education="B.Sc", db_path=db_file)

    # Check constraint violation (invalid score > 100)
    uid = create_user("Owner", "owner@example.com", "+919000000004", "hash", db_path=db_file)
    rid = create_resume(uid, "r.docx", "r_1.docx", "docx", 512, db_path=db_file)
    with pytest.raises(DatabaseIntegrityError):
        create_resume_analysis(rid, uid, "Role", 150, {"score": 150}, db_path=db_file)

    # Cross-user isolation: another user cannot fetch owner's resume
    other_uid = create_user("Other", "other@example.com", "+919000000005", "hash", db_path=db_file)
    assert get_resume_for_user(rid, other_uid, db_path=db_file) is None
    assert get_resume_for_user(rid, uid, db_path=db_file) is not None

    # Cascade delete removes child profile & resumes
    upsert_student_profile(uid, education="M.Tech", db_path=db_file)
    delete_user(uid, db_path=db_file)
    assert get_student_profile(uid, db_path=db_file) is None
    assert get_resume_for_user(rid, uid, db_path=db_file) is None


# --- D. Transaction Handling & Locking ---


def test_transaction_rollback_on_failure_and_connection_cleanup(tmp_path):
    db_file = str(tmp_path / "test_tx.db")
    initialize_database(db_file)

    with pytest.raises(RuntimeError):
        with db_transaction(db_file) as conn:
            conn.execute(
                """
                INSERT INTO users (
                    full_name, email, mobile_number, password_hash,
                    is_mobile_verified, account_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 0, 'pending', '2026-01-01', '2026-01-01');
                """,
                ("Atomic User", "atomic@example.com", "+919000000006", "hash"),
            )
            raise RuntimeError("Simulated mid-transaction failure")

    assert get_user_by_email("atomic@example.com", db_path=db_file) is None


def test_database_locking_raises_lock_error_when_busy(tmp_path):
    db_file = str(tmp_path / "test_lock.db")
    initialize_database(db_file)

    locker = sqlite3.connect(db_file, isolation_level=None, timeout=0.1)
    try:
        locker.execute("BEGIN EXCLUSIVE;")
        conn = sqlite3.connect(db_file, isolation_level=None, timeout=0.05)
        conn.execute("PRAGMA busy_timeout = 50;")
        with pytest.raises(DatabaseLockError):
            try:
                conn.execute("BEGIN IMMEDIATE;")
            except sqlite3.Error as exc:
                from app.database.exceptions import map_sqlite_error
                raise map_sqlite_error(exc) from exc
        conn.close()
    finally:
        locker.rollback()
        locker.close()


# --- E. Security ---


def test_sql_injection_prevented_and_no_plaintext_secret_columns(tmp_path):
    db_file = str(tmp_path / "test_sec.db")
    initialize_database(db_file)

    create_user("Safe User", "safe@example.com", "+919000000007", "hashed_pw", db_path=db_file)

    # SQL injection attempt treated strictly as literal string
    injected = get_user_by_email("safe@example.com' OR '1'='1", db_path=db_file)
    assert injected is None

    with db_connection(db_file) as conn:
        user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users);").fetchall()}
        otp_cols = {r["name"] for r in conn.execute("PRAGMA table_info(otp_verifications);").fetchall()}
        assert "password" not in user_cols
        assert "password_hash" in user_cols
        assert "otp" not in otp_cols
        assert "otp_hash" in otp_cols


# --- F. Persistence Across Reconnects ---


def test_persistence_across_connection_reopen(tmp_path):
    db_file = str(tmp_path / "test_persist.db")
    initialize_database(db_file)

    uid = create_user("Persist User", "persist@example.com", "+919000000008", "hash_p", db_path=db_file)
    upsert_student_profile(uid, education="MCA", target_role="AI Engineer", available_hours_per_week=15, db_path=db_file)

    # Re-initialize and open fresh connection
    initialize_database(db_file)
    user = get_user_by_id(uid, db_path=db_file)
    profile = get_student_profile(uid, db_path=db_file)

    assert user is not None
    assert user["full_name"] == "Persist User"
    assert profile is not None
    assert profile["target_role"] == "AI Engineer"


def test_invalid_database_path_raises_migration_error():
    with pytest.raises(DatabaseMigrationError):
        initialize_database("   ")


def test_cross_user_parent_references_rejected_and_set_null_preserved(tmp_path):
    db_file = str(tmp_path / "test_cross_owner.db")
    initialize_database(db_file)

    user_a = create_user("User A", "a@example.com", "+919000000101", "hash_a", db_path=db_file)
    user_b = create_user("User B", "b@example.com", "+919000000102", "hash_b", db_path=db_file)

    resume_a = create_resume(user_a, "a.pdf", "stored_a.pdf", "pdf", 1024, db_path=db_file)
    session_a = create_interview_session(user_a, "Backend Dev", "technical", "intermediate", db_path=db_file)
    plan_a = create_career_plan(user_a, "Backend Dev", {"weeks": 4}, db_path=db_file)

    # User B must NOT be able to reference User A's resume, session, or plan
    with pytest.raises(DatabaseIntegrityError):
        create_resume_analysis(resume_a, user_b, "Backend Dev", 80, {"score": 80}, db_path=db_file)

    with pytest.raises(DatabaseIntegrityError):
        create_skill(user_b, "Python", "technical", "resume", resume_id=resume_a, db_path=db_file)

    with pytest.raises(DatabaseIntegrityError):
        create_interview_answer(session_a, user_b, 1, "Q1", "A1", 75, {"score": 75}, db_path=db_file)

    with pytest.raises(DatabaseIntegrityError):
        create_learning_task(plan_a, user_b, "Task", "Desc", "weekly", 1, db_path=db_file)

    # Valid skill linked to User A's resume must survive resume deletion via ON DELETE SET NULL
    skill_a = create_skill(user_a, "FastAPI", "technical", "resume", resume_id=resume_a, db_path=db_file)
    with db_transaction(db_file) as conn:
        conn.execute("DELETE FROM resumes WHERE id = ? AND user_id = ?;", (resume_a, user_a))

    with db_connection(db_file) as conn:
        row = conn.execute("SELECT user_id, resume_id FROM skills WHERE id = ?;", (skill_a,)).fetchone()
        assert row is not None
        assert row["user_id"] == user_a
        assert row["resume_id"] is None


def test_failed_migration_rolls_back_atomically(tmp_path, monkeypatch):
    import app.database.migrations as migrations_mod

    db_file = str(tmp_path / "test_mig_fail.db")
    initialize_database(db_file)
    uid = create_user("Keep User", "keep@example.com", "+919000000103", "hash_keep", db_path=db_file)

    def _failing_v99(conn):
        conn.execute("CREATE TABLE should_not_exist (id INTEGER PRIMARY KEY);")
        raise RuntimeError("Simulated migration crash")

    patched = migrations_mod.MIGRATIONS + ((99, "failing_migration", _failing_v99),)
    monkeypatch.setattr(migrations_mod, "MIGRATIONS", patched)

    with pytest.raises(DatabaseMigrationError):
        migrations_mod.initialize_database(db_file)

    # Verify rollback: partial table gone, schema version unchanged, existing data intact
    assert get_schema_version(db_file) == 8
    assert get_user_by_id(uid, db_path=db_file)["email"] == "keep@example.com"
    with db_connection(db_file) as conn:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'should_not_exist';"
        ).fetchone()
        assert exists is None


def test_json_validation_app_and_db_level(tmp_path):
    db_file = str(tmp_path / "test_json.db")
    initialize_database(db_file)

    uid = create_user("JSON User", "json@example.com", "+919000000104", "hash_j", db_path=db_file)
    rid = create_resume(uid, "j.pdf", "stored_j.pdf", "pdf", 1024, db_path=db_file)

    # App-level rejects scalar/null
    with pytest.raises(InvalidJSONDataError):
        create_resume_analysis(rid, uid, "Role", 50, "123", db_path=db_file)
    with pytest.raises(InvalidJSONDataError):
        create_resume_analysis(rid, uid, "Role", 50, None, db_path=db_file)

    # DB-level CHECK (json_valid(...)) rejects raw malformed JSON
    with pytest.raises(DatabaseIntegrityError):
        with db_transaction(db_file) as conn:
            conn.execute(
                """
                INSERT INTO resume_analyses (
                    resume_id, user_id, target_role, overall_score,
                    report_json, model_used, created_at
                ) VALUES (?, ?, 'Role', 50, '{bad_json', '', '2026-01-01');
                """,
                (rid, uid),
            )


def test_turso_http_connection_crud_transactions_and_integrity_error(monkeypatch):
    import json as _json
    import httpx
    from app.config import get_settings
    from app.database.connection import TursoHttpConnection, db_transaction, is_using_turso

    captured_requests = []
    fail_constraint = {"active": False}

    def _handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://vidyamitra-test.turso.io/v2/pipeline"
        assert request.headers.get("authorization") == "Bearer test_turso_token_123"
        body = _json.loads(request.content.decode("utf-8"))
        captured_requests.append(body)

        reqs = body.get("requests") or []
        first_sql = (reqs[0].get("stmt") or {}).get("sql", "").upper()
        if reqs[0].get("type") == "close":
            return httpx.Response(200, json={"baton": None, "results": [{"type": "ok"}]})
        if fail_constraint["active"] and first_sql.startswith("INSERT"):
            return httpx.Response(
                200,
                json={
                    "baton": "baton-1",
                    "results": [
                        {
                            "type": "error",
                            "error": {"message": "UNIQUE constraint failed: users.email"},
                        }
                    ],
                },
            )
        if first_sql.startswith("SELECT"):
            return httpx.Response(
                200,
                json={
                    "baton": "baton-1",
                    "results": [
                        {
                            "type": "ok",
                            "response": {
                                "type": "execute",
                                "result": {
                                    "cols": [{"name": "id"}, {"name": "email"}],
                                    "rows": [
                                        [
                                            {"type": "integer", "value": "7"},
                                            {"type": "text", "value": "turso@example.com"},
                                        ]
                                    ],
                                    "affected_row_count": 0,
                                },
                            },
                        }
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "baton": "baton-1",
                "results": [
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {
                                "cols": [],
                                "rows": [],
                                "affected_row_count": 1,
                                "last_insert_rowid": "7",
                            },
                        },
                    }
                ],
            },
        )

    mock_client = httpx.Client(transport=httpx.MockTransport(_handler))
    conn = TursoHttpConnection(
        database_url="libsql://vidyamitra-test.turso.io",
        auth_token="test_turso_token_123",
        client=mock_client,
    )
    try:
        # PRAGMA WAL/busy_timeout are handled cleanly as local no-ops
        conn.execute("PRAGMA journal_mode = WAL;")
        cur = conn.execute(
            "INSERT INTO users (email, is_active) VALUES (?, ?);",
            ("turso@example.com", True),
        )
        assert cur.lastrowid == 7
        assert cur.rowcount == 1

        row = conn.execute("SELECT id, email FROM users WHERE id = ?;", (7,)).fetchone()
        assert row["id"] == 7
        assert row[1] == "turso@example.com"
        assert dict(row) == {"id": 7, "email": "turso@example.com"}

        # Ensure db_transaction uses commit & rollback cleanly over Turso
        monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://vidyamitra-test.turso.io")
        monkeypatch.setenv("TURSO_AUTH_TOKEN", "test_turso_token_123")
        get_settings.cache_clear()
        assert is_using_turso() is True
    finally:
        conn.close()
        mock_client.close()
        get_settings.cache_clear()

    # Rollback + DatabaseIntegrityError mapping inside db_transaction
    tx_client = httpx.Client(transport=httpx.MockTransport(_handler))
    tx_conn = TursoHttpConnection(
        database_url="libsql://vidyamitra-test.turso.io",
        auth_token="test_turso_token_123",
        client=tx_client,
    )
    import app.database.connection as conn_mod

    monkeypatch.setattr(conn_mod, "get_db_connection", lambda db_path=None: tx_conn)
    fail_constraint["active"] = True
    try:
        with pytest.raises(DatabaseIntegrityError):
            with db_transaction() as c:
                c.execute("INSERT INTO users (email) VALUES (?);", ("dup@example.com",))
    finally:
        tx_client.close()

    sql_sequence = [
        (r["requests"][0].get("stmt") or {}).get("sql", "")
        for r in captured_requests
        if r.get("requests") and r["requests"][0].get("type") == "execute"
    ]
    assert "BEGIN IMMEDIATE" in sql_sequence
    assert "ROLLBACK" in sql_sequence
