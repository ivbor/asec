from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .artifacts import now, write_artifact
from .audit import record_event
from .config import Config
from .constants import RESOLUTION_STRATEGIES
from .model_errors import MODEL_ERROR_CLASSES
from .models import ModelInvocationResultCreate


def create_model_invocation_result(
    conn: sqlite3.Connection,
    config: Config,
    invocation: ModelInvocationResultCreate,
    *,
    actor: str = "model_client",
) -> str:
    invocation.validate()
    if invocation.error_class not in MODEL_ERROR_CLASSES:
        raise ValueError(f"invalid model error_class: {invocation.error_class}")
    if invocation.resolution_strategy != "continue" and invocation.resolution_strategy not in RESOLUTION_STRATEGIES:
        raise ValueError(f"invalid resolution_strategy: {invocation.resolution_strategy}")
    invocation_id = str(uuid.uuid4())
    created_at = now()
    prompt_ref = _write_optional_artifact(
        conn,
        config,
        invocation.prompt,
        created_by=actor,
        project_id=invocation.project_id,
        task_id=invocation.task_id,
    )
    output_ref = _write_optional_artifact(
        conn,
        config,
        invocation.output,
        created_by=actor,
        project_id=invocation.project_id,
        task_id=invocation.task_id,
    )
    stderr_ref = _write_optional_artifact(
        conn,
        config,
        invocation.stderr,
        created_by=actor,
        project_id=invocation.project_id,
        task_id=invocation.task_id,
    )
    conn.execute(
        """
        INSERT INTO model_invocation_results
            (id, project_id, task_id, role, prompt_definition_id, model, exit_code,
             error_class, retryable, resolution_strategy, provider_error_code,
             prompt_ref, output_ref, stderr_ref, token_usage, metadata, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            invocation_id,
            invocation.project_id,
            invocation.task_id,
            invocation.role,
            invocation.prompt_definition_id,
            invocation.model,
            invocation.exit_code,
            invocation.error_class,
            int(invocation.retryable),
            invocation.resolution_strategy,
            invocation.provider_error_code,
            prompt_ref,
            output_ref,
            stderr_ref,
            json.dumps(invocation.token_usage, sort_keys=True) if invocation.token_usage is not None else None,
            json.dumps(invocation.metadata, sort_keys=True),
            created_at,
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="model_invocation.recorded",
        target_type="model_invocation_result",
        target_id=invocation_id,
        metadata={
            "project_id": invocation.project_id,
            "task_id": invocation.task_id,
            "role": invocation.role,
            "error_class": invocation.error_class,
            "retryable": invocation.retryable,
        },
    )
    return invocation_id


def get_model_invocation_result(conn: sqlite3.Connection, invocation_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM model_invocation_results WHERE id = ?", (invocation_id,)).fetchone()


def list_model_invocation_results(
    conn: sqlite3.Connection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    role: str | None = None,
    error_class: str | None = None,
) -> list[sqlite3.Row]:
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("project_id", project_id),
        ("task_id", task_id),
        ("role", role),
        ("error_class", error_class),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(
        conn.execute(
            f"SELECT * FROM model_invocation_results {where} ORDER BY created_at",
            params,
        ).fetchall()
    )


def _write_optional_artifact(
    conn: sqlite3.Connection,
    config: Config,
    content: str | dict[str, Any] | list[Any] | None,
    *,
    created_by: str,
    project_id: str | None,
    task_id: str | None,
) -> str | None:
    if content is None:
        return None
    return write_artifact(
        conn,
        config,
        "model_invocation",
        content,
        created_by=created_by,
        project_id=project_id,
        task_id=task_id,
    )
