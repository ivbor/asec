from __future__ import annotations

from typing import Any

from asec.decision_graph import Choice, execute_case_choice, get_case_projection, record_case_stop
from asec.model_clients.codex_cli import CodexCliClient
from asec.runtime.app import AppContext
from asec.storage.db import transaction

from . import parsing
from .errors import InvalidRequest
from .types import ApiResponse


async def case_step(app: AppContext, task_id: str, body: dict[str, Any]) -> ApiResponse:
    try:
        choice = Choice(parsing.required_body_string(body, "choice"))
    except ValueError as exc:
        raise InvalidRequest("choice is not supported") from exc
    model = parsing.body_string(body, "model")
    if choice in {Choice.IMPLEMENT, Choice.REPAIR} and not model:
        raise InvalidRequest("model is required for implement and repair")
    timeout = parsing.body_float(body, "model_timeout_seconds") or 300
    rounds = parsing.body_int(body, "max_tool_rounds") or 3
    if rounds < 1:
        raise InvalidRequest("max_tool_rounds must be at least 1")
    client = CodexCliClient(model=model, timeout_seconds=timeout) if model else None
    with app.connect() as conn, transaction(conn):
        result = await execute_case_choice(
            conn, app.config, task_id=task_id, choice_id=choice.value, client=client, max_tool_rounds=rounds,
        )
    return ApiResponse(200, {"choice": result.choice.value, "case": result.projection})


def case_stop(app: AppContext, task_id: str, body: dict[str, Any]) -> ApiResponse:
    with app.connect() as conn, transaction(conn):
        artifact_id = record_case_stop(
            conn, app.config, task_id=task_id, reason=parsing.required_body_string(body, "reason"),
            actor=parsing.body_string(body, "actor") or "operator",
        )
        return ApiResponse(200, {"stop_artifact_id": artifact_id, "case": get_case_projection(conn, app.config, task_id=task_id)})
