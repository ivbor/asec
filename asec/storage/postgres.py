from __future__ import annotations

import re
from typing import Any


class PostgresConnection:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> Any:
        query, params = _rewrite_sqlite_compatibility(query, params)
        return self._connection.execute(_translate_placeholders(query), params)

    def executemany(self, query: str, params_seq: list[tuple[Any, ...]]) -> Any:
        query, _ = _rewrite_sqlite_compatibility(query, ())
        with self._connection.cursor() as cursor:
            return cursor.executemany(_translate_placeholders(query), params_seq)

    def executescript(self, script: str) -> None:
        for statement in _split_sql_script(_prepare_schema(script)):
            self.execute(statement)

    def execute_schema(self, statement: str) -> None:
        for prepared_statement in _split_sql_script(_prepare_schema(statement)):
            self.execute(prepared_statement)

    def commit(self) -> None:
        self._connection.commit()

    def rollback(self) -> None:
        self._connection.rollback()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "PostgresConnection":
        self._connection.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> Any:
        return self._connection.__exit__(exc_type, exc, traceback)


def connect_postgres(url: str) -> PostgresConnection:
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError("PostgreSQL backend requires the optional 'postgres' dependency") from exc

    return PostgresConnection(psycopg.connect(url, row_factory=dict_row))


def _prepare_schema(script: str) -> str:
    lines = []
    for line in script.splitlines():
        stripped = line.strip()
        upper = stripped.upper()
        if upper.startswith("PRAGMA ") or upper.startswith("FOREIGN KEY"):
            continue
        if stripped.startswith(")") and lines:
            for previous_index in range(len(lines) - 1, -1, -1):
                if lines[previous_index].strip():
                    lines[previous_index] = lines[previous_index].rstrip().rstrip(",")
                    break
        lines.append(line)
    return "\n".join(lines)


def _split_sql_script(script: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    in_single_quote = False
    in_double_quote = False
    index = 0
    while index < len(script):
        char = script[index]
        current.append(char)
        if char == "'" and not in_double_quote:
            if index + 1 < len(script) and script[index + 1] == "'":
                current.append(script[index + 1])
                index += 2
                continue
            in_single_quote = not in_single_quote
        elif char == '"' and not in_single_quote:
            in_double_quote = not in_double_quote
        elif char == ";" and not in_single_quote and not in_double_quote:
            statement = "".join(current).strip()
            if statement:
                statements.append(statement[:-1].strip())
            current = []
        index += 1

    trailing = "".join(current).strip()
    if trailing:
        statements.append(trailing)
    return statements


def _translate_placeholders(query: str) -> str:
    translated: list[str] = []
    in_single_quote = False
    in_double_quote = False
    index = 0
    while index < len(query):
        char = query[index]
        if char == "'" and not in_double_quote:
            translated.append(char)
            if index + 1 < len(query) and query[index + 1] == "'":
                translated.append(query[index + 1])
                index += 2
                continue
            in_single_quote = not in_single_quote
        elif char == '"' and not in_single_quote:
            translated.append(char)
            in_double_quote = not in_double_quote
        elif char == "?" and not in_single_quote and not in_double_quote:
            translated.append("%s")
        elif char == "%":
            translated.append("%%")
        else:
            translated.append(char)
        index += 1
    return "".join(translated)


def _rewrite_sqlite_compatibility(query: str, params: tuple[Any, ...]) -> tuple[str, tuple[Any, ...]]:
    stripped = query.strip()
    pragma_match = re.fullmatch(r"PRAGMA\s+table_info\((?P<table>[A-Za-z_][A-Za-z0-9_]*)\)", stripped, re.IGNORECASE)
    if pragma_match:
        return (
            """
            SELECT
                ordinal_position - 1 AS cid,
                column_name AS name,
                data_type AS type,
                CASE WHEN is_nullable = 'NO' THEN 1 ELSE 0 END AS notnull,
                column_default AS dflt_value,
                0 AS pk
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = ?
            ORDER BY ordinal_position
            """,
            (pragma_match.group("table"),),
        )
    if "sqlite_master" not in stripped:
        return query, params
    rewritten = re.sub(
        r"SELECT\s+name\s+FROM\s+sqlite_master\s+WHERE\s+type\s*=\s*'table'\s+AND\s+name",
        "SELECT table_name AS name FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' AND table_name",
        stripped,
        flags=re.IGNORECASE,
    )
    return rewritten, params
