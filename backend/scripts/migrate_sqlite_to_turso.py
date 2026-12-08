r"""
One-time, standalone SQLite-to-Turso (libSQL) migration utility for VidyaMitra.

Safely migrates schema, records, primary keys, password hashes, indexes, triggers,
foreign key constraints, schema_migrations, and sqlite_sequence from a local
SQLite backup (opened strictly read-only) to an empty Turso database via Hrana v2.

Usage (PowerShell):
  $env:TURSO_DATABASE_URL = "libsql://vidyamitra-<org>.turso.io"
  $env:TURSO_AUTH_TOKEN   = "<token>"
  .\backend\venv\Scripts\python.exe .\backend\scripts\migrate_sqlite_to_turso.py --dry-run
  .\backend\venv\Scripts\python.exe .\backend\scripts\migrate_sqlite_to_turso.py
"""

from __future__ import annotations

import argparse
import base64
from collections import defaultdict, deque
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse
import httpx

DEFAULT_SOURCE_DB = r"C:\ai\VidyaMitra-backup\vidyamitra-backup.db"

# Ephemeral authentication state excluded by default for security:
# - auth_sessions: active/revoked refresh token hashes
# - password_reset_tokens: temporary password-reset secrets
# - otp_verifications: temporary OTP HMAC digests & challenge IDs
# - auth_rate_limits: temporary login/OTP throttling counters
EPHEMERAL_AUTH_TABLES = frozenset(
    {
        "auth_sessions",
        "password_reset_tokens",
        "otp_verifications",
        "auth_rate_limits",
    }
)


class MigrationError(RuntimeError):
    """Raised when pre-flight checks, Turso HTTP calls, or verification fail."""


def _strip_quotes(value: str) -> str:
    cleaned = (value or "").strip()
    if len(cleaned) >= 2 and (
        (cleaned[0] == '"' and cleaned[-1] == '"')
        or (cleaned[0] == "'" and cleaned[-1] == "'")
    ):
        return cleaned[1:-1].strip()
    return cleaned


def _is_trusted_turso_host(host: str) -> bool:
    return bool(host == "turso.io" or host.endswith(".turso.io"))


def _is_local_dev_host(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1")


def normalize_turso_pipeline_url(raw_url: str) -> str:
    cleaned = _strip_quotes(raw_url).rstrip("/")
    if cleaned.startswith("libsql://"):
        cleaned = "https://" + cleaned[len("libsql://") :]
    elif cleaned.startswith("wss://"):
        cleaned = "https://" + cleaned[len("wss://") :]
    elif cleaned.startswith("ws://"):
        cleaned = "http://" + cleaned[len("ws://") :]

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme not in ("https", "http") or not host:
        raise MigrationError("TURSO_DATABASE_URL must start with libsql:// or https://.")
    if parsed.username is not None or parsed.password is not None:
        raise MigrationError("TURSO_DATABASE_URL cannot contain embedded credentials.")
    if parsed.query or parsed.fragment:
        raise MigrationError("TURSO_DATABASE_URL cannot contain query strings or fragments.")

    if _is_local_dev_host(host):
        pass
    elif _is_trusted_turso_host(host):
        if scheme != "https" or parsed.port not in (None, 443):
            raise MigrationError("Untrusted Turso database URL scheme or port.")
    else:
        raise MigrationError("Untrusted Turso database host.")

    path = (parsed.path or "").rstrip("/")
    if not path.endswith("/v2/pipeline"):
        path = f"{path}/v2/pipeline"
    return f"{scheme}://{parsed.netloc}{path}"


def validate_sticky_base_url(raw_base_url: str, initial_pipeline_url: str) -> str:
    """Validate Turso sticky-routing base_url before forwarding Bearer credentials."""
    cleaned = (raw_base_url or "").strip().rstrip("/")
    parsed = urlparse(cleaned)
    init = urlparse(initial_pipeline_url)

    cand_scheme = (parsed.scheme or "").lower()
    init_scheme = (init.scheme or "").lower()
    if cand_scheme != "https" and not (init_scheme == "http" and cand_scheme == "http"):
        raise MigrationError("Untrusted Turso base_url scheme.")
    if parsed.username is not None or parsed.password is not None:
        raise MigrationError("Untrusted Turso base_url credentials.")
    if parsed.query or parsed.fragment:
        raise MigrationError("Untrusted Turso base_url format.")

    cand_host = (parsed.hostname or "").lower()
    init_host = (init.hostname or "").lower()
    if not cand_host:
        raise MigrationError("Untrusted Turso base_url host.")

    if _is_trusted_turso_host(init_host):
        if not cand_host.endswith(".turso.io"):
            raise MigrationError("Untrusted Turso base_url routing domain.")
        if cand_scheme == "https" and parsed.port not in (None, 443):
            raise MigrationError("Untrusted Turso base_url port.")
    else:
        if cand_host != init_host or parsed.port != init.port:
            raise MigrationError("Untrusted Turso base_url routing host.")

    path = (parsed.path or "").rstrip("/")
    if not path.endswith("/v2/pipeline"):
        path = f"{path}/v2/pipeline"
    return f"{cand_scheme}://{parsed.netloc}{path}"


def encode_hrana_arg(val: Any) -> Dict[str, Any]:
    if val is None:
        return {"type": "null"}
    if isinstance(val, bool):
        return {"type": "integer", "value": "1" if val else "0"}
    if isinstance(val, int):
        return {"type": "integer", "value": str(val)}
    if isinstance(val, float):
        return {"type": "float", "value": val}
    if isinstance(val, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(val)).decode("ascii")}
    return {"type": "text", "value": str(val)}


