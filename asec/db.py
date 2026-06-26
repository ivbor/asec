from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .config import Config, ensure_runtime_dirs


def connect(config: Config) -> sqlite3.Connection:
    conn = sqlite3.connect(config.db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(config: Config) -> None:
    ensure_runtime_dirs(config)
    schema_path = Path(__file__).with_name("schema.sql")
    with connect(config) as conn:
        conn.executescript(schema_path.read_text(encoding="utf-8"))
        _apply_lightweight_migrations(conn)


def _apply_lightweight_migrations(conn: sqlite3.Connection) -> None:
    requirement_columns = {row["name"] for row in conn.execute("PRAGMA table_info(requirements)").fetchall()}
    additions = {
        "target_users": "TEXT NOT NULL DEFAULT '[]'",
        "core_workflows": "TEXT NOT NULL DEFAULT '[]'",
        "data_model_expectations": "TEXT NOT NULL DEFAULT '[]'",
        "integrations": "TEXT NOT NULL DEFAULT '[]'",
        "summary": "TEXT",
        "rejected_by": "TEXT",
        "rejected_at": "TEXT",
    }
    for name, definition in additions.items():
        if name not in requirement_columns:
            conn.execute(f"ALTER TABLE requirements ADD COLUMN {name} {definition}")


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
