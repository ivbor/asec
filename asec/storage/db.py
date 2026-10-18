from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from ..runtime.config import Config, ensure_runtime_dirs
from .migrations import apply_migrations
from .postgres import connect_postgres
from .retries import commit_with_retry, executemany_with_retry, executescript_with_retry, execute_with_retry
from .types import DatabaseConnection


SQLITE_BUSY_TIMEOUT_SECONDS = 120
SQLITE_BUSY_TIMEOUT_MS = SQLITE_BUSY_TIMEOUT_SECONDS * 1000
class ManagedConnection:
    """Connection facade that delegates backend operations and owns closing."""

    def __init__(self, connection: DatabaseConnection):
        self._connection = connection

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connection, name)

    def __enter__(self) -> "ManagedConnection":
        self._connection.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> bool | None:
        try:
            return self._connection.__exit__(exc_type, exc, traceback)
        finally:
            self._connection.close()


class ResilientConnection:
    """SQLite connection facade that centralizes transient writer-lock retries."""

    def __init__(self, connection: DatabaseConnection):
        self._connection = connection

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connection, name)

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> Any:
        return execute_with_retry(self._connection, query, params)

    def executemany(self, query: str, params_seq: list[tuple[Any, ...]]) -> Any:
        return executemany_with_retry(self._connection, query, params_seq)

    def executescript(self, script: str) -> Any:
        return executescript_with_retry(self._connection, script)

    def commit(self) -> None:
        commit_with_retry(self._connection)

    def rollback(self) -> None:
        self._connection.rollback()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "ResilientConnection":
        self._connection.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> bool | None:
        return self._connection.__exit__(exc_type, exc, traceback)


def connect(config: Config) -> DatabaseConnection:
    if config.database.active_backend == "postgresql":
        return connect_postgres(config.database.postgres_url)
    if config.database.active_backend != "sqlite":
        raise ValueError(f"unsupported active database backend: {config.database.active_backend}")
    conn = sqlite3.connect(config.db_path, timeout=SQLITE_BUSY_TIMEOUT_SECONDS)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # WAL keeps an interrupted server tick from leaving a rollback journal
    # that blocks the next process from reopening the state database. The busy
    # timeout is intentionally longer than live worker orchestration ticks so
    # concurrent CLI processes wait for short writes instead of surfacing raw
    # OperationalError: database is locked.
    conn.execute(f"PRAGMA busy_timeout = {SQLITE_BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return ResilientConnection(conn)


def init_db(config: Config) -> None:
    ensure_runtime_dirs(config)
    schema_path = Path(__file__).with_name("schema.sql")
    conn = connect(config)
    try:
        conn.executescript(schema_path.read_text(encoding="utf-8"))
        apply_migrations(conn)
        conn.commit()
    finally:
        conn.close()


def connection_scope(config: Config) -> ManagedConnection:
    """Open, finalize, and close one backend-neutral connection."""
    return ManagedConnection(connect(config))


@contextmanager
def transaction(conn: DatabaseConnection) -> Iterator[DatabaseConnection]:
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def fetch_one(conn: DatabaseConnection, query: str, params: tuple[Any, ...] = ()) -> Any:
    return conn.execute(query, params).fetchone()


def fetch_all(conn: DatabaseConnection, query: str, params: tuple[Any, ...] = ()) -> list[Any]:
    return list(conn.execute(query, params).fetchall())


def execute(conn: DatabaseConnection, query: str, params: tuple[Any, ...] = ()) -> Any:
    return conn.execute(query, params)
