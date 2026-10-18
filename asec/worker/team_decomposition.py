from __future__ import annotations

from asec.storage.types import DatabaseConnection

import asyncio
import json
import os
import sqlite3
import time
import uuid
from typing import Any

from asec.model_clients.models import ModelInvocationResultCreate
from asec.model_clients.runtime_ledger import (
    interruption_debug_metadata,
    model_request_debug_metadata,
    record_model_call_runtime_log,
    recovery_payload_from_metadata,
)

from ..model_clients.base import ModelClient, ModelRequest
from ..model_clients.errors import classify_model_response
from ..model_clients.invocations import create_model_invocation_result
from ..model_clients.selection import suggest_model_selection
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
from .parent_contract_ledger import replan_acceptance_id_map, replan_acceptance_texts


class ParentTaskSplitRequiredError(ValueError):
    def __init__(self, reason: str, *, model_output: str) -> None:
        super().__init__(reason)
        self.model_output = model_output


class TeamDecompositionModelError(ValueError):
    def __init__(
        self,
        reason: str,
        *,
        attempts: list[tuple[str, TraceContext, ModelInvocationResultCreate]],
        operation: str | None = None,
        worker_team_id: str | None = None,
        retry_internal_task_ids: list[str] | None = None,
    ) -> None:
        super().__init__(reason)
        self.attempts = attempts
        self.operation = operation
        self.worker_team_id = worker_team_id
        self.retry_internal_task_ids = retry_internal_task_ids or []


