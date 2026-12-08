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


def test_turso_sticky_routing_validation_null_cells_and_timeout(monkeypatch):
    import json as _json
    import httpx
    from app.config import get_settings
    from app.database.connection import (
        TursoHttpConnection,
        _decode_hrana_cell,
        db_transaction,
        get_db_connection,
    )
    from app.database.exceptions import DatabaseConnectionError

    # Null cell safety (both raw None and Hrana {"type": "null"})
    assert _decode_hrana_cell(None) is None
    assert _decode_hrana_cell({"type": "null"}) is None

    # Minimum 15s HTTP timeout enforced for Turso connections
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://vidyamitra-sin.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "secret_turso_tok_123")
    monkeypatch.setenv("DB_BUSY_TIMEOUT_MS", "5000")
    get_settings.cache_clear()

    seen_urls = []
    injected_base_url = {"val": "https://sin-node2.vidyamitra.turso.io"}

    def _sticky_handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert request.headers.get("authorization") == "Bearer secret_turso_tok_123"
        body = _json.loads(request.content.decode("utf-8"))
        reqs = body.get("requests") or []
        if reqs[0].get("type") == "close":
            return httpx.Response(200, json={"baton": None, "results": [{"type": "ok"}]})
        sql = (reqs[0].get("stmt") or {}).get("sql", "").upper()
        if sql.startswith("SELECT"):
            return httpx.Response(
                200,
                json={
                    "baton": "baton-sticky-1",
                    "results": [
                        {
                            "type": "ok",
                            "response": {
                                "type": "execute",
                                "result": {
                                    "cols": [{"name": "val"}],
                                    "rows": [[None]],
                                    "affected_row_count": 0,
                                },
                            },
                        }
                    ],
                },
            )
        resp_body = {
            "baton": "baton-sticky-1",
            "results": [{"type": "ok", "response": {"type": "execute", "result": {"cols": [], "rows": [], "affected_row_count": 0}}}],
        }
        if injected_base_url["val"] is not None:
            resp_body["base_url"] = injected_base_url["val"]
            injected_base_url["val"] = None
        return httpx.Response(200, json=resp_body)

    import app.database.connection as conn_mod

    # Check timeout wiring via real get_db_connection with mocked execute
    monkeypatch.setattr(TursoHttpConnection, "execute", lambda self, sql, params=(): None)
    real_like_conn = get_db_connection()
    try:
        assert real_like_conn._timeout_seconds >= 15.0
    finally:
        real_like_conn._baton = None
        real_like_conn.close()
        get_settings.cache_clear()

    monkeypatch.undo()
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://vidyamitra-sin.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "secret_turso_tok_123")
    get_settings.cache_clear()

    sticky_client = httpx.Client(transport=httpx.MockTransport(_sticky_handler))
    sticky_conn = TursoHttpConnection(
        database_url="libsql://vidyamitra-sin.turso.io",
        auth_token="secret_turso_tok_123",
        client=sticky_client,
    )
    monkeypatch.setattr(conn_mod, "get_db_connection", lambda db_path=None: sticky_conn)
    try:
        with db_transaction() as c:
            row = c.execute("SELECT NULL AS val;").fetchone()
            assert row["val"] is None
    finally:
        sticky_client.close()
        get_settings.cache_clear()

    assert seen_urls[0] == "https://vidyamitra-sin.turso.io/v2/pipeline"
    assert seen_urls[1] == "https://sin-node2.vidyamitra.turso.io/v2/pipeline"
    assert seen_urls[2] == "https://sin-node2.vidyamitra.turso.io/v2/pipeline"

    # Reject untrusted base_url destinations before any Bearer credential is forwarded
    for bad_base_url in (
        "http://sin-node2.turso.io",
        "https://evil.example.com",
        "https://turso.io.attacker.com",
        "https://user:pass@sin-node2.turso.io",
        "https://169.254.169.254",
    ):
        dispatched_hosts = []

        def _bad_redirect_handler(request: httpx.Request, target=bad_base_url) -> httpx.Response:
            dispatched_hosts.append(str(request.url))
            return httpx.Response(
                200,
                json={
                    "baton": "baton-bad",
                    "base_url": target,
                    "results": [{"type": "ok", "response": {"type": "execute", "result": {"cols": [], "rows": [], "affected_row_count": 0}}}],
                },
            )

        bad_client = httpx.Client(transport=httpx.MockTransport(_bad_redirect_handler))
        bad_conn = TursoHttpConnection(
            database_url="libsql://vidyamitra-sin.turso.io",
            auth_token="secret_turso_tok_123",
            client=bad_client,
        )
        try:
            with pytest.raises(DatabaseConnectionError, match="Untrusted Turso base_url"):
                bad_conn.execute("SELECT 1;")
            assert dispatched_hosts == ["https://vidyamitra-sin.turso.io/v2/pipeline"]
        finally:
            bad_conn._baton = None
            bad_conn.close()
            bad_client.close()


