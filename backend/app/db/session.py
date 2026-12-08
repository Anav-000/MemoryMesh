"""Database engine, session factory, and connectivity check utilities."""

from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import threading
from time import perf_counter

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import ensure_sqlite_directory, get_settings

_SQLITE_WRITE_LOCK = threading.RLock()
_SQLITE_LOCK_DEPTH = threading.local()


@contextmanager
def sqlite_write_lock(db: Session) -> Iterator[None]:
    """Serialize SQLite write transactions in-process to prevent WAL snapshot upgrade locks."""
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect != "sqlite":
        yield
        return

    depth = getattr(_SQLITE_LOCK_DEPTH, "value", 0)
    with _SQLITE_WRITE_LOCK:
        _SQLITE_LOCK_DEPTH.value = depth + 1
        try:
            # Drop any stale read snapshot started before acquiring the write lock.
            if (
                depth == 0
                and db.in_transaction()
                and not db.new
                and not db.dirty
                and not db.deleted
            ):
                db.rollback()
            yield
        finally:
            _SQLITE_LOCK_DEPTH.value = depth


@dataclass(frozen=True, slots=True)
class DatabaseConnectivityResult:
    """Result of an active database connectivity probe."""

    connected: bool
    dialect: str
    latency_ms: float | None
    error: str | None = None


def _configure_sqlite_connection(
    dbapi_connection: object, _connection_record: object
) -> None:
    """Disable pysqlite implicit transactions, enable WAL + busy timeout, enforce FKs."""
    dbapi_connection.isolation_level = None  # type: ignore[attr-defined]
    cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def _emit_sqlite_begin(conn: object) -> None:
    """Emit explicit BEGIN so SAVEPOINTs never auto-commit before outer commit."""
    conn.exec_driver_sql("BEGIN")  # type: ignore[attr-defined]


def create_db_engine(database_url: str) -> Engine:
    """Create a configured SQLAlchemy engine for the given database URL."""
    ensure_sqlite_directory(database_url)
    is_sqlite = database_url.startswith("sqlite")
    connect_args = (
        {"check_same_thread": False, "timeout": 30.0} if is_sqlite else {}
    )
    engine = create_engine(
        database_url,
        connect_args=connect_args,
        pool_pre_ping=True,
    )
    if is_sqlite:
        event.listen(engine, "connect", _configure_sqlite_connection)
        event.listen(engine, "begin", _emit_sqlite_begin)
    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a SQLAlchemy sessionmaker bound to the supplied engine."""
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)


_default_settings = get_settings()
engine = create_db_engine(_default_settings.database_url)
SessionLocal = create_session_factory(engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connectivity(db: Session) -> DatabaseConnectivityResult:
    """Execute a lightweight SQL query to verify live database connectivity."""
    dialect = db.bind.dialect.name if db.bind is not None else "unknown"
    start = perf_counter()
    try:
        db.execute(text("SELECT 1"))
        elapsed_ms = round((perf_counter() - start) * 1000, 2)
        return DatabaseConnectivityResult(
            connected=True,
            dialect=dialect,
            latency_ms=elapsed_ms,
        )
    except SQLAlchemyError as exc:
        elapsed_ms = round((perf_counter() - start) * 1000, 2)
        return DatabaseConnectivityResult(
            connected=False,
            dialect=dialect,
            latency_ms=elapsed_ms,
            error=str(exc.__class__.__name__),
        )
