from __future__ import annotations

from asec.storage.types import DatabaseConnection

import re
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any


def execute_schema_tables(conn: DatabaseConnection, table_names: list[str]) -> None:
    for table_name in table_names:
        execute_schema_statement(conn, schema_table_statement(table_name))


def execute_schema_statement(conn: DatabaseConnection, statement: str) -> None:
    execute_schema = getattr(conn, "execute_schema", None)
    if execute_schema is not None:
        execute_schema(statement)
        return
    conn.execute(statement)


@lru_cache(maxsize=1)
def schema_table_statements() -> dict[str, str]:
    schema_path = Path(__file__).resolve().parents[1] / "schema.sql"
    schema = schema_path.read_text(encoding="utf-8")
    statements: dict[str, str] = {}
    pattern = re.compile(r"(CREATE TABLE IF NOT EXISTS (\w+) \([\s\S]*?\n\);)", re.MULTILINE)
    for statement, table_name in pattern.findall(schema):
        statements[table_name] = statement
    return statements


def schema_table_statement(table_name: str) -> str:
    try:
        return schema_table_statements()[table_name]
    except KeyError as exc:
        raise ValueError(f"schema table not found: {table_name}") from exc


def column_names(conn: DatabaseConnection, table_name: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}


def add_missing_columns(conn: DatabaseConnection, table_name: str, additions: dict[str, str]) -> None:
    existing = column_names(conn, table_name)
    for name, definition in additions.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {name} {definition}")
