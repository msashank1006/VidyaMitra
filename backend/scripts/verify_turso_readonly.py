r"""
Standalone read-only Turso verification script for VidyaMitra.

Executes strictly SELECT and PRAGMA checks against the configured Turso database
without altering schema, records, sequences, or environment configuration.

Usage (PowerShell):
  $env:TURSO_DATABASE_URL = "libsql://vidyamitra-<your-org>.turso.io"
  $env:TURSO_AUTH_TOKEN   = "<your-turso-auth-token>"
  .\backend\venv\Scripts\python.exe .\backend\scripts\verify_turso_readonly.py
"""

from __future__ import annotations

import os
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.database.connection import db_connection, is_using_turso  # noqa: E402
from app.database.migrations import get_schema_version  # noqa: E402
from app.database.repository import check_database_health  # noqa: E402


def main() -> int:
    url = os.getenv("TURSO_DATABASE_URL", "").strip()
    token = os.getenv("TURSO_AUTH_TOKEN", "").strip()
    if not url or not token:
        print(
            "ERROR: TURSO_DATABASE_URL and TURSO_AUTH_TOKEN must be set in environment variables.",
            file=sys.stderr,
        )
        return 1

    get_settings.cache_clear()
    if not is_using_turso():
        print("ERROR: Settings did not resolve Turso connection mode.", file=sys.stderr)
        return 1

    health = check_database_health()
    schema_version = get_schema_version()

    with db_connection() as conn:
        migrations = [
            int(r["version"])
            for r in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version;"
            ).fetchall()
        ]
        tables = [
            str(r["name"])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
            ).fetchall()
        ]
        indexes = [
            str(r["name"])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL AND name NOT LIKE 'sqlite_autoindex%' ORDER BY name;"
            ).fetchall()
        ]
        triggers = [
            str(r["name"])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'trigger' ORDER BY name;"
            ).fetchall()
        ]
        sequences = [
            (str(r["name"]), int(r["seq"]))
            for r in conn.execute(
                "SELECT name, seq FROM sqlite_sequence ORDER BY name;"
            ).fetchall()
        ]
        fk_violations = len(conn.execute("PRAGMA foreign_key_check;").fetchall())
        table_counts = {}
        for tbl in tables:
            row = conn.execute(f'SELECT COUNT(*) AS cnt FROM "{tbl}";').fetchone()
            table_counts[tbl] = int(row["cnt"]) if row else 0

        user_summary = dict(
            conn.execute(
                """
                SELECT
                    COUNT(*) AS total_users,
                    SUM(CASE WHEN is_mobile_verified = 1 THEN 1 ELSE 0 END) AS verified_users,
                    SUM(CASE WHEN account_status = 'active' THEN 1 ELSE 0 END) AS active_users,
                    SUM(CASE WHEN length(password_hash) > 20 THEN 1 ELSE 0 END) AS users_with_hashed_password
                FROM users;
                """
            ).fetchone()
        )

    print("=== VidyaMitra Turso Read-Only Verification ===")
    print(f"Health Ready      : {health.get('ready')} (database={health.get('database')})")
    print(f"Schema Version    : {schema_version} (migrations={migrations})")
    print(f"Tables / Indexes  : {len(tables)} tables, {len(indexes)} explicit indexes, {len(triggers)} triggers")
    print(f"Triggers          : {triggers}")
    print(f"FK Violations     : {fk_violations}")
    print(f"User Integrity    : {user_summary}")
    print("Table Row Counts  :")
    for tbl, cnt in table_counts.items():
        print(f"  - {tbl:<28} {cnt}")
    print(f"SQLite Sequences  : {sequences}")

    ok = (
        bool(health.get("ready"))
        and health.get("database") == "turso_libsql"
        and schema_version == 8
        and len(tables) == 18
        and fk_violations == 0
    )
    if not ok:
        print("WARNING: One or more readiness assertions did not match expected state.", file=sys.stderr)
        return 2

    print("STATUS: READ-ONLY VERIFICATION PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
