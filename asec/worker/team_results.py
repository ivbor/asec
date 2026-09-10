"""Worker-team result aggregation and blocker consolidation."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now, write_artifact
from ..monitoring.audit import record_event
from ..policies import worker_team_review_policy_outcome
from ..policies import blocker_type_from_text, retry_policy_for_blocker
from ..policies.retry_policy import FAILURE_SUBTYPES
from ..model_clients.base import ModelClient, ModelRequest
from ..model_clients.errors import classify_model_response
from ..model_clients.invocations import create_model_invocation_result
from ..model_clients.models import ModelInvocationResultCreate
from ..review.engineering_lead import create_pm_clarification_from_worker_blocker, triage_worker_result
from ..runtime.config import Config
from .storage.repositories import worker_teams as team_repo
from .subloop_attempts import list_worker_attempts
from .team_views import team_dict, team_task_dict

WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION = 4


def aggregate_worker_team_result(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    status: str,
    actor: str = "team_lead",
) -> str:
    team = _get_worker_team(conn, worker_team_id)
    team_tasks = _list_worker_team_tasks(conn, worker_team_id)
    payload = {
        "worker_team_id": worker_team_id,
        "task_id": team["task_id"],
        "project_id": team["project_id"],
        "status": status,
        "internal_tasks": [
            {
                "id": task["id"],
                "sequence": task["sequence"],
                "title": task["title"],
                "status": task["status"],
                "worker_subloop_id": task["worker_subloop_id"],
                "result_ref": task["result_ref"],
                "blocker": task["blocker"],
                "acceptance_criteria": task["acceptance_criteria"],
                "test_expectations": task["test_expectations"],
                "metadata": task["metadata"],
            }
            for task in team_tasks
        ],
        "completed_task_count": len([task for task in team_tasks if task["status"] == "succeeded"]),
        "blocked_task_count": len([task for task in team_tasks if task["status"] == "blocked"]),
        "failed_task_count": len([task for task in team_tasks if task["status"] == "failed"]),
    }
    result_ref = write_artifact(
        conn,
        config,
        "summary",
        payload,
        created_by=actor,
        project_id=team["project_id"],
        task_id=team["task_id"],
    )
    metadata = dict(team["metadata"])
    metadata["final_result_ref"] = result_ref
    metadata["final_result_status"] = status
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.result_aggregated",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={"status": status, "result_ref": result_ref, "task_count": len(team_tasks)},
    )
    return result_ref


def create_worker_team_parent_review(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    actor: str = "team_lead",
    failure_classifier_client: ModelClient | None = None,
) -> dict[str, object]:
    team = _get_worker_team(conn, worker_team_id)
    metadata = dict(team["metadata"])
    team_tasks = _list_worker_team_tasks(conn, worker_team_id)
    cached_review = metadata.get("parent_review")
    if (
        isinstance(cached_review, dict)
        and cached_review.get("schema_version") == WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION
        and _review_matches_current_tasks(cached_review, team_tasks)
    ):
        return dict(cached_review)
    review = _worker_team_parent_review_payload(
        worker_team_id=worker_team_id,
        task_id=str(team["task_id"]),
        project_id=str(team["project_id"]),
        team_status=str(team["status"]),
        final_result_ref=metadata.get("final_result_ref"),
        team_tasks=team_tasks,
        failure_classifier_client=failure_classifier_client,
        conn=conn,
        config=config,
        actor=actor,
    )
    artifact_id = write_artifact(
        conn,
        config,
        "review_report",
        review,
        created_by=actor,
        project_id=str(team["project_id"]),
        task_id=str(team["task_id"]),
    )
    review["artifact_id"] = artifact_id
    review["created_at"] = now()
    metadata["parent_review"] = review
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.parent_review.created",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={
            "task_id": team["task_id"],
            "project_id": team["project_id"],
            "recommended_action": review["recommended_action"],
            "retry_internal_task_ids": review["retry_internal_task_ids"],
            "artifact_id": artifact_id,
        },
    )
    return review


def _review_matches_current_tasks(
    review: dict[str, object],
    team_tasks: list[dict[str, object]],
) -> bool:
    reviewed_tasks = review.get("internal_tasks")
    if not isinstance(reviewed_tasks, list) or len(reviewed_tasks) != len(team_tasks):
        return False
    current = {
        str(task["id"]): (task["status"], task["result_ref"], task["blocker"])
        for task in team_tasks
    }
    for task in reviewed_tasks:
        if not isinstance(task, dict):
            return False
        task_id = str(task.get("id"))
        if task_id not in current:
            return False
        if current[task_id] != (
            task.get("status"),
            task.get("result_ref"),
            task.get("blocker"),
        ):
            return False
    return True


def consolidate_worker_team_blockers(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    status: str,
    actor: str = "team_lead",
) -> str | None:
    team = _get_worker_team(conn, worker_team_id)
    team_tasks = _list_worker_team_tasks(conn, worker_team_id)
    blocked_tasks = [task for task in team_tasks if task["status"] in {"blocked", "failed"}]
    if not blocked_tasks:
        return None
    payload = {
        "worker_team_id": worker_team_id,
        "task_id": team["task_id"],
        "project_id": team["project_id"],
        "status": status,
        "blocked_internal_tasks": [
            {
                "id": task["id"],
                "sequence": task["sequence"],
                "title": task["title"],
                "status": task["status"],
                "worker_subloop_id": task["worker_subloop_id"],
                "result_ref": task["result_ref"],
                "blocker": task["blocker"],
                "owned_paths": task["owned_paths"],
                "acceptance_criteria": task["acceptance_criteria"],
            }
            for task in blocked_tasks
        ],
        "summary": (
            "Worker team has blocked or failed internal tasks; resolve the consolidated blocker before "
            "retrying the parent team."
        ),
    }
    artifact_id = write_artifact(
        conn,
        config,
        "summary",
        payload,
        created_by=actor,
        project_id=team["project_id"],
        task_id=team["task_id"],
    )
    metadata = dict(team["metadata"])
    metadata["blocker_consolidation"] = {
        "artifact_id": artifact_id,
        "status": status,
        "blocked_internal_task_ids": [task["id"] for task in blocked_tasks],
        "created_at": now(),
    }
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    for task in blocked_tasks:
        if task["worker_subloop_id"]:
            _mark_subloop_consolidated(
                conn,
                worker_subloop_id=task["worker_subloop_id"],
                worker_team_id=worker_team_id,
                worker_team_task_id=task["id"],
                artifact_id=artifact_id,
                status=task["status"],
            )
            blocker_text = str(task.get("blocker") or "")
            blocker_type = blocker_type_from_text(blocker_text)
            retry_policy = retry_policy_for_blocker(
                blocker_type=blocker_type,
                blocker_text=blocker_text,
            )
            # Concrete implementation, test, and execution failures belong
            # to the worker-team repair loop. Only requirement ambiguity is a
            # client-facing PM clarification at this stage.
            if retry_policy.mode == "pm_clarification":
                _create_pm_clarification_for_team_blocker(
                    conn,
                    config,
                    worker_subloop_id=task["worker_subloop_id"],
                )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.blockers_consolidated",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={
            "status": status,
            "artifact_id": artifact_id,
            "blocked_internal_task_ids": [task["id"] for task in blocked_tasks],
        },
    )
    return artifact_id


def _worker_team_parent_review_payload(
    *,
    worker_team_id: str,
    task_id: str,
    project_id: str,
    team_status: str,
    final_result_ref: object,
    team_tasks: list[dict[str, object]],
    failure_classifier_client: ModelClient | None = None,
    conn: DatabaseConnection | None = None,
    config: Config | None = None,
    actor: str = "team_lead",
) -> dict[str, object]:
    terminal_tasks = [task for task in team_tasks if task["status"] in {"succeeded", "blocked", "failed"}]
    retry_tasks = [task for task in terminal_tasks if task["status"] in {"blocked", "failed"}]
    succeeded_tasks = [task for task in terminal_tasks if task["status"] == "succeeded"]
    retry_policies = {
        str(task["id"]): _task_retry_policy_with_model(
            task,
            client=failure_classifier_client,
            conn=conn,
            config=config,
            actor=actor,
            project_id=project_id,
            task_id=str(task["id"]),
        )
        for task in retry_tasks
    }
    retry_policies = {
        task_id: policy.to_dict() if hasattr(policy, "to_dict") else policy
        for task_id, policy in retry_policies.items()
    }
    has_implementation_repair = any(
        isinstance(policy, dict) and policy.get("mode") == "implementation_repair"
        for policy in retry_policies.values()
    )
    if retry_tasks and has_implementation_repair:
        action = "retry_some" if succeeded_tasks else "retry_all"
        reason = (
            "A concrete implementation or repo-local test setup failure was found; replace or reuse the affected "
            "repair slice inside the worker team before any escalation."
        )
    elif retry_tasks and all(_task_can_continue_same_slice(task) for task in retry_tasks):
        action = "continue_some"
        reason = (
            "Stalled internal worker-team slices appear bounded and continuable; continue the same slices with "
            "larger read-only inspection budget before model replanning."
        )
    elif retry_tasks and succeeded_tasks:
        action = "retry_some"
        reason = (
            "Some internal worker-team tasks stalled while others succeeded; retry only the stalled slices and keep "
            "completed slices accepted even if dependent workers must wait."
        )
    elif retry_tasks:
        action = "retry_all"
        reason = "All terminal internal worker-team tasks stalled or failed; retry the full team with narrower slices."
    else:
        action = "accept"
        reason = "All internal worker-team tasks succeeded and the final team result is ready for parent-task acceptance."
    # Retry decisions operate on current retryable slices only. Superseded history
    # and pending slices must not be turned into duplicate work by a parent review.
    retry_internal_tasks = retry_tasks
    policy_outcome = worker_team_review_policy_outcome(recommended_action=action, reason=reason)
    return {
        "worker_team_id": worker_team_id,
        "schema_version": WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION,
        "task_id": task_id,
        "project_id": project_id,
        "team_status": team_status,
        "final_result_ref": final_result_ref,
        "recommended_action": action,
        "policy_outcome": policy_outcome.to_dict(),
        "reason": reason,
        "retry_internal_task_ids": [str(task["id"]) for task in retry_internal_tasks],
        "retry_policies": retry_policies,
        "accepted_internal_task_ids": [str(task["id"]) for task in succeeded_tasks],
        "internal_tasks": [
            {
                "id": str(task["id"]),
                "sequence": task["sequence"],
                "title": task["title"],
                "status": task["status"],
                "worker_subloop_id": task["worker_subloop_id"],
                "result_ref": task["result_ref"],
                "blocker": task["blocker"],
            }
            for task in team_tasks
        ],
    }


def _create_pm_clarification_for_team_blocker(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_subloop_id: str,
) -> None:
    attempts = list_worker_attempts(conn, worker_subloop_id)
    if not attempts:
        return
    worker_run_id = attempts[-1]["worker_run_id"]
    triage = triage_worker_result(conn, config, worker_run_id=worker_run_id, sprint_plan_id=None)
    if triage["recommended_action"] != "request_pm_clarification":
        return
    create_pm_clarification_from_worker_blocker(
        conn,
        config,
        worker_run_id=worker_run_id,
        actor="engineering_lead",
    )


def _task_can_continue_same_slice(task: dict[str, object]) -> bool:
    policy = _task_retry_policy(task)
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    estimated_writes = metadata.get("estimated_writes") if isinstance(metadata, dict) else None
    if estimated_writes not in {0, None}:
        return False
    return policy.mode == "same_slice" and (
        policy.blocker_type in {"read_budget_exhausted", "context_missing", "tool_contract_error", "tool_failure"}
        or "read_file" in str(task.get("blocker") or "").lower()
        or "focused read" in str(task.get("blocker") or "").lower()
        or "no focused tests were run" in str(task.get("blocker") or "").lower()
    )


def _task_retry_policy(task: dict[str, object]):
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    blocker_type = metadata.get("blocker_type") if isinstance(metadata, dict) else None
    blocker = str(task.get("blocker") or "")
    if _is_parent_validation_test_failure(metadata, blocker):
        return retry_policy_for_blocker("implementation_repair", blocker)
    blocker_type = str(blocker_type) if blocker_type else blocker_type_from_text(blocker)
    prior_changes = bool(metadata.get("prior_changed_files")) if isinstance(metadata, dict) else False
    return retry_policy_for_blocker(blocker_type, blocker, prior_changes=prior_changes)


def _task_retry_policy_with_model(
    task: dict[str, object],
    *,
    client: ModelClient | None,
    conn: DatabaseConnection | None,
    config: Config | None,
    actor: str,
    project_id: str,
    task_id: str,
):
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    blocker_type = metadata.get("blocker_type") if isinstance(metadata, dict) else None
    blocker = str(task.get("blocker") or "")
    subtype = _classify_failure_subtype_with_model(
        client,
        conn=conn,
        config=config,
        project_id=project_id,
        task_id=task_id,
        task_title=str(task.get("title") or ""),
        blocker=blocker,
        actor=actor,
    )
    prior_changes = bool(metadata.get("prior_changed_files")) if isinstance(metadata, dict) else False
    if _is_parent_validation_test_failure(metadata, blocker):
        return retry_policy_for_blocker("implementation_repair", blocker, prior_changes=prior_changes)
    return retry_policy_for_blocker(
        str(blocker_type) if blocker_type else blocker_type_from_text(blocker),
        blocker,
        prior_changes=prior_changes,
        failure_subtype=subtype,
    )


def _is_parent_validation_test_failure(metadata: dict[str, object], blocker: str) -> bool:
    if metadata.get("validation_scope") != "parent":
        return False
    lowered = blocker.lower()
    return "command_failed" in lowered and (
        "assertionerror" in lowered
        or "typeerror" in lowered
        or "failed specs/" in lowered
        or " failed," in lowered
        or " failures " in lowered
    )


def _classify_failure_subtype_with_model(
    client: ModelClient | None,
    *,
    conn: DatabaseConnection | None,
    config: Config | None,
    project_id: str,
    task_id: str,
    task_title: str,
    blocker: str,
    actor: str,
) -> str | None:
    if client is None or conn is None or config is None or not blocker:
        return None
    prompt = json.dumps(
        {
            "instruction": "Classify the concrete failure evidence. Return JSON only.",
            "allowed_failure_subtypes": sorted(FAILURE_SUBTYPES),
            "task_title": task_title,
            "blocker_evidence": blocker[:12000],
            "output_contract": {
                "failure_subtype": "one allowed value, or null when evidence is insufficient",
                "reason": "short evidence-based explanation",
            },
        },
        sort_keys=True,
    )
    invocation_id = str(uuid.uuid4())
    try:
        response = client.complete(
            ModelRequest(
                prompt=prompt,
                system_prompt=(
                    "You classify software execution failures for a team lead. "
                    "Do not suggest fixes. Return only the requested JSON."
                ),
                working_directory=str(config.root),
                metadata={"role": "team_lead", "operation": "failure_subtype_classification", "task_id": task_id},
            )
        )
        model_error = classify_model_response(response)
        parsed: dict[str, Any] = {}
        try:
            parsed = json.loads(response.content)
        except (TypeError, json.JSONDecodeError):
            parsed = {}
        subtype = parsed.get("failure_subtype") if isinstance(parsed, dict) else None
        if subtype not in FAILURE_SUBTYPES:
            subtype = None
        try:
            create_model_invocation_result(
                conn,
                config,
                ModelInvocationResultCreate(
                    role="team_lead",
                    prompt=prompt,
                    output=response.content,
                    stderr=response.stderr,
                    project_id=project_id,
                    task_id=task_id,
                    model=response.model,
                    token_usage=response.token_usage,
                    duration_ms=response.duration_ms,
                    exit_code=response.exit_code,
                    error_class=model_error.error_class,
                    retryable=model_error.retryable,
                    resolution_strategy=model_error.resolution_strategy,
                    metadata={"operation": "failure_subtype_classification", "valid_subtype": subtype is not None},
                ),
                actor=actor,
                invocation_id=invocation_id,
            )
        except Exception:
            # A telemetry write must not erase a valid classification result.
            pass
        return subtype
    except Exception:
        return None


def _get_worker_team(conn: DatabaseConnection, worker_team_id: str) -> dict[str, object]:
    row = team_repo.get_worker_team(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    return team_dict(row)


def _list_worker_team_tasks(conn: DatabaseConnection, worker_team_id: str) -> list[dict[str, object]]:
    rows = team_repo.list_worker_team_tasks(
        conn,
        worker_team_id=worker_team_id,
        clauses=["worker_team_id = ?"],
        params=[worker_team_id],
    )
    return [team_task_dict(row) for row in rows]


def _mark_subloop_consolidated(
    conn: DatabaseConnection,
    *,
    worker_subloop_id: str,
    worker_team_id: str,
    worker_team_task_id: str,
    artifact_id: str,
    status: str,
) -> None:
    row = team_repo.get_worker_subloop_metadata(conn, worker_subloop_id)
    if row is None:
        return
    attempts = list_worker_attempts(conn, worker_subloop_id)
    worker_run_id = attempts[-1]["worker_run_id"] if attempts else None
    metadata = json.loads(row["metadata"])
    metadata["escalation"] = {
        "status": status,
        "recommended_next_action": "worker_team_blocker_consolidation",
        "recommended_operator_decision": "request_changes",
        "operator_decision_options": ["request_changes", "reject"],
        "summary": "Subloop blocker is consolidated at worker-team level.",
        "worker_team_id": worker_team_id,
        "worker_team_task_id": worker_team_task_id,
        "worker_run_id": worker_run_id,
        "worker_team_blocker_consolidation_ref": artifact_id,
        "escalated_at": now(),
    }
    team_repo.update_worker_subloop_metadata(
        conn,
        worker_subloop_id=worker_subloop_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