def decode_hrana_cell(cell: Optional[Dict[str, Any]]) -> Any:
    if cell is None:
        return None
    ctype = cell.get("type")
    if ctype == "null":
        return None
    if ctype == "integer":
        return int(cell["value"])
    if ctype == "float":
        return float(cell["value"])
    if ctype == "blob":
        return base64.b64decode(cell.get("base64", ""))
    return cell.get("value")


class TursoPipelineSession:
    """Transactional Hrana v2 HTTP client supporting batched execution and base_url routing."""

    def __init__(
        self,
        database_url: str,
        auth_token: str,
        timeout_seconds: float = 30.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        token = _strip_quotes(auth_token)
        if not token:
            raise MigrationError("TURSO_AUTH_TOKEN is missing or empty.")
        self._initial_pipeline_url = normalize_turso_pipeline_url(database_url)
        self._pipeline_url = self._initial_pipeline_url
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._baton: Optional[str] = None
        self._in_tx = False

    def post_requests(self, requests: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        payload: Dict[str, Any] = {"requests": requests}
        if self._baton:
            payload["baton"] = self._baton

        try:
            resp = self._client.post(self._pipeline_url, headers=self._headers, json=payload)
        except httpx.HTTPError as exc:
            raise MigrationError(
                f"Network failure while communicating with Turso ({type(exc).__name__})."
            ) from exc

        if resp.status_code == 401 or resp.status_code == 403:
            raise MigrationError(
                f"Turso authentication failed (HTTP {resp.status_code}). Check TURSO_AUTH_TOKEN."
            )
        if resp.status_code >= 400:
            raise MigrationError(f"Turso gateway returned HTTP {resp.status_code}.")

        try:
            data = resp.json()
        except ValueError as exc:
            raise MigrationError("Turso returned a non-JSON response.") from exc

        if "baton" in data:
            self._baton = data["baton"]
        if data.get("base_url"):
            self._pipeline_url = validate_sticky_base_url(
                str(data["base_url"]), self._initial_pipeline_url
            )

        results = data.get("results") or []
        for idx, item in enumerate(results):
            if item.get("type") == "error":
                err_msg = str((item.get("error") or {}).get("message") or "Unknown SQL error")
                raise MigrationError(f"Turso SQL execution failed (step {idx}): {err_msg}")
        return results

    def execute(self, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        stmt: Dict[str, Any] = {"sql": sql}
        if params:
            stmt["args"] = [encode_hrana_arg(p) for p in params]
        results = self.post_requests([{"type": "execute", "stmt": stmt}])
        return self._extract_rows(results[0])

    def execute_batch(self, stmts: List[Tuple[str, Sequence[Any]]]) -> None:
        if not stmts:
            return
        reqs: List[Dict[str, Any]] = []
        for sql, params in stmts:
            stmt: Dict[str, Any] = {"sql": sql}
            if params:
                stmt["args"] = [encode_hrana_arg(p) for p in params]
            reqs.append({"type": "execute", "stmt": stmt})
        self.post_requests(reqs)

    @staticmethod
    def _extract_rows(result_item: Dict[str, Any]) -> List[Dict[str, Any]]:
        exec_res = (result_item.get("response") or {}).get("result") or {}
        cols = [str(c.get("name") or f"col_{i}") for i, c in enumerate(exec_res.get("cols") or [])]
        rows: List[Dict[str, Any]] = []
        for raw_row in exec_res.get("rows") or []:
            decoded = [decode_hrana_cell(c) for c in raw_row]
            rows.append(dict(zip(cols, decoded)))
        return rows

    def begin_immediate(self) -> None:
        self.execute("PRAGMA foreign_keys = ON;")
        self.execute("BEGIN IMMEDIATE;")
        self._in_tx = True

    def commit(self) -> None:
        if self._in_tx:
            self.execute("COMMIT;")
            self._in_tx = False

    def rollback(self) -> None:
        if self._in_tx:
            try:
                self.execute("ROLLBACK;")
            finally:
                self._in_tx = False

    def close(self) -> None:
        try:
            if self._baton:
                try:
                    self.post_requests([{"type": "close"}])
                except Exception:
                    pass
                self._baton = None
        finally:
            if self._owns_client:
                self._client.close()


def quote_ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def open_source_readonly(source_path: Path) -> sqlite3.Connection:
    resolved = source_path.resolve()
    if not resolved.is_file():
        raise MigrationError(f"Source SQLite database not found: {resolved}")
    uri = f"{resolved.as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON;")
    return conn


def compute_table_order(conn: sqlite3.Connection, table_names: List[str]) -> List[str]:
    """Topologically sort tables so parent tables precede child tables with FKs."""
    name_set = set(table_names)
    deps: Dict[str, set[str]] = {t: set() for t in table_names}
    children: Dict[str, List[str]] = defaultdict(list)

    for tbl in table_names:
        for fk in conn.execute(f"PRAGMA foreign_key_list({quote_ident(tbl)});").fetchall():
            parent = fk["table"]
            if parent in name_set and parent != tbl:
                if tbl not in children[parent]:
                    children[parent].append(tbl)
                deps[tbl].add(parent)

    indegree = {t: len(deps[t]) for t in table_names}
    queue = deque(sorted(t for t, deg in indegree.items() if deg == 0))
    ordered: List[str] = []

    while queue:
        cur = queue.popleft()
        ordered.append(cur)
        for child in sorted(children[cur]):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)

    # Append any remaining cycle tables deterministically
    for t in sorted(table_names):
        if t not in ordered:
            ordered.append(t)
    return ordered


def inspect_source_database(conn: sqlite3.Connection, include_ephemeral_auth: bool) -> Dict[str, Any]:
    fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
    if fk_errors:
        raise MigrationError(
            f"Source database failed PRAGMA foreign_key_check ({len(fk_errors)} violation(s))."
        )

    raw_tables = conn.execute(
        """
        SELECT name, sql FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND sql IS NOT NULL
        ORDER BY name;
        """
    ).fetchall()
    table_sql = {r["name"]: r["sql"] for r in raw_tables}
    ordered_tables = compute_table_order(conn, list(table_sql.keys()))

    indexes = [
        {"name": r["name"], "tbl_name": r["tbl_name"], "sql": r["sql"]}
        for r in conn.execute(
            """
            SELECT name, tbl_name, sql FROM sqlite_master
            WHERE type = 'index' AND sql IS NOT NULL AND name NOT LIKE 'sqlite_autoindex%'
            ORDER BY name;
            """
        ).fetchall()
    ]
    triggers = [
        {"name": r["name"], "tbl_name": r["tbl_name"], "sql": r["sql"]}
        for r in conn.execute(
            """
            SELECT name, tbl_name, sql FROM sqlite_master
            WHERE type = 'trigger' AND sql IS NOT NULL
            ORDER BY name;
            """
        ).fetchall()
    ]

    seq_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence';"
    ).fetchone()
    sequences = (
        [
            {"name": r["name"], "seq": int(r["seq"])}
            for r in conn.execute("SELECT name, seq FROM sqlite_sequence ORDER BY name;").fetchall()
        ]
        if seq_exists
        else []
    )

    table_plans: List[Dict[str, Any]] = []
    for tbl in ordered_tables:
        q_tbl = quote_ident(tbl)
        cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({q_tbl});").fetchall()]
        row_count = int(conn.execute(f"SELECT COUNT(*) FROM {q_tbl};").fetchone()[0])
        is_ephemeral = tbl in EPHEMERAL_AUTH_TABLES
        migrate_rows = include_ephemeral_auth or not is_ephemeral
        rows = (
            [tuple(r[c] for c in cols) for r in conn.execute(f"SELECT * FROM {q_tbl};").fetchall()]
            if migrate_rows and row_count > 0
            else []
        )
        table_plans.append(
            {
                "name": tbl,
                "ddl": table_sql[tbl],
                "columns": cols,
                "source_count": row_count,
                "migrate_rows": migrate_rows,
                "skipped_ephemeral": not migrate_rows,
                "rows": rows,
            }
        )

    return {
        "tables": table_plans,
        "indexes": indexes,
        "triggers": triggers,
        "sequences": sequences,
    }


