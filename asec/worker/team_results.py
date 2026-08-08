"""Worker-team result aggregation and blocker consolidation."""

from __future__ import annotations

import json
import sqlite3

from ..monitoring.artifacts import now, write_artifact
from ..monitoring.audit import record_event
from ..runtime.config import Config
from .storage.repositories import worker_teams as team_repo
from .team_views import team_dict, team_task_dict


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
    metadata = json.loads(row["metadata"])
    metadata["escalation"] = {
        "status": status,
        "recommended_next_action": "worker_team_blocker_consolidation",
        "recommended_operator_decision": "request_changes",
        "operator_decision_options": ["request_changes", "reject"],
        "summary": "Subloop blocker is consolidated at worker-team level.",
        "worker_team_id": worker_team_id,
        "worker_team_task_id": worker_team_task_id,
        "worker_team_blocker_consolidation_ref": artifact_id,
        "escalated_at": now(),
    }
    team_repo.update_worker_subloop_metadata(
        conn,
        worker_subloop_id=worker_subloop_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
