from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..model_clients.base import ModelClient, ModelRequest, ModelResponse
from ..model_clients.errors import classify_model_response
from ..model_clients.invocations import create_model_invocation_result
from ..model_clients.runtime_ledger import complete_model_with_runtime_ledger
from asec.model_clients.models import ModelInvocationResultCreate
from .storage.repositories import team_plans as team_plan_repo
from .team_plan_ledger import initial_coordination_ledger, update_coordination_ledger
from .team_plan_modeling import (
    ENGINEERING_LEAD_SYSTEM_PROMPT,
    parse_team_plan,
    team_plan_prompt,
)
from .team_plan_specs import EngineeringTeamPackageSpec
from .team_plan_views import package_dict, plan_dict
from ..tracing import TraceContext, TraceEventCreate, record_trace_event


class EngineeringTeamPlanModelError(ValueError):
    def __init__(
        self,
        reason: str,
        *,
        attempts: list[tuple[str, TraceContext, ModelInvocationResultCreate]],
        model_output: str,
    ) -> None:
        super().__init__(reason)
        self.attempts = attempts
        self.model_output = model_output


def record_engineering_team_plan_model_attempts(
    conn: DatabaseConnection,
    config: Config,
    exc: BaseException,
    *,
    actor: str,
) -> list[str]:
    attempts = getattr(exc, "attempts", None)
    if not isinstance(attempts, list):
        return []
    recorded: list[str] = []
    for item in attempts:
        if not isinstance(item, tuple) or len(item) != 3:
            continue
        invocation_id, trace_context, invocation = item
        if not isinstance(invocation_id, str) or not isinstance(invocation, ModelInvocationResultCreate):
            continue
        try:
            recorded.append(
                create_model_invocation_result(
                    conn,
                    config,
                    invocation,
                    actor=actor,
                    trace_context=trace_context,
                    invocation_id=invocation_id,
                )
            )
        except Exception:
            continue
    return recorded


async def ensure_engineering_team_plan(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    client: ModelClient,
    max_parallel_teams: int,
    actor: str = "engineering_lead",
) -> dict[str, Any]:
    existing = _active_team_plan(conn, task_id)
    if existing is not None:
        return existing
    if max_parallel_teams < 1:
        raise ValueError("max_parallel_teams must be at least 1")
    task = team_plan_repo.get_task(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    prompt = team_plan_prompt(task, max_parallel_teams=max_parallel_teams)
    invocation_id = str(uuid.uuid4())
    trace_context = TraceContext(project_id=task["project_id"], task_id=task_id).with_model_invocation(invocation_id)
    request = ModelRequest(
        prompt=prompt,
        system_prompt=ENGINEERING_LEAD_SYSTEM_PROMPT,
        working_directory=str(config.root),
        metadata={"role": "engineering_lead", "task_id": task_id, "operation": "engineering_team_plan"},
    )
    response = await _complete_engineering_lead_model_with_trace(
        conn,
        config,
        client,
        request,
        trace_context=trace_context,
        actor=actor,
        operation="engineering_team_plan",
    )
    specs, rationale, validation_error = parse_team_plan(
        response.content,
        parent_task=task,
        max_parallel_teams=max_parallel_teams,
    )
    classification = classify_model_response(response)
    if response.exit_code == 0 and validation_error is not None:
        classification = classification.__class__(
            error_class="schema_invalid",
            retryable=False,
            resolution_strategy="reformulate_task",
            reason=validation_error,
        )
    invocation = ModelInvocationResultCreate(
        role="engineering_lead",
        prompt=prompt,
        output=response.content,
        stderr=response.stderr,
        project_id=task["project_id"],
        task_id=task_id,
        model=response.model,
        token_usage=response.token_usage,
        duration_ms=response.duration_ms,
        exit_code=response.exit_code,
        error_class=classification.error_class,
        retryable=classification.retryable,
        resolution_strategy=classification.resolution_strategy,
        metadata={
            "model_error_reason": classification.reason,
            "operation": "engineering_team_plan",
            "valid_team_plan": specs is not None,
        },
    )
    create_model_invocation_result(
        conn,
        config,
        invocation,
        actor=actor,
        invocation_id=invocation_id,
        trace_context=trace_context,
    )
    if specs is None:
        raise EngineeringTeamPlanModelError(
            f"engineering team plan failed validation: {classification.reason}",
            attempts=[(invocation_id, trace_context, invocation)],
            model_output=response.content,
        )
    if classification.error_class != "none":
        raise ValueError(f"engineering team plan model failed: {classification.reason}")
    plan_id = _create_team_plan(
        conn,
        config,
        task=task,
        specs=specs,
        rationale=rationale,
        max_parallel_teams=max_parallel_teams,
        model_invocation_id=invocation_id,
        actor=actor,
    )
    return get_engineering_team_plan(conn, plan_id)


async def _complete_engineering_lead_model_with_trace(
    conn: DatabaseConnection,
    config: Config,
    client: ModelClient,
    request: ModelRequest,
    *,
    trace_context: TraceContext,
    actor: str,
    operation: str,
) -> ModelResponse:
    metadata = {
        "role": request.metadata.get("role"),
        "task_id": request.metadata.get("task_id"),
        "operation": operation,
    }
    return await complete_model_with_runtime_ledger(
        conn,
        config,
        client,
        request,
        context=trace_context,
        actor=actor,
        role="engineering_lead",
        operation=operation,
        source="model.engineering_lead",
        fallback_model="engineering-lead-client",
        metadata=metadata,
    )


def _record_engineering_lead_model_trace_event(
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
            source="model.engineering_lead",
            summary=summary,
            context=context,
            target_type="model_invocation_result",
            target_id=context.model_invocation_id,
            status=status,
            metadata={key: value for key, value in metadata.items() if value is not None},
        ),
    )


