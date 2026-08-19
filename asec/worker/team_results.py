"""Worker-team result aggregation and blocker consolidation."""

from __future__ import annotations

import json
import sqlite3

from ..monitoring.artifacts import now, write_artifact
from ..monitoring.audit import record_event
from ..review.engineering_lead import create_pm_clarification_from_worker_blocker, triage_worker_result
from ..runtime.config import Config
from .storage.repositories import worker_teams as team_repo
from .subloop_attempts import list_worker_attempts
from .team_views import team_dict, team_task_dict

WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION = 2


def aggregate_worker_team_result(
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_team_id: str,
    actor: str = "team_lead",
) -> dict[str, object]:
    team = _get_worker_team(conn, worker_team_id)
    metadata = dict(team["metadata"])
    if metadata.get("parent_review", {}).get("schema_version") == WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION:
        return dict(metadata["parent_review"])
    team_tasks = _list_worker_team_tasks(conn, worker_team_id)
    review = _worker_team_parent_review_payload(
        worker_team_id=worker_team_id,
        task_id=str(team["task_id"]),
        project_id=str(team["project_id"]),
        team_status=str(team["status"]),
        final_result_ref=metadata.get("final_result_ref"),
        team_tasks=team_tasks,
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


def consolidate_worker_team_blockers(
    conn: sqlite3.Connection,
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
) -> dict[str, object]:
    terminal_tasks = [task for task in team_tasks if task["status"] in {"succeeded", "blocked", "failed"}]
    retry_tasks = [task for task in terminal_tasks if task["status"] in {"blocked", "failed"}]
    succeeded_tasks = [task for task in terminal_tasks if task["status"] == "succeeded"]
    if retry_tasks and all(_task_can_continue_same_slice(task) for task in retry_tasks):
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
    retry_internal_tasks = team_tasks if action == "retry_all" else retry_tasks
    return {
        "worker_team_id": worker_team_id,
        "schema_version": WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION,
        "task_id": task_id,
        "project_id": project_id,
        "team_status": team_status,
        "final_result_ref": final_result_ref,
        "recommended_action": action,
        "reason": reason,
        "retry_internal_task_ids": [str(task["id"]) for task in retry_internal_tasks],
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
    conn: sqlite3.Connection,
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
    blocker = str(task.get("blocker") or "").lower()
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    estimated_writes = metadata.get("estimated_writes") if isinstance(metadata, dict) else None
    if estimated_writes not in {0, None}:
        return False
    markers = [
        "read_file request limit",
        "read_file budget",
        "read budget",
        "exhausted read_file",
        "focused read",
        "schema_invalid",
        "tool_contract_error",
        "no focused tests were run",
    ]
    return any(marker in blocker for marker in markers)


def _get_worker_team(conn: sqlite3.Connection, worker_team_id: str) -> dict[str, object]:
    row = team_repo.get_worker_team(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    return team_dict(row)


def _list_worker_team_tasks(conn: sqlite3.Connection, worker_team_id: str) -> list[dict[str, object]]:
    rows = team_repo.list_worker_team_tasks(
        conn,
        worker_team_id=worker_team_id,
        clauses=["worker_team_id = ?"],
        params=[worker_team_id],
    )
    return [team_task_dict(row) for row in rows]


def _mark_subloop_consolidated(
    conn: sqlite3.Connection,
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