def check_target_is_empty(turso: TursoPipelineSession) -> None:
    existing = turso.execute(
        """
        SELECT name, type FROM sqlite_master
        WHERE type IN ('table', 'view', 'trigger') AND name NOT LIKE 'sqlite_%'
        ORDER BY type, name;
        """
    )
    if existing:
        names = ", ".join(f"{r['type']}:{r['name']}" for r in existing[:10])
        suffix = f" (+{len(existing) - 10} more)" if len(existing) > 10 else ""
        raise MigrationError(
            f"Target Turso database is NOT empty ({len(existing)} object(s) found: {names}{suffix}). Aborting safely."
        )


def verify_migrated_database(
    turso: TursoPipelineSession, plan: Dict[str, Any]
) -> Tuple[bool, List[str]]:
    issues: List[str] = []

    fk_rows = turso.execute("PRAGMA foreign_key_check;")
    if fk_rows:
        issues.append(f"Target PRAGMA foreign_key_check reported {len(fk_rows)} violation(s).")

    target_objs = turso.execute(
        """
        SELECT type, name FROM sqlite_master
        WHERE type IN ('table', 'index', 'trigger')
          AND name NOT LIKE 'sqlite_%'
          AND sql IS NOT NULL
        ORDER BY type, name;
        """
    )
    target_by_type = defaultdict(set)
    for obj in target_objs:
        target_by_type[obj["type"]].add(obj["name"])

    for tbl_info in plan["tables"]:
        name = tbl_info["name"]
        if name not in target_by_type["table"]:
            issues.append(f"Missing target table: {name}")
            continue
        cnt_rows = turso.execute(f"SELECT COUNT(*) AS cnt FROM {quote_ident(name)};")
        target_count = int(cnt_rows[0]["cnt"]) if cnt_rows else -1
        expected_count = tbl_info["source_count"] if tbl_info["migrate_rows"] else 0
        if target_count != expected_count:
            issues.append(
                f"Row count mismatch for {name}: expected {expected_count}, got {target_count}"
            )

    for idx in plan["indexes"]:
        if idx["name"] not in target_by_type["index"]:
            issues.append(f"Missing index: {idx['name']}")
    for trg in plan["triggers"]:
        if trg["name"] not in target_by_type["trigger"]:
            issues.append(f"Missing trigger: {trg['name']}")

    if plan["sequences"]:
        target_seqs = {
            r["name"]: int(r["seq"])
            for r in turso.execute("SELECT name, seq FROM sqlite_sequence;")
        }
        for seq in plan["sequences"]:
            if target_seqs.get(seq["name"]) != seq["seq"]:
                issues.append(
                    f"Sequence mismatch for {seq['name']}: expected {seq['seq']}, got {target_seqs.get(seq['name'])}"
                )

    return len(issues) == 0, issues


