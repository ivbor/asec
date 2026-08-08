from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from asec.model_clients.models import ModelInvocationResultCreate

from ..model_clients.base import ModelClient, ModelRequest
from ..model_clients.errors import classify_model_response
from ..model_clients.invocations import create_model_invocation_result
from ..runtime.config import Config
from ..tracing import TraceContext, TraceEventCreate, record_trace_event
from .storage.repositories import worker_teams as team_repo
from .team_specs import (
    DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
    WorkerTeamTaskSpec,
)
from .team_decomposition_parser import PackageTaskView, parse_model_decomposition
from .team_decomposition_prompts import (
    TEAM_LEAD_SYSTEM_PROMPT,
    decomposition_prompt,
    package_decomposition_prompt,
)


def decompose_worker_team_task_with_model(
    conn: sqlite3.Connection,
    config: Config,
    *,
    task_id: str,
    client: ModelClient,
    max_internal_tasks: int = DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
    actor: str = "team_lead",
) -> tuple[list[WorkerTeamTaskSpec], str]:
    task = team_repo.get_task(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    prompt = decomposition_prompt(task, max_internal_tasks=max_internal_tasks)
    invocation_id = str(uuid.uuid4())
    trace_context = TraceContext(project_id=task["project_id"], task_id=task_id).with_model_invocation(invocation_id)
    request = ModelRequest(
        prompt=prompt,
        system_prompt=TEAM_LEAD_SYSTEM_PROMPT,
        working_directory=str(config.root),
        metadata={"role": "team_lead", "task_id": task_id, "operation": "worker_team_decomposition"},
    )
    response = _complete_team_lead_model_with_trace(
        conn,
        client,
        request,
        trace_context=trace_context,
        actor=actor,
        operation="worker_team_decomposition",
    )
    specs, validation_error = parse_model_decomposition(
        response.content,
        parent_task=task,
        max_internal_tasks=max_internal_tasks,
    )
    classification = classify_model_response(response)
    if response.exit_code == 0 and validation_error is not None:
        classification = classification.__class__(
            error_class="schema_invalid",
            retryable=False,
            resolution_strategy="reformulate_task",
            reason=validation_error,
        )
    invocation_id = create_model_invocation_result(
        conn,
        config,
        ModelInvocationResultCreate(
            role="team_lead",
            prompt=prompt,
            output=response.content,
            stderr=response.stderr,
            project_id=task["project_id"],
            task_id=task_id,
            model=response.model,
            token_usage=response.token_usage,
            exit_code=response.exit_code,
            error_class=classification.error_class,
            retryable=classification.retryable,
            resolution_strategy=classification.resolution_strategy,
            metadata={
                "model_error_reason": classification.reason,
                "operation": "worker_team_decomposition",
                "valid_decomposition": specs is not None,
            },
        ),
        actor=actor,
        trace_context=trace_context,
        invocation_id=invocation_id,
    )
    if specs is None:
        raise ValueError(f"team lead decomposition failed validation: {classification.reason}")
    if classification.error_class != "none":
        raise ValueError(f"team lead decomposition model failed: {classification.reason}")
    return specs, invocation_id


def decompose_worker_team_package_with_model(
    conn: sqlite3.Connection,
    config: Config,
    *,
    task_id: str,
    package: dict[str, Any],
    team_plan: dict[str, Any],
    client: ModelClient,
    max_internal_tasks: int = DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
    actor: str = "team_lead",
) -> tuple[list[WorkerTeamTaskSpec], str]:
    task = team_repo.get_task(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    prompt = package_decomposition_prompt(task, package=package, team_plan=team_plan, max_internal_tasks=max_internal_tasks)
    invocation_id = str(uuid.uuid4())
    trace_context = TraceContext(project_id=task["project_id"], task_id=task_id).with_model_invocation(invocation_id)
    request = ModelRequest(
        prompt=prompt,
        system_prompt=TEAM_LEAD_SYSTEM_PROMPT,
        working_directory=str(config.root),
        metadata={
            "role": "team_lead",
            "task_id": task_id,
            "operation": "worker_team_package_decomposition",
            "engineering_team_plan_id": team_plan["id"],
            "engineering_team_package_id": package["id"],
        },
    )
    response = _complete_team_lead_model_with_trace(
        conn,
        client,
        request,
        trace_context=trace_context,
        actor=actor,
        operation="worker_team_package_decomposition",
    )
    specs, validation_error = parse_model_decomposition(
        response.content,
        parent_task=PackageTaskView(task, package),
        max_internal_tasks=max_internal_tasks,
    )
    classification = classify_model_response(response)
    if response.exit_code == 0 and validation_error is not None:
        classification = classification.__class__(
            error_class="schema_invalid",
            retryable=False,
            resolution_strategy="reformulate_task",
            reason=validation_error,
        )
    invocation_id = create_model_invocation_result(
        conn,
        config,
        ModelInvocationResultCreate(
            role="team_lead",
            prompt=prompt,
            output=response.content,
            stderr=response.stderr,
            project_id=task["project_id"],
            task_id=task_id,
            model=response.model,
            token_usage=response.token_usage,
            exit_code=response.exit_code,
            error_class=classification.error_class,
            retryable=classification.retryable,
            resolution_strategy=classification.resolution_strategy,
            metadata={
                "model_error_reason": classification.reason,
                "operation": "worker_team_package_decomposition",
                "valid_decomposition": specs is not None,
                "engineering_team_plan_id": team_plan["id"],
                "engineering_team_package_id": package["id"],
            },
        ),
        actor=actor,
        trace_context=trace_context,
        invocation_id=invocation_id,
    )
    if specs is None:
        raise ValueError(f"team lead package decomposition failed validation: {classification.reason}")
    if classification.error_class != "none":
        raise ValueError(f"team lead package decomposition model failed: {classification.reason}")
    package_metadata = package.get("metadata", {})
    for spec in specs:
        spec.metadata.update(
            {
                "engineering_team_plan_id": team_plan["id"],
                "engineering_team_package_id": package["id"],
                "package_sequence": package["sequence"],
                "package_title": package["title"],
                "package_estimated_worker_slices": package_metadata.get("estimated_worker_slices"),
            }
        )
    return specs, invocation_id


def _complete_team_lead_model_with_trace(
    conn: sqlite3.Connection,
    client: ModelClient,
    request: ModelRequest,
    *,
    trace_context: TraceContext,
    actor: str,
    operation: str,
) -> Any:
    metadata = {
        "role": request.metadata.get("role"),
        "task_id": request.metadata.get("task_id"),
        "operation": operation,
        "engineering_team_plan_id": request.metadata.get("engineering_team_plan_id"),
        "engineering_team_package_id": request.metadata.get("engineering_team_package_id"),
    }
    _record_team_lead_model_trace_event(
        conn,
        "model.invocation.requested",
        context=trace_context,
        actor=actor,
        summary=f"Team lead model invocation requested for {operation}",
        status="requested",
        metadata=metadata,
    )
    _record_team_lead_model_trace_event(
        conn,
        "model.invocation.started",
        context=trace_context,
        actor=actor,
        summary=f"Team lead model invocation started for {operation}",
        status="started",
        metadata=metadata,
    )
    try:
        return client.complete(request)
    except Exception as exc:
        from ..model_clients.base import ModelResponse

        return ModelResponse(
            content="",
            exit_code=1,
            stderr=f"{type(exc).__name__}: {exc}",
            model="team-lead-client",
        )


def _record_team_lead_model_trace_event(
    conn: sqlite3.Connection,
    event_type: str,
    *,
    context: TraceContext,
    actor: str,
    summary: str,
    status: str,
    metadata: dict[str, Any],
) -> None:
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type=event_type,
            actor=actor,
            source="model.team_lead",
            summary=summary,
            context=context,
            target_type="model_invocation_result",
            target_id=context.model_invocation_id,
            status=status,
            metadata={key: value for key, value in metadata.items() if value is not None},
        ),
    )


