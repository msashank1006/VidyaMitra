import base64
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Any, Dict, Iterator, List, Optional, Sequence
import httpx

from app.config import get_settings
from app.database.exceptions import DatabaseConnectionError, map_sqlite_error


class TursoRow(Mapping):
    """Row object compatible with sqlite3.Row (supports col name, index, keys(), and dict())."""

    def __init__(self, columns: List[str], values: List[Any]) -> None:
        self._columns = list(columns)
        self._values = list(values)
        self._map = {col: val for col, val in zip(self._columns, self._values)}

    def keys(self) -> List[str]:
        return list(self._columns)

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return self._map[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._columns)

    def __len__(self) -> int:
        return len(self._columns)


class TursoCursor:
    """Lightweight DBAPI cursor wrapper over Turso Hrana pipeline execution results."""

    def __init__(
        self,
        rows: List[TursoRow],
        rowcount: int = -1,
        lastrowid: Optional[int] = None,
    ) -> None:
        self._rows = rows
        self._idx = 0
        self.rowcount = rowcount
        self.lastrowid = lastrowid

    def fetchone(self) -> Optional[TursoRow]:
        if self._idx >= len(self._rows):
            return None
        row = self._rows[self._idx]
        self._idx += 1
        return row

    def fetchall(self) -> List[TursoRow]:
        remaining = self._rows[self._idx :]
        self._idx = len(self._rows)
        return remaining


def _encode_hrana_arg(val: Any) -> Dict[str, Any]:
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


def _decode_hrana_cell(cell: Dict[str, Any]) -> Any:
    ctype = cell.get("type")
    if ctype == "null" or cell is None:
        return None
    if ctype == "integer":
        return int(cell["value"])
    if ctype == "float":
        return float(cell["value"])
    if ctype == "blob":
        return base64.b64decode(cell.get("base64", ""))
    return cell.get("value")


def _normalize_turso_pipeline_url(raw_url: str) -> str:
    cleaned = (raw_url or "").strip().rstrip("/")
    if cleaned.startswith("libsql://"):
        cleaned = "https://" + cleaned[len("libsql://") :]
    elif cleaned.startswith("ws://"):
        cleaned = "http://" + cleaned[len("ws://") :]
    elif cleaned.startswith("wss://"):
        cleaned = "https://" + cleaned[len("wss://") :]
    if not cleaned.startswith(("https://", "http://")):
        raise DatabaseConnectionError("TURSO_DATABASE_URL must start with libsql:// or https://.")
    if cleaned.endswith("/v2/pipeline"):
        return cleaned
    return f"{cleaned}/v2/pipeline"


def _map_turso_error(message: str) -> sqlite3.Error:
    low = (message or "").lower()
    if any(
        tok in low
        for tok in (
            "unique constraint",
            "foreign key constraint",
            "check constraint",
            "not null constraint",
            "constraint failed",
            "abort",
        )
    ):
        return sqlite3.IntegrityError(message)
    if "locked" in low or "busy" in low:
        return sqlite3.OperationalError(message)
    return sqlite3.DatabaseError(message)


