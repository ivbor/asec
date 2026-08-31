from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.prompts import (
    INSERT_PROMPT_DEFINITION,
    LIST_PROMPT_DEFINITIONS,
    SELECT_PROMPT_DEFINITION_BY_SOURCE_VERSION,
    UPDATE_PROMPT_SCHEMA_REFS,
)


def get_prompt_definition(conn: DatabaseConnection, *, source_path: str, version: str) -> Any | None:
    return conn.execute(SELECT_PROMPT_DEFINITION_BY_SOURCE_VERSION, (source_path, version)).fetchone()


def insert_prompt_definition(
    conn: DatabaseConnection,
    *,
    prompt_id: str,
    role: str,
    source_path: str,
    version: str,
    status: str,
    notes: str,
    created_at: str,
    input_schema_ref: str | None = None,
    output_schema_ref: str | None = None,
) -> None:
    conn.execute(
        INSERT_PROMPT_DEFINITION,
        (prompt_id, role, source_path, version, status, input_schema_ref, output_schema_ref, notes, created_at),
    )


def list_prompt_definitions(conn: DatabaseConnection) -> list[Any]:
    return list(conn.execute(LIST_PROMPT_DEFINITIONS).fetchall())


def update_prompt_schema_refs(
    conn: DatabaseConnection,
    *,
    prompt_id: str,
    input_schema_ref: str | None,
    output_schema_ref: str | None,
) -> None:
    conn.execute(UPDATE_PROMPT_SCHEMA_REFS, (input_schema_ref, output_schema_ref, prompt_id))
