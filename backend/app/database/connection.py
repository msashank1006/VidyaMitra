import atexit
import base64
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple
from urllib.parse import urlparse
import httpx

from app.config import get_settings
from app.database.exceptions import DatabaseConnectionError, map_sqlite_error

_TURSO_CLIENTS_LOCK = threading.Lock()
_TURSO_CLIENTS: Dict[float, httpx.Client] = {}
_TURSO_POOL_LIMITS = httpx.Limits(
    max_keepalive_connections=20,
    max_connections=50,
    keepalive_expiry=30.0,
)


def _get_pooled_turso_client(timeout_seconds: float) -> httpx.Client:
    """Return a shared keep-alive httpx.Client per timeout bucket for Turso connection reuse."""
    key = round(max(float(timeout_seconds), 15.0), 1)
    with _TURSO_CLIENTS_LOCK:
        client = _TURSO_CLIENTS.get(key)
        if client is None or client.is_closed:
            client = httpx.Client(timeout=key, limits=_TURSO_POOL_LIMITS)
            _TURSO_CLIENTS[key] = client
        return client


def close_pooled_turso_clients() -> None:
    """Close all shared Turso HTTP clients cleanly on process shutdown."""
    with _TURSO_CLIENTS_LOCK:
        for client in _TURSO_CLIENTS.values():
            try:
                if not client.is_closed:
                    client.close()
            except Exception:
                pass
        _TURSO_CLIENTS.clear()


atexit.register(close_pooled_turso_clients)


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


def _decode_hrana_cell(cell: Optional[Dict[str, Any]]) -> Any:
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


def _is_trusted_turso_host(host: str) -> bool:
    return bool(host == "turso.io" or host.endswith(".turso.io"))