def test_turso_pipeline_batch_pooling_and_single_roundtrip_health(monkeypatch):
    """Verify Turso HTTP client pooling, batched pipeline + auto_close, and 1-RTT health checks."""
    import json as _json
    import httpx
    from app.config import get_settings
    from app.database.connection import (
        TursoHttpConnection,
        close_pooled_turso_clients,
        db_connection,
        execute_batch,
    )
    from app.database.repository import check_database_health

    # Pooled clients are reused across consecutive TursoHttpConnection instances
    close_pooled_turso_clients()
    c1 = TursoHttpConnection("libsql://pool-test.turso.io", "tok_pool", timeout_seconds=15.0)
    c2 = TursoHttpConnection("libsql://pool-test.turso.io", "tok_pool", timeout_seconds=15.0)
    assert c1._client is c2._client
    c1.close()
    c2.close()
    assert not c1._client.is_closed
    close_pooled_turso_clients()

    # Single-round-trip check_database_health via execute_batch(..., auto_close=True)
    http_posts = []

    def _health_batch_handler(request: httpx.Request) -> httpx.Response:
        payload = _json.loads(request.content.decode("utf-8"))
        reqs = payload.get("requests") or []
        http_posts.append(reqs)
        results = []
        for req in reqs:
            if req.get("type") == "close":
                results.append({"type": "ok"})
                continue
            sql = (req.get("stmt") or {}).get("sql", "").upper()
            if "SELECT 1 AS OK" in sql:
                res = {"cols": [{"name": "ok"}], "rows": [[{"type": "integer", "value": "1"}]], "affected_row_count": 0}
            elif "SQLITE_MASTER" in sql:
                from app.database.schema import REQUIRED_TABLES
                tbls = list(REQUIRED_TABLES) + ["schema_migrations"]
                res = {
                    "cols": [{"name": "name"}],
                    "rows": [[{"type": "text", "value": t}] for t in tbls],
                    "affected_row_count": 0,
                }
            else:
                res = {"cols": [{"name": "version"}], "rows": [[{"type": "integer", "value": "8"}]], "affected_row_count": 0}
            results.append({"type": "ok", "response": {"type": "execute", "result": res}})
        return httpx.Response(200, json={"baton": None, "results": results})

    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://health-batch.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "tok_health")
    get_settings.cache_clear()

    mock_client = httpx.Client(transport=httpx.MockTransport(_health_batch_handler))
    fake_conn = TursoHttpConnection("libsql://health-batch.turso.io", "tok_health", client=mock_client)
    import app.database.connection as conn_mod
    monkeypatch.setattr(conn_mod, "get_db_connection", lambda db_path=None: fake_conn)
    try:
        health = check_database_health()
        assert health["ready"] is True
        assert health["database"] == "turso_libsql"
        assert health["schema_version"] == 8
        assert len(http_posts) == 1
        assert [r.get("type") for r in http_posts[0]] == ["execute", "execute", "execute", "close"]
        assert fake_conn._baton is None
    finally:
        monkeypatch.undo()
        mock_client.close()
        get_settings.cache_clear()

    # Also verify execute_batch works cleanly over local sqlite3
    with db_connection(":memory:") as local_conn:
        c_one, c_two = execute_batch(local_conn, (("SELECT 7 AS n;", ()), ("SELECT 'ok' AS s;", ())), auto_close=True)
        assert c_one.fetchone()["n"] == 7
        assert c_two.fetchone()["s"] == "ok"


def test_turso_pipeline_and_migration_script_reject_untrusted_urls():
    """Verify both runtime connection.py and migrate_sqlite_to_turso.py block untrusted Turso URLs and base_url redirects."""
    import importlib.util
    from pathlib import Path
    import httpx
    from app.database.connection import TursoHttpConnection
    from app.database.exceptions import DatabaseConnectionError

    script_path = Path(__file__).resolve().parent.parent / "backend" / "scripts" / "migrate_sqlite_to_turso.py"
    spec = importlib.util.spec_from_file_location("migrate_sqlite_to_turso", script_path)
    migrate_mod = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(migrate_mod)

    untrusted_initial_urls = (
        "http://vidyamitra-sin.turso.io",
        "ws://vidyamitra-sin.turso.io",
        "https://evil.example.com",
        "libsql://turso.io.attacker.com",
        "https://user:pass@vidyamitra-sin.turso.io",
        "https://vidyamitra-sin.turso.io:8443",
        "https://vidyamitra-sin.turso.io?leak=1",
        "https://169.254.169.254/v2/pipeline",
    )
    for bad_url in untrusted_initial_urls:
        with pytest.raises(DatabaseConnectionError):
            TursoHttpConnection(bad_url, "secret_tok_never_sent")
        with pytest.raises(migrate_mod.MigrationError):
            migrate_mod.TursoPipelineSession(bad_url, "secret_tok_never_sent")

    # Migration script also blocks untrusted sticky base_url redirects before sending credentials again
    for bad_base_url in (
        "http://sin-node2.turso.io",
        "https://evil.example.com",
        "https://turso.io.attacker.com",
        "https://user:pass@sin-node2.turso.io",
        "https://169.254.169.254",
    ):
        dispatched = []

        def _redirect_handler(request: httpx.Request, target=bad_base_url) -> httpx.Response:
            dispatched.append(str(request.url))
            return httpx.Response(
                200,
                json={
                    "baton": "baton-mig",
                    "base_url": target,
                    "results": [{"type": "ok", "response": {"type": "execute", "result": {"cols": [], "rows": [], "affected_row_count": 0}}}],
                },
            )

        client = httpx.Client(transport=httpx.MockTransport(_redirect_handler))
        mig_sess = migrate_mod.TursoPipelineSession(
            database_url="libsql://vidyamitra-sin.turso.io",
            auth_token="secret_mig_tok",
            client=client,
        )
        try:
            with pytest.raises(migrate_mod.MigrationError, match="Untrusted Turso base_url"):
                mig_sess.execute("SELECT 1;")
            assert dispatched == ["https://vidyamitra-sin.turso.io/v2/pipeline"]
        finally:
            mig_sess._baton = None
            mig_sess.close()
            client.close()
