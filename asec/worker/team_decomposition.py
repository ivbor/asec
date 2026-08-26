from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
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
    replan_decomposition_prompt,
)


def decompose_worker_team_task_with_model(
    conn: DatabaseConnection,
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
    specs, invocation_id, classification = _complete_validated_decomposition(
        conn,
        config,
        client=client,
        request=request,
        parent_task=task,
        max_internal_tasks=max_internal_tasks,
        actor=actor,
        trace_context=trace_context,
        operation="worker_team_decomposition",
    )
    if specs is None:
        raise ValueError(f"team lead decomposition failed validation: {classification.reason}")
    if classification.error_class != "none":
        raise ValueError(f"team lead decomposition model failed: {classification.reason}")
    return specs, invocation_id


def decompose_worker_team_package_with_model(
    conn: DatabaseConnection,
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
    specs, invocation_id, classification = _complete_validated_decomposition(
        conn,
        config,
        client=client,
        request=request,
        parent_task=PackageTaskView(task, package),
        max_internal_tasks=max_internal_tasks,
        actor=actor,
        trace_context=trace_context,
        operation="worker_team_package_decomposition",
        metadata={
            "engineering_team_plan_id": team_plan["id"],
            "engineering_team_package_id": package["id"],
        },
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


def replan_worker_team_with_model(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team: dict[str, Any],
    team_tasks: list[dict[str, Any]],
    retry_internal_task_ids: list[str],
    review: dict[str, Any],
    client: ModelClient,
    max_internal_tasks: int = DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
    actor: str = "team_lead",
) -> tuple[list[WorkerTeamTaskSpec], str]:
    task_id = str(worker_team["task_id"])
    task = team_repo.get_task(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    has_accepted_implementation = any(
        item.get("status") == "succeeded"
        and int((item.get("metadata") or {}).get("estimated_writes", 0) or 0) > 0
        for item in team_tasks
    )
    prompt = replan_decomposition_prompt(
        task,
        worker_team=worker_team,
        team_tasks=team_tasks,
        retry_internal_task_ids=retry_internal_task_ids,
        review=review,
        max_internal_tasks=max_internal_tasks,
    )
    invocation_id = str(uuid.uuid4())
    trace_context = TraceContext(project_id=task["project_id"], task_id=task_id).with_model_invocation(invocation_id)
    request = ModelRequest(
        prompt=prompt,
        system_prompt=TEAM_LEAD_SYSTEM_PROMPT,
        working_directory=str(config.root),
        metadata={
            "role": "team_lead",
            "task_id": task_id,
            "operation": "worker_team_replan",
            "worker_team_id": worker_team["id"],
        },
    )
    specs, invocation_id, classification = _complete_validated_decomposition(
        conn,
        config,
        client=client,
        request=request,
        parent_task=task,
        max_internal_tasks=max_internal_tasks,
        actor=actor,
        trace_context=trace_context,
        operation="worker_team_replan",
        metadata={
            "worker_team_id": worker_team["id"],
            "retry_internal_task_ids": retry_internal_task_ids,
            "allow_discovery_only": has_accepted_implementation,
        },
    )
    if specs is None:
        raise ValueError(f"team lead replan failed validation: {classification.reason}")
    if classification.error_class != "none":
        raise ValueError(f"team lead replan model failed: {classification.reason}")
    for spec in specs:
        spec.metadata.update(
            {
                "replanned": True,
                "replan_of_worker_team_id": worker_team["id"],
                "replan_retry_internal_task_ids": retry_internal_task_ids,
                "replan_model_invocation_id": invocation_id,
            }
        )
    return specs, invocation_id


def _complete_validated_decomposition(
    conn: DatabaseConnection,
    config: Config,
    *,
    client: ModelClient,
    request: ModelRequest,
    parent_task: sqlite3.Row,
    max_internal_tasks: int,
    actor: str,
    trace_context: TraceContext,
    operation: str,
    metadata: dict[str, Any] | None = None,
) -> tuple[list[WorkerTeamTaskSpec] | None, str, Any]:
    current_request = request
    extra_metadata = metadata or {}
    last_invocation_id = trace_context.model_invocation_id or str(uuid.uuid4())
    last_classification: Any = None
    specs: list[WorkerTeamTaskSpec] | None = None
    for attempt in range(1, 3):
        invocation_id = last_invocation_id if attempt == 1 else str(uuid.uuid4())
        attempt_trace_context = trace_context.with_model_invocation(invocation_id)
        response = _complete_team_lead_model_with_trace(
            conn,
            client,
            current_request,
            trace_context=attempt_trace_context,
            actor=actor,
            operation=operation,
        )
        specs, validation_error = parse_model_decomposition(
            response.content,
            parent_task=parent_task,
            max_internal_tasks=max_internal_tasks,
            allow_discovery_only=bool((metadata or {}).get("allow_discovery_only")),
        )
        classification = classify_model_response(response)
        if response.exit_code == 0 and validation_error is not None:
            classification = classification.__class__(
                error_class="schema_invalid",
                retryable=attempt == 1,
                resolution_strategy="reformulate_task",
                reason=validation_error,
            )
        create_model_invocation_result(
            conn,
            config,
            ModelInvocationResultCreate(
                role="team_lead",
                prompt=current_request.prompt,
                output=response.content,
                stderr=response.stderr,
                project_id=parent_task["project_id"],
                task_id=str(parent_task["id"]),
                model=response.model,
                token_usage=response.token_usage,
                duration_ms=response.duration_ms,
                exit_code=response.exit_code,
                error_class=classification.error_class,
                retryable=classification.retryable,
                resolution_strategy=classification.resolution_strategy,
                metadata={
                    **extra_metadata,
                    "model_error_reason": classification.reason,
                    "operation": operation,
                    "valid_decomposition": specs is not None,
                    "validation_attempt": attempt,
                },
            ),
            actor=actor,
            trace_context=attempt_trace_context,
            invocation_id=invocation_id,
        )
        last_invocation_id = invocation_id
        last_classification = classification
        if specs is not None or classification.error_class != "schema_invalid" or attempt == 2:
            break
        current_request = ModelRequest(
            prompt=_prompt_with_validation_feedback(current_request.prompt, classification.reason),
            system_prompt=current_request.system_prompt,
            working_directory=current_request.working_directory,
            metadata={**current_request.metadata, "validation_retry": True},
        )
    return specs, last_invocation_id, last_classification


def _prompt_with_validation_feedback(prompt: str, reason: str) -> str:
    try:
        payload = json.loads(prompt)
    except json.JSONDecodeError:
        return (
            f"{prompt}\n\nValidation feedback: {reason}\n"
            "Return corrected JSON only. Preserve the original output contract."
        )
    payload["validation_feedback"] = {
        "reason": reason,
        "instruction": (
            "Return corrected JSON only. Preserve the output contract. If the parent requires implementation, "
            "refactor, cleanup, or code changes, each replacement worker task must include inspect, decide, "
            "and implement-or-block responsibility rather than pure discovery."
        ),
    }
    return json.dumps(payload, indent=2, sort_keys=True)


def _complete_team_lead_model_with_trace(
    conn: DatabaseConnection,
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
        "worker_team_id": request.metadata.get("worker_team_id"),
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
    conn: DatabaseConnection,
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