def list_ready_team_packages(
    conn: DatabaseConnection,
    engineering_team_plan_id: str,
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    rows = team_plan_repo.list_team_plan_packages(conn, engineering_team_plan_id)
    completed_titles = {row["title"] for row in rows if row["status"] == "succeeded"}
    ready: list[dict[str, Any]] = []
    for row in rows:
        if row["status"] != "pending":
            continue
        dependencies = json.loads(row["dependencies"])
        if all(dependency in completed_titles for dependency in dependencies):
            ready.append(package_dict(row))
            if limit is not None and len(ready) >= limit:
                break
    return ready


def mark_team_package_started(
    conn: DatabaseConnection,
    config: Config,
    *,
    package_id: str,
    worker_team_id: str,
    actor: str = "engineering_lead",
) -> None:
    package = team_plan_repo.get_team_plan_package(conn, package_id)
    if package is None:
        raise ValueError(f"engineering team package not found: {package_id}")
    _lock_engineering_team_plan(conn, config, package["engineering_team_plan_id"])
    team_plan_repo.mark_team_plan_package_started(conn, package_id=package_id, worker_team_id=worker_team_id)
    update_coordination_ledger(
        conn,
        package["engineering_team_plan_id"],
        package_id=package_id,
        status="running",
        worker_team_id=worker_team_id,
    )
    _update_plan_status(conn, package["engineering_team_plan_id"])
    record_event(
        conn,
        config,
        actor=actor,
        event_type="engineering_team_package.started",
        target_type="engineering_team_package",
        target_id=package_id,
        metadata={"worker_team_id": worker_team_id, "task_id": package["task_id"]},
    )


def mark_team_package_completed(
    conn: DatabaseConnection,
    config: Config,
    *,
    package_id: str,
    status: str,
    result_ref: str | None = None,
    blocker: str | None = None,
    actor: str = "engineering_lead",
) -> None:
    if status not in {"succeeded", "blocked", "failed"}:
        raise ValueError(f"invalid engineering team package terminal status: {status}")
    package = team_plan_repo.get_team_plan_package(conn, package_id)
    if package is None:
        raise ValueError(f"engineering team package not found: {package_id}")
    _lock_engineering_team_plan(conn, config, package["engineering_team_plan_id"])
    team_plan_repo.update_team_plan_package_status(conn, package_id=package_id, status=status)
    update_coordination_ledger(
        conn,
        package["engineering_team_plan_id"],
        package_id=package_id,
        status=status,
        worker_team_id=package["worker_team_id"],
        result_ref=result_ref,
        blocker=blocker,
    )
    _update_plan_status(conn, package["engineering_team_plan_id"])
    record_event(
        conn,
        config,
        actor=actor,
        event_type="engineering_team_package.completed",
        target_type="engineering_team_package",
        target_id=package_id,
        metadata={"status": status, "task_id": package["task_id"]},
    )


def _lock_engineering_team_plan(conn: DatabaseConnection, config: Config, plan_id: str) -> None:
    if config.database.active_backend != "postgresql":
        return
    row = team_plan_repo.lock_team_plan(conn, plan_id)
    if row is None:
        raise ValueError(f"engineering team plan not found: {plan_id}")


def get_engineering_team_plan(conn: DatabaseConnection, plan_id: str) -> dict[str, Any]:
    row = team_plan_repo.get_team_plan(conn, plan_id)
    if row is None:
        raise ValueError(f"engineering team plan not found: {plan_id}")
    packages = team_plan_repo.list_team_plan_packages(conn, plan_id)
    plan = plan_dict(row)
    plan["packages"] = [package_dict(package) for package in packages]
    return plan


def _active_team_plan(conn: DatabaseConnection, task_id: str) -> dict[str, Any] | None:
    row = team_plan_repo.get_active_team_plan(conn, task_id)
    return get_engineering_team_plan(conn, row["id"]) if row is not None else None


def _create_team_plan(
    conn: DatabaseConnection,
    config: Config,
    *,
    task: sqlite3.Row,
    specs: list[EngineeringTeamPackageSpec],
    rationale: str,
    max_parallel_teams: int,
    model_invocation_id: str,
    actor: str,
) -> str:
    plan_id = str(uuid.uuid4())
    timestamp = now()
    package_rows = [(str(uuid.uuid4()), spec) for spec in specs]
    metadata = {
        "coordination_ledger": initial_coordination_ledger(
            task=task,
            package_rows=package_rows,
            max_parallel_teams=max_parallel_teams,
        )
    }
    team_plan_repo.insert_team_plan(
        conn,
        plan_id=plan_id,
        task_id=task["id"],
        project_id=task["project_id"],
        status="created",
        rationale=rationale,
        max_parallel_teams=max_parallel_teams,
        created_by=actor,
        model_invocation_id=model_invocation_id,
        created_at=timestamp,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    for sequence, (package_id, spec) in enumerate(package_rows, start=1):
        team_plan_repo.insert_team_plan_package(
            conn,
            package_id=package_id,
            engineering_team_plan_id=plan_id,
            task_id=task["id"],
            project_id=task["project_id"],
            sequence=sequence,
            title=spec.title,
            goal=spec.goal,
            owned_paths_json=json.dumps(spec.owned_paths),
            acceptance_criteria_json=json.dumps(spec.acceptance_criteria),
            test_expectations_json=json.dumps(spec.test_expectations),
            dependencies_json=json.dumps(spec.dependencies),
            team_lead_role=spec.team_lead_role,
            status="pending",
            worker_team_id=None,
            created_at=timestamp,
            metadata_json=json.dumps(spec.metadata, sort_keys=True),
        )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="engineering_team_plan.created",
        target_type="engineering_team_plan",
        target_id=plan_id,
        metadata={"task_id": task["id"], "package_count": len(specs), "model_invocation_id": model_invocation_id},
    )
    return plan_id


def _update_plan_status(conn: DatabaseConnection, plan_id: str) -> None:
    rows = team_plan_repo.list_team_plan_package_statuses(conn, plan_id)
    statuses = {row["status"] for row in rows}
    if statuses and statuses <= {"succeeded"}:
        status = "succeeded"
    elif statuses & {"blocked", "failed"}:
        status = "blocked" if "blocked" in statuses else "failed"
    elif "running" in statuses:
        status = "running"
    else:
        status = "created"
    team_plan_repo.update_team_plan_status(conn, plan_id=plan_id, status=status)