def _is_local_dev_host(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1")


def _validate_sticky_base_url(raw_base_url: str, initial_pipeline_url: str) -> str:
    """Validate Turso sticky-routing base_url before forwarding Bearer credentials."""
    cleaned = (raw_base_url or "").strip().rstrip("/")
    parsed = urlparse(cleaned)
    init = urlparse(initial_pipeline_url)

    cand_scheme = (parsed.scheme or "").lower()
    init_scheme = (init.scheme or "").lower()
    if cand_scheme != "https" and not (init_scheme == "http" and cand_scheme == "http"):
        raise DatabaseConnectionError("Untrusted Turso base_url scheme.")

    if parsed.username is not None or parsed.password is not None:
        raise DatabaseConnectionError("Untrusted Turso base_url credentials.")

    if parsed.query or parsed.fragment:
        raise DatabaseConnectionError("Untrusted Turso base_url format.")

    cand_host = (parsed.hostname or "").lower()
    init_host = (init.hostname or "").lower()
    if not cand_host:
        raise DatabaseConnectionError("Untrusted Turso base_url host.")

    if _is_trusted_turso_host(init_host):
        if not cand_host.endswith(".turso.io"):
            raise DatabaseConnectionError("Untrusted Turso base_url routing domain.")
        if cand_scheme == "https" and parsed.port not in (None, 443):
            raise DatabaseConnectionError("Untrusted Turso base_url port.")
    else:
        if cand_host != init_host or parsed.port != init.port:
            raise DatabaseConnectionError("Untrusted Turso base_url routing host.")

    path = (parsed.path or "").rstrip("/")
    if not path.endswith("/v2/pipeline"):
        path = f"{path}/v2/pipeline"
    return f"{cand_scheme}://{parsed.netloc}{path}"


def _normalize_turso_pipeline_url(raw_url: str) -> str:
    cleaned = (raw_url or "").strip().rstrip("/")
    if cleaned.startswith("libsql://"):
        cleaned = "https://" + cleaned[len("libsql://") :]
    elif cleaned.startswith("ws://"):
        cleaned = "http://" + cleaned[len("ws://") :]
    elif cleaned.startswith("wss://"):
        cleaned = "https://" + cleaned[len("wss://") :]

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()

    if scheme not in ("https", "http") or not host:
        raise DatabaseConnectionError("TURSO_DATABASE_URL must start with libsql:// or https://.")
    if parsed.username is not None or parsed.password is not None:
        raise DatabaseConnectionError("TURSO_DATABASE_URL cannot contain embedded credentials.")
    if parsed.query or parsed.fragment:
        raise DatabaseConnectionError("TURSO_DATABASE_URL cannot contain query strings or fragments.")

    if _is_local_dev_host(host):
        pass
    elif _is_trusted_turso_host(host):
        if scheme != "https" or parsed.port not in (None, 443):
            raise DatabaseConnectionError("Untrusted Turso database URL scheme or port.")
    else:
        raise DatabaseConnectionError("Untrusted Turso database host.")

    path = (parsed.path or "").rstrip("/")
    if not path.endswith("/v2/pipeline"):
        path = f"{path}/v2/pipeline"
    return f"{scheme}://{parsed.netloc}{path}"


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


def _cursor_from_exec_result(exec_res: Dict[str, Any]) -> TursoCursor:
    cols = [str(c.get("name") or f"col_{i}") for i, c in enumerate(exec_res.get("cols") or [])]
    raw_rows = exec_res.get("rows") or []
    rows = [TursoRow(cols, [_decode_hrana_cell(cell) for cell in r]) for r in raw_rows]
    raw_last_id = exec_res.get("last_insert_rowid")
    lastrowid = int(raw_last_id) if raw_last_id not in (None, "") else None
    rowcount = int(exec_res.get("affected_row_count", len(rows) if cols else 0))
    return TursoCursor(rows, rowcount=rowcount, lastrowid=lastrowid)


def _normalize_batch_item(item: Any) -> Tuple[str, Sequence[Any]]:
    if isinstance(item, str):
        return item, ()
    if len(item) == 1:
        return str(item[0]), ()
    return str(item[0]), item[1] or ()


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
        self._initial_pipeline_url = _normalize_turso_pipeline_url(database_url)
        self._pipeline_url = self._initial_pipeline_url
        self._headers = {
            "Authorization": f"Bearer {auth_token.strip()}",
            "Content-Type": "application/json",
        }
        self._timeout_seconds = max(float(timeout_seconds), 15.0)
        self._owns_client = False
        self._client = (
            client if client is not None else _get_pooled_turso_client(self._timeout_seconds)
        )
        self._baton: Optional[str] = None
        self._in_tx = False
        self._closed = False

    def _post_pipeline(
        self, requests: List[Dict[str, Any]], *, closes_stream: bool = False
    ) -> List[Dict[str, Any]]:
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
        if closes_stream:
            self._baton = None
        elif "baton" in data:
            self._baton = data["baton"]
        if data.get("base_url"):
            self._pipeline_url = _validate_sticky_base_url(
                str(data["base_url"]), self._initial_pipeline_url
            )
        results = data.get("results") or []
        for item in results:
            if item.get("type") == "error":
                err_msg = str((item.get("error") or {}).get("message") or "Turso execution error")
                raise _map_turso_error(err_msg)
        return results

    def begin_transaction(self, enable_foreign_keys: bool = True) -> None:
        """Start an immediate write transaction (batching FK PRAGMA in a single round-trip)."""
        self._in_tx = True
        reqs: List[Dict[str, Any]] = []
        if enable_foreign_keys:
            reqs.append({"type": "execute", "stmt": {"sql": "PRAGMA foreign_keys = ON;"}})
        reqs.append({"type": "execute", "stmt": {"sql": "BEGIN IMMEDIATE"}})
        self._post_pipeline(reqs)

    def execute_batch(
        self,
        statements: Sequence[Any],
        *,
        auto_close: bool = False,
    ) -> List[TursoCursor]:
        """Execute multiple SQL statements in a single Turso Hrana pipeline HTTP request."""
        reqs: List[Dict[str, Any]] = []
        noop_cursors: Dict[int, TursoCursor] = {}

        for idx, item in enumerate(statements):
            sql, params = _normalize_batch_item(item)
            upper = (sql or "").strip().upper()
            if upper.startswith("PRAGMA JOURNAL_MODE") or upper.startswith("PRAGMA BUSY_TIMEOUT"):
                noop_cursors[idx] = TursoCursor([], rowcount=0)
                continue
            stmt: Dict[str, Any] = {"sql": sql}
            if params:
                stmt["args"] = [_encode_hrana_arg(p) for p in params]
            reqs.append({"type": "execute", "stmt": stmt})

        if not reqs:
            return [TursoCursor([], rowcount=0) for _ in statements]

        will_close = bool(auto_close and not self._in_tx)
        if will_close:
            reqs.append({"type": "close"})

        results = self._post_pipeline(reqs, closes_stream=will_close)
        cursors: List[TursoCursor] = []
        req_cursor = 0
        for idx in range(len(statements)):
            if idx in noop_cursors:
                cursors.append(noop_cursors[idx])
                continue
            res_item = results[req_cursor] if req_cursor < len(results) else {}
            req_cursor += 1
            exec_res = (res_item.get("response") or {}).get("result") or {}
            cursors.append(_cursor_from_exec_result(exec_res))
        return cursors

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
        return _cursor_from_exec_result(exec_res)

    def commit(self) -> None:
        if self._in_tx:
            self._in_tx = False
            self._post_pipeline(
                [{"type": "execute", "stmt": {"sql": "COMMIT"}}, {"type": "close"}],
                closes_stream=True,
            )

    def rollback(self) -> None:
        if self._in_tx:
            self._in_tx = False
            try:
                self._post_pipeline(
                    [{"type": "execute", "stmt": {"sql": "ROLLBACK"}}, {"type": "close"}],
                    closes_stream=True,
                )
            except Exception:
                self._baton = None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self._baton:
                try:
                    self._post_pipeline([{"type": "close"}], closes_stream=True)
                except Exception:
                    pass
                self._baton = None
        finally:
            if self._owns_client:
                self._client.close()


def execute_batch(
    conn: Any,
    statements: Sequence[Any],
    *,
    auto_close: bool = False,
) -> List[Any]:
    """Execute multiple queries in one Turso HTTP pipeline batch, or sequentially on local sqlite3."""
    if isinstance(conn, TursoHttpConnection):
        return conn.execute_batch(statements, auto_close=auto_close)
    cursors: List[Any] = []
    for item in statements:
        sql, params = _normalize_batch_item(item)
        cursors.append(conn.execute(sql, params))
    return cursors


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


def _open_db_connection(
    db_path: Optional[str] = None,
    *,
    enable_foreign_keys: bool = True,
) -> Any:
    """Open either a Turso remote connection (when configured) or a local sqlite3 connection."""
    settings = get_settings()
    if db_path is None and settings.use_turso:
        conn = TursoHttpConnection(
            database_url=settings.TURSO_DATABASE_URL,
            auth_token=settings.TURSO_AUTH_TOKEN,
            timeout_seconds=max(settings.DB_BUSY_TIMEOUT_MS / 1000.0, 15.0),
        )
        if enable_foreign_keys:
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


def get_db_connection(db_path: Optional[str] = None) -> Any:
    """Open either a Turso remote connection (when configured) or a local sqlite3 connection."""
    return _open_db_connection(db_path, enable_foreign_keys=True)


_ORIGINAL_GET_DB_CONNECTION = get_db_connection


@contextmanager
def db_connection(db_path: Optional[str] = None) -> Iterator[Any]:
    """Provide a read/query database connection that always closes cleanly."""
    conn = (
        _open_db_connection(db_path, enable_foreign_keys=False)
        if get_db_connection is _ORIGINAL_GET_DB_CONNECTION
        else get_db_connection(db_path)
    )
    try:
        yield conn
    except sqlite3.Error as exc:
        raise map_sqlite_error(exc) from exc
    finally:
        conn.close()


@contextmanager
def db_transaction(db_path: Optional[str] = None) -> Iterator[Any]:
    """Provide an explicit immediate write transaction boundary with automatic commit/rollback."""
    is_default_opener = get_db_connection is _ORIGINAL_GET_DB_CONNECTION
    conn = (
        _open_db_connection(db_path, enable_foreign_keys=False)
        if is_default_opener
        else get_db_connection(db_path)
    )
    try:
        if isinstance(conn, TursoHttpConnection) and is_default_opener:
            conn.begin_transaction(enable_foreign_keys=True)
        else:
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
