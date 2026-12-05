import sqlite3


class DatabaseError(Exception):
    """Base application-level exception for database operations."""


class DatabaseConnectionError(DatabaseError):
    """Raised when the database file cannot be opened or queried."""


class DatabaseIntegrityError(DatabaseError):
    """Raised on unique, foreign key, check, or NOT NULL constraint violations."""


class DatabaseLockError(DatabaseError):
    """Raised when SQLite reports a lock or busy timeout error."""


class DatabaseMigrationError(DatabaseError):
    """Raised when schema initialization or migration fails."""


class InvalidJSONDataError(DatabaseError):
    """Raised when structured JSON payload validation fails before DB storage."""


def map_sqlite_error(exc: sqlite3.Error) -> DatabaseError:
    """Translate raw sqlite3 exceptions into safe application-level errors."""
    message = str(exc).lower()
    if isinstance(exc, sqlite3.IntegrityError):
        if "unique" in message:
            return DatabaseIntegrityError("A record with this unique value already exists.")
        if "foreign key" in message:
            return DatabaseIntegrityError("Referenced parent record does not exist.")
        if "not null" in message or "check" in message:
            return DatabaseIntegrityError("Required database field or constraint check failed.")
        return DatabaseIntegrityError("Database integrity constraint violated.")
    if isinstance(exc, sqlite3.OperationalError):
        if "locked" in message or "busy" in message:
            return DatabaseLockError("Database is temporarily busy. Please retry.")
        return DatabaseConnectionError("Database operation failed.")
    if isinstance(exc, sqlite3.DatabaseError):
        return DatabaseConnectionError("Database file is inaccessible or corrupted.")
    return DatabaseError("An unexpected database error occurred.")
