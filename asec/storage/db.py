from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from ..runtime.config import Config, ensure_runtime_dirs
from .migrations import apply_migrations
from .postgres import connect_postgres


def connect(config: Config) -> Any:
    if config.database.active_backend == "postgresql":
        return connect_postgres(config.database.postgres_url)
    if config.database.active_backend != "sqlite":
        raise ValueError(f"unsupported active database backend: {config.database.active_backend}")
    conn = sqlite3.connect(config.db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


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


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def fetch_one(conn: sqlite3.Connection, query: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
    return conn.execute(query, params).fetchone()


def fetch_all(conn: sqlite3.Connection, query: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
    return list(conn.execute(query, params).fetchall())


def execute(conn: sqlite3.Connection, query: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
    return conn.execute(query, params)
