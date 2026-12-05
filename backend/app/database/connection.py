import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from app.config import get_settings
from app.database.exceptions import DatabaseConnectionError, map_sqlite_error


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


def get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Open a configured sqlite3 connection with foreign keys and busy timeout enabled."""
    settings = get_settings()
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
def db_connection(db_path: Optional[str] = None) -> Iterator[sqlite3.Connection]:
    """Provide a read/query sqlite3 connection that always closes cleanly."""
    conn = get_db_connection(db_path)
    try:
        yield conn
    except sqlite3.Error as exc:
        raise map_sqlite_error(exc) from exc
    finally:
        conn.close()


@contextmanager
def db_transaction(db_path: Optional[str] = None) -> Iterator[sqlite3.Connection]:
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