def run_migration(
    source_path: Path,
    turso_url: str,
    turso_token: str,
    dry_run: bool = False,
    include_ephemeral_auth: bool = False,
    batch_size: int = 25,
    client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    src_conn = open_source_readonly(source_path)
    try:
        plan = inspect_source_database(src_conn, include_ephemeral_auth=include_ephemeral_auth)
    finally:
        src_conn.close()

    turso = TursoPipelineSession(turso_url, turso_token, client=client)
    try:
        check_target_is_empty(turso)

        summary = {
            "dry_run": dry_run,
            "target_was_empty": True,
            "tables": [
                {
                    "name": t["name"],
                    "source_count": t["source_count"],
                    "planned_count": t["source_count"] if t["migrate_rows"] else 0,
                    "skipped_ephemeral": t["skipped_ephemeral"],
                }
                for t in plan["tables"]
            ],
            "indexes_count": len(plan["indexes"]),
            "triggers_count": len(plan["triggers"]),
            "sequences_count": len(plan["sequences"]),
        }

        if dry_run:
            return summary

        try:
            turso.begin_immediate()

            # 1. Create all tables and indexes in parent-before-child order
            # (Unique indexes must exist before inserting into child tables with composite FKs)
            pre_ddl: List[Tuple[str, Sequence[Any]]] = [
                *((t["ddl"], ()) for t in plan["tables"]),
                *((idx["sql"], ()) for idx in plan["indexes"]),
            ]
            for start in range(0, len(pre_ddl), batch_size):
                turso.execute_batch(pre_ddl[start : start + batch_size])

            # 2. Insert records in parent-before-child order preserving primary keys & hashes
            insert_stmts: List[Tuple[str, Sequence[Any]]] = []
            for t in plan["tables"]:
                if not t["migrate_rows"] or not t["rows"]:
                    continue
                col_list = ", ".join(quote_ident(c) for c in t["columns"])
                placeholders = ", ".join("?" for _ in t["columns"])
                sql = f"INSERT INTO {quote_ident(t['name'])} ({col_list}) VALUES ({placeholders});"
                for row_vals in t["rows"]:
                    insert_stmts.append((sql, row_vals))

            for start in range(0, len(insert_stmts), batch_size):
                turso.execute_batch(insert_stmts[start : start + batch_size])

            # 3. Create all triggers after initial data load
            post_ddl: List[Tuple[str, Sequence[Any]]] = [
                (trg["sql"], ()) for trg in plan["triggers"]
            ]
            for start in range(0, len(post_ddl), batch_size):
                turso.execute_batch(post_ddl[start : start + batch_size])

            # 4. Sync sqlite_sequence values accurately (preserves next AUTOINCREMENT IDs)
            if plan["sequences"]:
                seq_stmts: List[Tuple[str, Sequence[Any]]] = [("DELETE FROM sqlite_sequence;", ())]
                for seq in plan["sequences"]:
                    seq_stmts.append(
                        (
                            "INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?);",
                            (seq["name"], seq["seq"]),
                        )
                    )
                for start in range(0, len(seq_stmts), batch_size):
                    turso.execute_batch(seq_stmts[start : start + batch_size])

            # 5. Verify referential integrity inside the transaction before committing
            fk_issues = turso.execute("PRAGMA foreign_key_check;")
            if fk_issues:
                raise MigrationError(
                    f"Target foreign_key_check failed before commit ({len(fk_issues)} violation(s))."
                )

            turso.commit()
        except Exception as exc:
            rollback_note = ""
            try:
                turso.rollback()
            except Exception as rb_exc:
                rollback_note = f" (rollback call error: {rb_exc})"
            # Check post-rollback target state so partial failure leaves clear diagnostics
            turso.close()
            verify_session = TursoPipelineSession(turso_url, turso_token, client=client)
            try:
                leftover = verify_session.execute(
                    "SELECT COUNT(*) AS cnt FROM sqlite_master WHERE name NOT LIKE 'sqlite_%';"
                )
                leftover_cnt = int(leftover[0]["cnt"]) if leftover else -1
            except Exception:
                leftover_cnt = -1
            finally:
                verify_session.close()
            raise MigrationError(
                f"Migration aborted and rolled back ({exc}){rollback_note}. Remaining user objects on target: {leftover_cnt}."
            ) from exc

        # Re-open a fresh connection to verify persisted committed state on Turso
        turso.close()
        checker = TursoPipelineSession(turso_url, turso_token, client=client)
        try:
            ok, issues = verify_migrated_database(checker, plan)
            if not ok:
                raise MigrationError(
                    "Post-migration verification failed:\n  - " + "\n  - ".join(issues)
                )
        finally:
            checker.close()

        summary["verified"] = True
        return summary
    finally:
        turso.close()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safe one-time read-only SQLite-to-Turso migration for VidyaMitra."
    )
    parser.add_argument(
        "--source",
        default=DEFAULT_SOURCE_DB,
        help=f"Path to source SQLite database (default: {DEFAULT_SOURCE_DB})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate source DB, check Turso connectivity & emptiness, and print migration plan without writing.",
    )
    parser.add_argument(
        "--include-ephemeral-auth",
        action="store_true",
        help="Also migrate ephemeral auth_sessions, password_reset_tokens, otp_verifications, and auth_rate_limits (excluded by default).",
    )
    args = parser.parse_args(argv)

    turso_url = os.getenv("TURSO_DATABASE_URL", "")
    turso_token = os.getenv("TURSO_AUTH_TOKEN", "")
    if not turso_url.strip() or not turso_token.strip():
        print(
            "ERROR: TURSO_DATABASE_URL and TURSO_AUTH_TOKEN must be set in environment variables.",
            file=sys.stderr,
        )
        return 1

    try:
        result = run_migration(
            source_path=Path(args.source),
            turso_url=turso_url,
            turso_token=turso_token,
            dry_run=bool(args.dry_run),
            include_ephemeral_auth=bool(args.include_ephemeral_auth),
        )
    except MigrationError as exc:
        print(f"MIGRATION FAILED: {exc}", file=sys.stderr)
        return 2

    mode_label = "DRY-RUN" if result["dry_run"] else "COMPLETED & VERIFIED"
    print(f"=== VidyaMitra SQLite -> Turso Migration ({mode_label}) ===")
    print(f"Target empty pre-check: PASSED | Indexes: {result['indexes_count']} | Triggers: {result['triggers_count']} | Sequences: {result['sequences_count']}")
    for tbl in result["tables"]:
        note = " [SKIPPED rows: ephemeral auth policy]" if tbl["skipped_ephemeral"] else ""
        print(
            f"  - {tbl['name']:<28} source={tbl['source_count']:<4} -> target={tbl['planned_count']}{note}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