class TursoHttpConnection:
    """
    SQLite-compatible connection speaking Turso Hrana v2 HTTP pipeline (/v2/pipeline).
    Preserves sqlite3 exceptions, baton transactions, PRAGMA table_info, and triggers.
    """

    def __init__(
        self,
        database_url: str,
        auth_token: str,
        timeout_seconds: float = 15.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        self._pipeline_url = _normalize_turso_pipeline_url(database_url)
        self._headers = {
            "Authorization": f"Bearer {auth_token.strip()}",
            "Content-Type": "application/json",
        }
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._baton: Optional[str] = None
        self._in_tx = False
        self._closed = False

    def _post_pipeline(self, requests: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        payload: Dict[str, Any] = {"requests": requests}
        if self._baton:
            payload["baton"] = self._baton

        try:
            resp = self._client.post(self._pipeline_url, headers=self._headers, json=payload)
        except httpx.HTTPError as exc:
            raise DatabaseConnectionError("Failed to communicate with Turso database.") from exc

        if resp.status_code >= 400:
            raise DatabaseConnectionError(
                f"Turso database gateway returned HTTP {resp.status_code}."
            )

        data = resp.json()
        if "baton" in data:
            self._baton = data["baton"]
        results = data.get("results") or []
        for item in results:
            if item.get("type") == "error":
                err_msg = str((item.get("error") or {}).get("message") or "Turso execution error")
                raise _map_turso_error(err_msg)
        return results

    def execute(self, sql: str, params: Sequence[Any] = ()) -> TursoCursor:
        stripped = (sql or "").strip()
        upper = stripped.upper()

        # Turso manages WAL and busy timeouts remotely
        if upper.startswith("PRAGMA JOURNAL_MODE") or upper.startswith("PRAGMA BUSY_TIMEOUT"):
            return TursoCursor([], rowcount=0)

        if upper.startswith("BEGIN"):
            self._in_tx = True
            self._post_pipeline([{"type": "execute", "stmt": {"sql": "BEGIN IMMEDIATE"}}])
            return TursoCursor([], rowcount=0)

        stmt: Dict[str, Any] = {"sql": sql}
        if params:
            stmt["args"] = [_encode_hrana_arg(p) for p in params]

        results = self._post_pipeline([{"type": "execute", "stmt": stmt}])
        exec_res = (results[0].get("response") or {}).get("result") or {}
        cols = [str(c.get("name") or f"col_{i}") for i, c in enumerate(exec_res.get("cols") or [])]
        raw_rows = exec_res.get("rows") or []
        rows = [TursoRow(cols, [_decode_hrana_cell(cell) for cell in r]) for r in raw_rows]
        raw_last_id = exec_res.get("last_insert_rowid")
        lastrowid = int(raw_last_id) if raw_last_id not in (None, "") else None
        rowcount = int(exec_res.get("affected_row_count", len(rows) if cols else 0))
        return TursoCursor(rows, rowcount=rowcount, lastrowid=lastrowid)

    def commit(self) -> None:
        if self._in_tx:
            self._in_tx = False
            self._post_pipeline([{"type": "execute", "stmt": {"sql": "COMMIT"}}])

    def rollback(self) -> None:
        if self._in_tx:
            self._in_tx = False
            try:
                self._post_pipeline([{"type": "execute", "stmt": {"sql": "ROLLBACK"}}])
            except Exception:
                pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self._baton:
                try:
                    self._post_pipeline([{"type": "close"}])
                except Exception:
                    pass
                self._baton = None
        finally:
            if self._owns_client:
                self._client.close()


def _prepare_database_target(db_path: str) -> str:
    """Validate and prepare the filesystem path for a SQLite database."""
    if not db_path or not db_path.strip():
        raise DatabaseConnectionError("Database path cannot be empty.")

    if db_path == ":memory:":
        return db_path

    target = Path(db_path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise DatabaseConnectionError("Cannot access or create database directory.") from exc

    return str(target)


def is_using_turso(db_path: Optional[str] = None) -> bool:
    if db_path is not None:
        return False
    return get_settings().use_turso


def get_db_connection(db_path: Optional[str] = None) -> Any:
    """Open either a Turso remote connection (when configured) or a local sqlite3 connection."""
    settings = get_settings()
    if db_path is None and settings.use_turso:
        conn = TursoHttpConnection(
            database_url=settings.TURSO_DATABASE_URL,
            auth_token=settings.TURSO_AUTH_TOKEN,
            timeout_seconds=max(settings.DB_BUSY_TIMEOUT_MS / 1000.0, 10.0),
        )
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    resolved_path = _prepare_database_target(db_path or settings.resolved_database_path)
    timeout_seconds = max(settings.DB_BUSY_TIMEOUT_MS / 1000.0, 1.0)

    try:
        conn = sqlite3.connect(
            resolved_path,
            timeout=timeout_seconds,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(f"PRAGMA busy_timeout = {int(settings.DB_BUSY_TIMEOUT_MS)};")
        if resolved_path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL;")
        return conn
    except sqlite3.Error as exc:
        raise map_sqlite_error(exc) from exc


@contextmanager
def db_connection(db_path: Optional[str] = None) -> Iterator[Any]:
    """Provide a read/query database connection that always closes cleanly."""
    conn = get_db_connection(db_path)
    try:
        yield conn
    except sqlite3.Error as exc:
        raise map_sqlite_error(exc) from exc
    finally:
        conn.close()


@contextmanager
def db_transaction(db_path: Optional[str] = None) -> Iterator[Any]:
    """Provide an explicit immediate write transaction boundary with automatic commit/rollback."""
    conn = get_db_connection(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE;")
        yield conn
        conn.commit()
    except sqlite3.Error as exc:
        conn.rollback()
        raise map_sqlite_error(exc) from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
