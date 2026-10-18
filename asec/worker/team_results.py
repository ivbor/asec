"""Worker-team result aggregation and blocker consolidation."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from asec.escalations import operational_blocked_escalation
from asec.failure_triage import triage_failure
from ..monitoring.artifacts import now, read_artifact, write_artifact
from ..monitoring.audit import record_event
from ..policies import worker_team_review_policy_outcome
from ..policies import blocker_type_from_text, retry_policy_for_blocker
from ..policies.retry_policy import FAILURE_SUBTYPES
from ..model_clients.base import ModelClient, ModelRequest
from ..model_clients.errors import classify_model_response
from ..model_clients.invocations import create_model_invocation_result
from ..model_clients.models import ModelInvocationResultCreate
from ..model_clients.runtime_ledger import complete_model_with_runtime_ledger
from ..review.engineering_lead import create_pm_clarification_from_worker_blocker, triage_worker_result
from ..runtime.config import Config
from ..tracing import TraceContext
from .storage.repositories import worker_teams as team_repo
from .storage.repositories import worker_execution as execution_repo
from .subloop_attempts import list_worker_attempts
from .team_views import team_dict, team_task_dict

WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION = 5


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
    parent_task = team_repo.get_task(conn, str(team["task_id"]))
    parent_contract_reconciliation = _parent_contract_ledger(parent_task, team_tasks, conn=conn, config=config)
    if parent_contract_reconciliation.get("enforced"):
        metadata["parent_contract_reconciliation"] = parent_contract_reconciliation
    escalation = _terminal_team_escalation(
        status=status,
        team_tasks=team_tasks,
        result_ref=result_ref,
        actor=actor,
        parent_contract_reconciliation=parent_contract_reconciliation,
    )
    if escalation is not None:
        metadata["terminal_escalation"] = escalation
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
        metadata={
            "status": status,
            "result_ref": result_ref,
            "task_count": len(team_tasks),
            "parent_contract_reconciliation": parent_contract_reconciliation if parent_contract_reconciliation.get("enforced") else None,
            "terminal_escalation": escalation,
        },
    )
    return result_ref


def _terminal_team_escalation(
    *,
    status: str,
    team_tasks: list[dict[str, object]],
    result_ref: str,
    actor: str,
    parent_contract_reconciliation: dict[str, object] | None = None,
) -> dict[str, Any] | None:
    if status == "succeeded" and _parent_contract_has_gaps(parent_contract_reconciliation):
        return operational_blocked_escalation(
            reason="worker team succeeded but parent contract reconciliation still has unassigned or unverified acceptance",
            created_by=actor,
            evidence={
                "result_ref": result_ref,
                "parent_contract_reconciliation": parent_contract_reconciliation,
                "team_status": status,
            },
        )
    if status not in {"blocked", "failed"}:
        return None
    blocker_text = "; ".join(
        str(task.get("blocker") or "")
        for task in team_tasks
        if str(task.get("blocker") or "").strip()
    ).strip()
    if not blocker_text:
        blocker_text = f"worker team ended with status {status}"
    blocked_task_ids = [
        str(task["id"])
        for task in team_tasks
        if str(task.get("status")) in {"blocked", "failed"}
    ]
    return operational_blocked_escalation(
        reason=blocker_text,
        created_by=actor,
        evidence={
            "result_ref": result_ref,
            "blocked_internal_task_ids": blocked_task_ids,
            "internal_task_count": len(team_tasks),
            "team_status": status,
        },
    )


def _parent_contract_has_gaps(reconciliation: dict[str, object] | None) -> bool:
    if not isinstance(reconciliation, dict) or not reconciliation.get("enforced"):
        return False
    return bool(reconciliation.get("unassigned_acceptance_ids") or reconciliation.get("unverified_acceptance_ids"))


async def create_worker_team_parent_review(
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
    parent_task = team_repo.get_task(conn, str(team["task_id"])) if conn is not None else None
    cached_review = metadata.get("parent_review")
    if (
        isinstance(cached_review, dict)
        and cached_review.get("schema_version") == WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION
        and _review_matches_current_tasks(cached_review, team_tasks)
    ):
        return dict(cached_review)
    review = await _worker_team_parent_review_payload(
        worker_team_id=worker_team_id,
        task_id=str(team["task_id"]),
        project_id=str(team["project_id"]),
        team_status=str(team["status"]),
        final_result_ref=metadata.get("final_result_ref"),
        team_tasks=team_tasks,
        parent_task=parent_task,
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
    return review.get("validation_ownership") == _validation_ownership_summary(team_tasks)


def _validation_ownership_summary(team_tasks: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    ownership: dict[str, dict[str, object]] = {}
    for task in team_tasks:
        metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
        contract = metadata.get("validation_contract") if isinstance(metadata.get("validation_contract"), dict) else {}
        ownership[str(task["id"])] = {
            "title": str(task.get("title") or ""),
            "status": str(task.get("status") or ""),
            "validation_scope": metadata.get("validation_scope") or "slice",
            "primary_validation": _string_list(contract.get("primary_validation")),
            "parent_acceptance_owned": _string_list(contract.get("parent_acceptance_owned")),
            "parent_validation": _string_list(contract.get("parent_validation")),
            "parent_validation_role": contract.get("parent_validation_role") or "diagnostic_only",
            "requires_focused_validation": bool(contract.get("requires_focused_validation")),
        }
    return ownership


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str) and item.strip()]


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


async def _worker_team_parent_review_payload(
    *,
    worker_team_id: str,
    task_id: str,
    project_id: str,
    team_status: str,
    final_result_ref: object,
    team_tasks: list[dict[str, object]],
    parent_task: sqlite3.Row | None = None,
    failure_classifier_client: ModelClient | None = None,
    conn: DatabaseConnection | None = None,
    config: Config | None = None,
    actor: str = "team_lead",
) -> dict[str, object]:
    terminal_tasks = [task for task in team_tasks if task["status"] in {"succeeded", "blocked", "failed"}]
    retry_tasks = [task for task in terminal_tasks if task["status"] in {"blocked", "failed"}]
    succeeded_tasks = [task for task in terminal_tasks if task["status"] == "succeeded"]
    retry_policies = {
        str(task["id"]): await _task_retry_policy_with_model(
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
    failure_triages = {
        str(task["id"]): _task_failure_triage(task).to_dict()
        for task in retry_tasks
    }
    has_implementation_repair = any(
        isinstance(policy, dict) and policy.get("mode") == "implementation_repair"
        for policy in retry_policies.values()
    )
    has_state_change_required = any(
        isinstance(triage, dict) and bool(triage.get("requires_state_change_before_retry"))
        for triage in failure_triages.values()
    )
    contract_ledger = _parent_contract_ledger(parent_task, team_tasks, conn=conn, config=config)
    ledger_retry_tasks = _ledger_retry_tasks(contract_ledger, terminal_tasks)
    if not retry_tasks and ledger_retry_tasks:
        retry_tasks = ledger_retry_tasks
        retry_policies = {
            str(task["id"]): retry_policy_for_blocker(
                "validation_contract_error",
                "parent contract ledger has incomplete acceptance coverage",
            ).to_dict()
            for task in retry_tasks
        }
        action = "retry_some"
        reason = (
            "Parent contract ledger is incomplete; retry the slices that own unverified or incomplete "
            "acceptance criteria before accepting the parent task."
        )
    elif retry_tasks and has_state_change_required:
        action = "retry_some" if succeeded_tasks else "retry_all"
        reason = (
            "One or more failed slices require a state-changing repair before retry, such as ownership expansion, "
            "capability repair, workflow-state repair, or contract re-authoring. Do not continue the same slice until "
            "the recorded retry conditions are satisfied."
        )
    elif retry_tasks and has_implementation_repair and _implementation_repairs_can_continue_same_slice(
        retry_tasks,
        retry_policies,
        failure_triages,
    ):
        action = "continue_some"
        reason = (
            "Concrete implementation failures are bounded to the affected slices; continue them as same-slice "
            "repair tasks before model replanning."
        )
    elif retry_tasks and has_implementation_repair:
        action = "retry_some" if succeeded_tasks else "retry_all"
        reason = (
            "A concrete implementation or repo-local test setup failure was found; replace or reuse the affected "
            "repair slice inside the worker team before any escalation."
        )
    elif (
        retry_tasks
        and all(_task_can_continue_same_slice(task) for task in retry_tasks)
        and (
            succeeded_tasks
            or _retry_tasks_block_pending_dependents(retry_tasks, team_tasks)
            or _retry_tasks_are_plain_execution_retries(retry_tasks, failure_triages)
        )
    ):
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
        "failure_triages": failure_triages,
        "accepted_internal_task_ids": [str(task["id"]) for task in succeeded_tasks],
        "validation_ownership": _validation_ownership_summary(team_tasks),
        "parent_contract_ledger": contract_ledger,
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


def _parent_contract_ledger(
    parent_task: sqlite3.Row | None,
    team_tasks: list[dict[str, object]],
    *,
    conn: DatabaseConnection | None = None,
    config: Config | None = None,
) -> dict[str, object]:
    parent_acceptance = _json_list(parent_task["acceptance_criteria"]) if parent_task is not None else []
    parent_tests = _json_list(parent_task["test_expectations"]) if parent_task is not None else []
    entries: list[dict[str, object]] = []
    task_lookup = {str(task["id"]): task for task in team_tasks}
    proven_obligations_by_task = {
        str(task["id"]): _satisfied_validation_obligations_for_team_task(conn, config, task)
        for task in team_tasks
    }
    for index, criterion in enumerate(parent_acceptance, start=1):
        implementation_task_ids: list[str] = []
        verified_by_parent_task_ids: list[str] = []
        blocked_task_ids: list[str] = []
        for task in team_tasks:
            metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
            contract = metadata.get("validation_contract") if isinstance(metadata.get("validation_contract"), dict) else {}
            owned = _string_list(contract.get("parent_acceptance_owned"))
            if criterion not in owned:
                continue
            task_id = str(task["id"])
            if metadata.get("validation_scope") == "parent":
                if task.get("status") == "succeeded":
                    verified_by_parent_task_ids.append(task_id)
                elif task.get("status") in {"blocked", "failed"}:
                    blocked_task_ids.append(task_id)
                continue
            if int(metadata.get("estimated_writes") or 0) > 0 or contract.get("requires_focused_validation"):
                implementation_task_ids.append(task_id)
                if task.get("status") in {"blocked", "failed"}:
                    blocked_task_ids.append(task_id)
        implemented_task_ids = [
            task_id
            for task_id in implementation_task_ids
            if task_lookup.get(task_id, {}).get("status") == "succeeded"
        ]
        proven_task_ids = [
            task_id
            for task_id in implemented_task_ids
            if any(
                _texts_related(criterion, str(obligation.get("acceptance_criterion") or ""))
                for obligation in proven_obligations_by_task.get(task_id, [])
            )
        ]
        needs_parent_validation = bool(parent_tests)
        status = "verified" if (verified_by_parent_task_ids or proven_task_ids) else "implemented" if implemented_task_ids else "planned"
        if blocked_task_ids:
            status = "blocked"
        if needs_parent_validation and implemented_task_ids and not verified_by_parent_task_ids:
            status = "implemented_pending_parent_validation"
        entries.append(
            {
                "id": f"AC{index}",
                "text": criterion,
                "implementation_task_ids": implementation_task_ids,
                "implemented_task_ids": implemented_task_ids,
                "parent_validation_task_ids": verified_by_parent_task_ids,
                "proof_obligation_task_ids": proven_task_ids,
                "blocked_task_ids": blocked_task_ids,
                "status": status,
            }
        )
    unassigned = [
        entry["id"]
        for entry in entries
        if not entry["implementation_task_ids"]
    ]
    unverified = [
        entry["id"]
        for entry in entries
        if parent_tests
        and entry["implementation_task_ids"]
        and not entry["parent_validation_task_ids"]
        and not entry.get("proof_obligation_task_ids")
    ]
    enforce = any(
        _string_list(
            (
                task.get("metadata")
                if isinstance(task.get("metadata"), dict)
                else {}
            ).get("validation_contract", {}).get("parent_acceptance_owned")
            if isinstance((task.get("metadata") if isinstance(task.get("metadata"), dict) else {}).get("validation_contract"), dict)
            else []
        )
        for task in team_tasks
    )
    return {
        "schema_version": 1,
        "enforced": bool(enforce),
        "parent_validation_expected": bool(parent_tests),
        "acceptance": entries,
        "unassigned_acceptance_ids": unassigned,
        "unverified_acceptance_ids": unverified,
    }


def _ledger_retry_tasks(
    ledger: dict[str, object],
    terminal_tasks: list[dict[str, object]],
) -> list[dict[str, object]]:
    if not ledger.get("enforced"):
        return []
    retry_ids: set[str] = set()
    for entry in ledger.get("acceptance", []):
        if not isinstance(entry, dict):
            continue
        if entry.get("status") in {"planned", "implemented_pending_parent_validation"}:
            retry_ids.update(str(task_id) for task_id in entry.get("implementation_task_ids", []) if task_id)
        retry_ids.update(str(task_id) for task_id in entry.get("blocked_task_ids", []) if task_id)
    return [
        task
        for task in terminal_tasks
        if str(task["id"]) in retry_ids and task.get("status") == "succeeded"
    ]


def _json_list(value: object) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _satisfied_validation_obligations_for_team_task(
    conn: DatabaseConnection | None,
    config: Config | None,
    task: dict[str, object],
) -> list[dict[str, object]]:
    if conn is None or config is None:
        return []
    result_ref = task.get("result_ref")
    if not isinstance(result_ref, str) or not result_ref:
        return []
    artifact = execution_repo.get_artifact(conn, result_ref)
    if artifact is None:
        return []
    try:
        payload = json.loads(read_artifact(config, artifact["content_ref"]))
    except (FileNotFoundError, json.JSONDecodeError, TypeError):
        return []
    obligations = payload.get("validation_obligations") if isinstance(payload, dict) else None
    if not isinstance(obligations, list):
        return []
    return [
        obligation
        for obligation in obligations
        if isinstance(obligation, dict) and obligation.get("status") == "satisfied"
    ]


def _texts_related(left: str, right: str) -> bool:
    left_tokens = set(_normalize_text(left).split())
    right_tokens = set(_normalize_text(right).split())
    if not left_tokens or not right_tokens:
        return False
    if left_tokens <= right_tokens or right_tokens <= left_tokens:
        return True
    return len(left_tokens & right_tokens) >= min(2, len(left_tokens), len(right_tokens))


def _normalize_text(text: str) -> str:
    return " ".join(
        token
        for token in str(text).lower().replace("_", " ").replace("-", " ").split()
        if token.strip()
    )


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
    triage = _task_failure_triage(task)
    if not triage.same_slice_retry_allowed or triage.requires_state_change_before_retry:
        return False
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    if policy.blocker_type == "validation_contract_error":
        return policy.mode in {"same_slice", "validation_only"}
    if policy.blocker_type == "result_contract_error":
        return policy.mode in {"same_slice", "validation_only"}
    estimated_writes = metadata.get("estimated_writes") if isinstance(metadata, dict) else None
    if estimated_writes not in {0, None}:
        return False
    return policy.mode == "same_slice" and (
        policy.blocker_type in {
            "read_budget_exhausted",
            "context_missing",
            "tool_contract_error",
            "tool_failure",
            "transport_failure",
            "timeout",
        }
        or "read_file" in str(task.get("blocker") or "").lower()
        or "focused read" in str(task.get("blocker") or "").lower()
        or "no focused tests were run" in str(task.get("blocker") or "").lower()
    )


def _retry_tasks_block_pending_dependents(
    retry_tasks: list[dict[str, object]],
    team_tasks: list[dict[str, object]],
) -> bool:
    retry_titles = {str(task.get("title") or "") for task in retry_tasks}
    retry_ids = {str(task.get("id") or "") for task in retry_tasks}
    for task in team_tasks:
        if task.get("status") != "pending":
            continue
        dependencies = task.get("dependencies")
        if not isinstance(dependencies, list):
            continue
        if any(str(dependency) in retry_titles or str(dependency) in retry_ids for dependency in dependencies):
            return True
    return False


def _retry_tasks_are_plain_execution_retries(
    retry_tasks: list[dict[str, object]],
    failure_triages: dict[str, object],
) -> bool:
    if not retry_tasks:
        return False
    for task in retry_tasks:
        triage = failure_triages.get(str(task.get("id")))
        if not isinstance(triage, dict):
            return False
        if triage.get("failure_class") != "execution_retry":
            return False
        if triage.get("requires_state_change_before_retry") or not triage.get("same_slice_retry_allowed"):
            return False
    return True


def _implementation_repairs_can_continue_same_slice(
    retry_tasks: list[dict[str, object]],
    retry_policies: dict[str, object],
    failure_triages: dict[str, object],
) -> bool:
    if not retry_tasks:
        return False
    for task in retry_tasks:
        policy = retry_policies.get(str(task["id"]))
        if not isinstance(policy, dict) or policy.get("mode") != "implementation_repair":
            return False
        triage = failure_triages.get(str(task["id"]))
        if isinstance(triage, dict) and (
            not triage.get("same_slice_retry_allowed", True)
            or triage.get("requires_state_change_before_retry")
        ):
            return False
        metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
        if metadata.get("validation_scope") == "parent":
            return False
    return True


def _task_retry_policy(task: dict[str, object]):
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    blocker_type = metadata.get("blocker_type") if isinstance(metadata, dict) else None
    blocker = str(task.get("blocker") or "")
    if _is_parent_validation_test_failure(metadata, blocker):
        return retry_policy_for_blocker("implementation_repair", blocker)
    blocker_type = str(blocker_type) if blocker_type else blocker_type_from_text(blocker)
    prior_changes = bool(metadata.get("prior_changed_files")) if isinstance(metadata, dict) else False
    return retry_policy_for_blocker(blocker_type, blocker, prior_changes=prior_changes)


def _task_failure_triage(task: dict[str, object]):
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    blocker_type = metadata.get("blocker_type") if isinstance(metadata, dict) else None
    blocker = str(task.get("blocker") or "")
    if _is_parent_validation_test_failure(metadata, blocker):
        blocker_type = "implementation_repair"
    else:
        blocker_type = str(blocker_type) if blocker_type else blocker_type_from_text(blocker)
    prior_changes = bool(metadata.get("prior_changed_files")) if isinstance(metadata, dict) else False
    return triage_failure(blocker, blocker_type=blocker_type, prior_changes=prior_changes)


async def _task_retry_policy_with_model(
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
    subtype = await _classify_failure_subtype_with_model(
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
    if metadata.get("validation_scope") not in {"parent", "deferred_parent"}:
        return False
    lowered = blocker.lower()
    return "command_failed" in lowered and (
        "assertionerror" in lowered
        or "importerror" in lowered
        or "modulenotfounderror" in lowered
        or "cannot import name" in lowered
        or "error collecting" in lowered
        or "typeerror" in lowered
        or "attributeerror" in lowered
        or "failed specs/" in lowered
        or " failed," in lowered
        or " failures " in lowered
    )


async def _classify_failure_subtype_with_model(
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
        trace_context = TraceContext(project_id=project_id, task_id=task_id).with_model_invocation(invocation_id)
        request = ModelRequest(
            prompt=prompt,
            system_prompt=(
                "You classify software execution failures for a team lead. "
                "Do not suggest fixes. Return only the requested JSON."
            ),
            working_directory=str(config.root),
            metadata={"role": "team_lead", "operation": "failure_subtype_classification", "task_id": task_id},
        )
        response = await complete_model_with_runtime_ledger(
            conn,
            config,
            client,
            request,
            context=trace_context,
            actor=actor,
            role="team_lead",
            operation="failure_subtype_classification",
            source="model.team_lead",
            fallback_model="team-lead-client",
            metadata={"project_id": project_id, "task_id": task_id, "task_title": task_title},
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
                trace_context=trace_context,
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