def record_decomposition_model_attempts(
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


async def decompose_worker_team_task_with_model(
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
        **_team_lead_model_request_selection(
            task,
            operation="worker_team_decomposition",
            metadata={"role": "team_lead", "task_id": task_id, "operation": "worker_team_decomposition"},
        ),
    )
    specs, invocation_id, classification, model_output, telemetry_attempts = await _complete_validated_decomposition(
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
        if str(classification.reason).startswith("requires_further_parent_split:"):
            raise ParentTaskSplitRequiredError(classification.reason, model_output=model_output)
        raise TeamDecompositionModelError(
            f"team lead decomposition failed validation: {classification.reason}",
            attempts=telemetry_attempts,
        )
    if classification.error_class != "none":
        raise ValueError(f"team lead decomposition model failed: {classification.reason}")
    return specs, invocation_id


class ReplanTaskView:
    def __init__(self, task: sqlite3.Row, *, acceptance_criteria: list[str], acceptance_id_map: dict[str, str]) -> None:
        self._task = task
        self._acceptance_criteria = acceptance_criteria
        self._acceptance_id_map = acceptance_id_map

    def __getitem__(self, key: str) -> Any:
        if key == "acceptance_criteria" and self._acceptance_criteria:
            return json.dumps(self._acceptance_criteria)
        if key == "metadata" and self._acceptance_id_map:
            try:
                metadata = json.loads(self._task["metadata"])
            except (IndexError, KeyError, TypeError, json.JSONDecodeError):
                metadata = {}
            metadata = metadata if isinstance(metadata, dict) else {}
            metadata["parent_acceptance_id_map"] = dict(self._acceptance_id_map)
            return json.dumps(metadata, sort_keys=True)
        return self._task[key]


def _replan_acceptance_contract(
    review: dict[str, Any],
    *,
    retry_internal_task_ids: list[str],
    team_tasks: list[dict[str, Any]],
) -> tuple[list[str], dict[str, str]]:
    acceptance = replan_acceptance_texts(review, retry_internal_task_ids)
    id_map = replan_acceptance_id_map(review, retry_internal_task_ids)
    if acceptance:
        return acceptance, id_map
    retry_ids = {str(task_id) for task_id in retry_internal_task_ids}
    acceptance = []
    id_map = {}
    for task in team_tasks:
        if str(task.get("id")) not in retry_ids:
            continue
        metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
        contract = metadata.get("validation_contract") if isinstance(metadata.get("validation_contract"), dict) else {}
        owned = contract.get("parent_acceptance_owned")
        owned_ids = contract.get("parent_acceptance_owned_ids")
        owned_list = [str(item) for item in owned] if isinstance(owned, list) else []
        owned_id_list = [str(item) for item in owned_ids] if isinstance(owned_ids, list) else []
        for index, criterion in enumerate(owned_list):
            if not criterion.strip() or criterion in acceptance:
                continue
            acceptance.append(criterion)
            if index < len(owned_id_list) and owned_id_list[index].strip():
                id_map[criterion] = owned_id_list[index]
    return acceptance, id_map


def _team_lead_model_request_selection(
    task: sqlite3.Row,
    *,
    operation: str,
    metadata: dict[str, str],
    package: dict[str, Any] | None = None,
    review: dict[str, Any] | None = None,
    team_tasks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    selection = suggest_model_selection(
        _team_lead_model_selection_text(
            task,
            operation=operation,
            package=package,
            review=review,
            team_tasks=team_tasks,
        ),
        available_models=_available_parent_models_from_env(),
    )
    selected_metadata = {
        **metadata,
        "model_tier": selection.model_tier,
        "reasoning_effort": selection.reasoning_effort,
        "model_selection_confidence": f"{selection.confidence:.2f}",
        "model_selection_score": str(selection.signal_score),
        "model_selection_reasons": "; ".join(selection.reasons),
    }
    if selection.model is not None:
        selected_metadata["selected_model"] = selection.model
    return {
        "metadata": selected_metadata,
        "model": selection.model,
        "reasoning_effort": selection.reasoning_effort,
    }


def _available_parent_models_from_env() -> dict[str, str]:
    models = {}
    for tier in ("fast", "balanced", "deep"):
        value = os.environ.get(f"ASEC_MODEL_{tier.upper()}")
        if isinstance(value, str) and value.strip():
            models[tier] = value.strip()
    return models


def _team_lead_model_selection_text(
    task: sqlite3.Row,
    *,
    operation: str,
    package: dict[str, Any] | None = None,
    review: dict[str, Any] | None = None,
    team_tasks: list[dict[str, Any]] | None = None,
) -> str:
    parts = [
        operation,
        _row_text(task, "title"),
        _row_text(task, "goal"),
        " ".join(_row_json_list(task, "owned_paths")),
        " ".join(_row_json_list(task, "acceptance_criteria")),
        " ".join(_row_json_list(task, "test_expectations")),
    ]
    if package:
        parts.extend(
            [
                str(package.get("title") or ""),
                str(package.get("goal") or ""),
                " ".join(str(item) for item in package.get("acceptance_criteria", []) if str(item).strip())
                if isinstance(package.get("acceptance_criteria"), list)
                else "",
            ]
        )
    if review:
        parts.extend([str(review.get("recommended_action") or ""), str(review.get("reason") or "")])
    if team_tasks:
        for team_task in team_tasks:
            parts.extend(
                [
                    str(team_task.get("title") or ""),
                    str(team_task.get("goal") or ""),
                    str(team_task.get("blocker") or ""),
                    " ".join(str(item) for item in team_task.get("acceptance_criteria", []) if str(item).strip())
                    if isinstance(team_task.get("acceptance_criteria"), list)
                    else "",
                ]
            )
    return " ".join(part for part in parts if part)


def _row_text(row: sqlite3.Row, key: str) -> str:
    try:
        value = row[key]
    except (IndexError, KeyError):
        return ""
    return str(value or "")


def _row_json_list(row: sqlite3.Row, key: str) -> list[str]:
    try:
        value = row[key]
    except (IndexError, KeyError):
        return []
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return [value]
        value = parsed
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


async def decompose_worker_team_package_with_model(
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
        **_team_lead_model_request_selection(
            task,
            operation="worker_team_package_decomposition",
            package=package,
            metadata={
                "role": "team_lead",
                "task_id": task_id,
                "operation": "worker_team_package_decomposition",
                "engineering_team_plan_id": team_plan["id"],
                "engineering_team_package_id": package["id"],
            },
        ),
    )
    specs, invocation_id, classification, model_output, telemetry_attempts = await _complete_validated_decomposition(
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
        if str(classification.reason).startswith("requires_further_parent_split:"):
            raise ParentTaskSplitRequiredError(classification.reason, model_output=model_output)
        raise TeamDecompositionModelError(
            f"team lead package decomposition failed validation: {classification.reason}",
            attempts=telemetry_attempts,
        )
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


async def replan_worker_team_with_model(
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
        **_team_lead_model_request_selection(
            task,
            operation="worker_team_replan",
            review=review,
            team_tasks=team_tasks,
            metadata={
                "role": "team_lead",
                "task_id": task_id,
                "operation": "worker_team_replan",
                "worker_team_id": worker_team["id"],
            },
        ),
    )
    replan_acceptance, replan_id_map = _replan_acceptance_contract(
        review,
        retry_internal_task_ids=retry_internal_task_ids,
        team_tasks=team_tasks,
    )
    replan_parent_task = ReplanTaskView(task, acceptance_criteria=replan_acceptance, acceptance_id_map=replan_id_map)
    specs, invocation_id, classification, model_output, telemetry_attempts = await _complete_validated_decomposition(
        conn,
        config,
        client=client,
        request=request,
        parent_task=replan_parent_task,
        max_internal_tasks=max_internal_tasks,
        actor=actor,
        trace_context=trace_context,
        operation="worker_team_replan",
        metadata={
            "worker_team_id": worker_team["id"],
            "retry_internal_task_ids": retry_internal_task_ids,
            "allow_discovery_only": has_accepted_implementation,
            "allowed_external_dependency_titles": _replan_external_dependency_titles(
                team_tasks,
                retry_internal_task_ids=retry_internal_task_ids,
            ),
        },
    )
    if specs is None:
        if str(classification.reason).startswith("requires_further_parent_split:"):
            raise ParentTaskSplitRequiredError(classification.reason, model_output=model_output)
        raise TeamDecompositionModelError(
            f"team lead replan failed validation: {classification.reason}",
            attempts=telemetry_attempts,
            operation="worker_team_replan",
            worker_team_id=str(worker_team["id"]),
            retry_internal_task_ids=retry_internal_task_ids,
        )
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


async def _complete_validated_decomposition(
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
) -> tuple[
    list[WorkerTeamTaskSpec] | None,
    str,
    Any,
    str,
    list[tuple[str, TraceContext, ModelInvocationResultCreate]],
]:
    current_request = request
    extra_metadata = metadata or {}
    last_invocation_id = trace_context.model_invocation_id or str(uuid.uuid4())
    last_classification: Any = None
    last_model_output = ""
    telemetry_attempts: list[tuple[str, TraceContext, ModelInvocationResultCreate]] = []
    specs: list[WorkerTeamTaskSpec] | None = None
    for attempt in range(1, 3):
        invocation_id = last_invocation_id if attempt == 1 else str(uuid.uuid4())
        attempt_trace_context = trace_context.with_model_invocation(invocation_id)
        response = await _complete_team_lead_model_with_trace(
            conn,
            config,
            client,
            current_request,
            trace_context=attempt_trace_context,
            actor=actor,
            operation=operation,
        )
        last_model_output = response.content
        specs, validation_error = parse_model_decomposition(
            response.content,
            parent_task=parent_task,
            max_internal_tasks=max_internal_tasks,
            allow_discovery_only=bool((metadata or {}).get("allow_discovery_only")),
            allowed_external_dependency_titles=_string_list((metadata or {}).get("allowed_external_dependency_titles")),
        )
        classification = classify_model_response(response)
        if response.exit_code == 0 and validation_error is not None:
            if str(validation_error).startswith("requires_further_parent_split:"):
                # A bounded parent split is a valid control-flow response, not
                # malformed decomposition JSON that needs a corrective retry.
                classification = classification.__class__(
                    error_class="none",
                    retryable=False,
                    resolution_strategy="continue",
                    reason=validation_error,
                )
            else:
                classification = classification.__class__(
                    error_class="schema_invalid",
                    retryable=attempt == 1,
                    resolution_strategy="reformulate_task",
                    reason=validation_error,
                )
        invocation = ModelInvocationResultCreate(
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
                "model_tier": current_request.metadata.get("model_tier"),
                "reasoning_effort": current_request.metadata.get("reasoning_effort"),
                "selected_model": current_request.metadata.get("selected_model"),
                "model_selection_confidence": current_request.metadata.get("model_selection_confidence"),
                "model_selection_score": current_request.metadata.get("model_selection_score"),
                "model_selection_reasons": current_request.metadata.get("model_selection_reasons"),
                "model_error_reason": classification.reason,
                "operation": operation,
                "valid_decomposition": specs is not None,
                "validation_attempt": attempt,
            },
        )
        telemetry_attempts.append((invocation_id, attempt_trace_context, invocation))
        create_model_invocation_result(
            conn,
            config,
            invocation,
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
            model=current_request.model,
            reasoning_effort=current_request.reasoning_effort,
        )
    return specs, last_invocation_id, last_classification, last_model_output, telemetry_attempts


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
        "instruction": _validation_feedback_instruction(reason),
    }
    return json.dumps(payload, indent=2, sort_keys=True)


def _replan_external_dependency_titles(
    team_tasks: list[dict[str, Any]],
    *,
    retry_internal_task_ids: list[str],
) -> list[str]:
    retry_ids = {str(task_id) for task_id in retry_internal_task_ids}
    titles: list[str] = []
    for task in team_tasks:
        if str(task.get("id")) in retry_ids:
            continue
        status = str(task.get("status") or "")
        blocker = str(task.get("blocker") or "")
        if status not in {"pending", "running", "succeeded"}:
            continue
        if blocker.startswith("superseded by team-lead replan"):
            continue
        title = str(task.get("title") or "").strip()
        if title:
            titles.append(title)
    return titles


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _validation_feedback_instruction(reason: str) -> str:
    base = (
        "Return corrected JSON only. Preserve the output contract. If the parent requires implementation, "
        "refactor, cleanup, or code changes, each replacement worker task must include inspect, decide, "
        "and implement-or-block responsibility rather than pure discovery."
    )
    if "parent acceptance criteria are not owned by any implementation slice" not in reason:
        return base
    missing = reason.split(":", 1)[1].strip() if ":" in reason else ""
    return (
        f"{base} The previous output was rejected because these parent acceptance criteria were unowned: "
        f"{missing}. The corrected output must assign every listed criterion to one or more implementation "
        "tasks by including it in each task acceptance_criteria and in metadata.validation_contract."
        "parent_acceptance_owned, with focused_validation/test_expectations proving that criterion. "
        "Do not return a validation-only or discovery-only task for these missing criteria unless a separate "
        "implementation task owns the same parent acceptance item."
    )


async def _complete_team_lead_model_with_trace(
    conn: DatabaseConnection,
    config: Config,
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
        **model_request_debug_metadata(request),
        "engineering_team_plan_id": request.metadata.get("engineering_team_plan_id"),
        "engineering_team_package_id": request.metadata.get("engineering_team_package_id"),
        "worker_team_id": request.metadata.get("worker_team_id"),
        "model_tier": request.metadata.get("model_tier"),
        "reasoning_effort": request.metadata.get("reasoning_effort"),
        "selected_model": request.metadata.get("selected_model"),
        "model_selection_confidence": request.metadata.get("model_selection_confidence"),
        "model_selection_score": request.metadata.get("model_selection_score"),
        "model_selection_reasons": request.metadata.get("model_selection_reasons"),
    }
    _commit_before_runtime_log(conn)
    record_model_call_runtime_log(
        config,
        context=trace_context,
        role="team_lead",
        action_type=f"{operation}_requested",
        status="requested",
        summary=f"Team lead model invocation requested for {operation}",
        actor=actor,
        metadata=metadata,
    )
    _commit_before_runtime_log(conn)
    record_model_call_runtime_log(
        config,
        context=trace_context,
        role="team_lead",
        action_type=f"{operation}_started",
        status="started",
        summary=f"Team lead model invocation started for {operation}",
        actor=actor,
        metadata=metadata,
    )
    started = time.monotonic()
    heartbeat_state: dict[str, Any] = {"count": 0, "last_elapsed_seconds": None, "last_at_monotonic": None}
    heartbeat_task = _start_team_lead_model_heartbeat(
        conn,
        context=trace_context,
        actor=actor,
        operation=operation,
        metadata=metadata,
        started=started,
        config=config,
        heartbeat_state=heartbeat_state,
    )
    try:
        response = await client.complete(request)
    except Exception as exc:
        from ..model_clients.base import ModelResponse

        response = ModelResponse(
            content="",
            exit_code=1,
            stderr=f"{type(exc).__name__}: {exc}",
            model="team-lead-client",
        )
    except BaseException as exc:
        interrupted_metadata = {
            **metadata,
            "execution_phase": "team_lead_model_call",
            **interruption_debug_metadata(
                exc,
                started=started,
                heartbeat_state=heartbeat_state,
                result_persisted=False,
                recommended_recovery_action="retry_team_lead_model_invocation",
            ),
        }
        _commit_before_runtime_log(conn)
        record_model_call_runtime_log(
            config,
            context=trace_context,
            role="team_lead",
            action_type=f"{operation}_interrupted",
            status="interrupted",
            summary=f"Team lead model invocation interrupted for {operation}",
            actor=actor,
            metadata=interrupted_metadata,
            started=started,
            payload=recovery_payload_from_metadata(interrupted_metadata),
        )
        _record_team_lead_model_trace_event(
            conn,
            "execution.snapshot",
            context=trace_context,
            actor=actor,
            summary=f"Team lead model invocation interrupted for {operation}",
            status="interrupted",
            metadata=interrupted_metadata,
        )
        raise
    finally:
        if heartbeat_task is not None:
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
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
    _commit_before_runtime_log(conn)
    record_model_call_runtime_log(
        config,
        context=trace_context,
        role="team_lead",
        action_type=f"{operation}_finished",
        status="finished" if response.exit_code == 0 else "failed",
        summary=f"Team lead model invocation finished for {operation}",
        actor=actor,
        metadata={**metadata, "exit_code": response.exit_code},
        started=started,
    )
    return response


def _commit_before_runtime_log(conn: DatabaseConnection) -> None:
    """Release a local SQLite writer transaction before the ledger opens its own connection."""
    if conn.in_transaction:
        conn.commit()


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
    _commit_best_effort(conn)


def _start_team_lead_model_heartbeat(
    conn: DatabaseConnection,
    *,
    config: Config,
    context: TraceContext,
    actor: str,
    operation: str,
    metadata: dict[str, Any],
    started: float,
    heartbeat_state: dict[str, Any],
) -> asyncio.Task[None] | None:
    interval = _team_lead_heartbeat_interval_seconds()
    if interval is None:
        return None
    return asyncio.create_task(
        _team_lead_model_heartbeat_loop(
            conn,
            context=context,
            actor=actor,
            operation=operation,
            metadata=metadata,
            started=started,
            interval=interval,
            config=config,
            heartbeat_state=heartbeat_state,
        )
    )


async def _team_lead_model_heartbeat_loop(
    conn: DatabaseConnection,
    *,
    config: Config,
    context: TraceContext,
    actor: str,
    operation: str,
    metadata: dict[str, Any],
    started: float,
    interval: float,
    heartbeat_state: dict[str, Any],
) -> None:
    while True:
        await asyncio.sleep(interval)
        elapsed = round(time.monotonic() - started, 3)
        heartbeat_state["count"] = int(heartbeat_state.get("count") or 0) + 1
        heartbeat_state["last_elapsed_seconds"] = elapsed
        heartbeat_state["last_at_monotonic"] = time.monotonic()
        _commit_before_runtime_log(conn)
        record_model_call_runtime_log(
            config,
            context=context,
            role="team_lead",
            action_type=f"{operation}_heartbeat",
            status="running",
            summary=f"Team lead model invocation still running for {operation}",
            actor=actor,
            metadata={
                **metadata,
                "execution_phase": "team_lead_model_call",
                "model_elapsed_seconds": elapsed,
                "model_heartbeat_seconds": interval,
                "heartbeat_count": heartbeat_state["count"],
            },
            started=started,
        )


def _team_lead_heartbeat_interval_seconds() -> float | None:
    value = os.environ.get("ASEC_MODEL_HEARTBEAT_SECONDS") or os.environ.get("ASEC_LIVE_MODEL_HEARTBEAT_SECONDS")
    if value is None:
        return None
    try:
        interval = float(value)
    except (TypeError, ValueError):
        return None
    return interval if interval > 0 else None


def _commit_best_effort(conn: DatabaseConnection) -> None:
    return
