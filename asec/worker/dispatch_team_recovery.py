"""Recovery and resumability checks for worker-team internal tasks."""

from __future__ import annotations

import json
import sqlite3

from ..runtime.config import Config
from .storage.repositories import worker_dispatcher as dispatcher_repo
from .worker_subloops import get_worker_subloop, list_worker_attempts
from .worker_teams import complete_worker_team_task, list_worker_team_tasks, list_worker_teams

RESUMABLE_SUBLOOP_STATUSES = {"created", "running"}


def has_resumable_worker_team(conn: sqlite3.Connection, task_id: str) -> bool:
    teams = list_worker_teams(conn, task_id=task_id)
    active_teams = [team for team in teams if team["status"] in {"created", "planning", "running"}]
    for team in active_teams:
        for team_task in list_worker_team_tasks(conn, team["id"], status="running"):
            worker_subloop_id = team_task.get("worker_subloop_id")
            if worker_subloop_id and get_worker_subloop(conn, str(worker_subloop_id))["status"] in RESUMABLE_SUBLOOP_STATUSES:
                return True
            if running_subloop_for_team_task(
                conn,
                worker_team_id=team["id"],
                worker_team_task_id=str(team_task["id"]),
            ):
                return True
    return False


def reconcile_terminal_running_team_tasks(
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_team_id: str,
) -> bool:
    reconciled = False
    for team_task in list_worker_team_tasks(conn, worker_team_id, status="running"):
        worker_subloop_id = team_task.get("worker_subloop_id")
        if not worker_subloop_id:
            subloop = terminal_subloop_for_team_task(
                conn,
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
            )
            if subloop is None:
                continue
            worker_subloop_id = subloop["id"]
        else:
            subloop = get_worker_subloop(conn, str(worker_subloop_id))
        if subloop["status"] in {"created", "running"}:
            continue
        latest_attempts = list_worker_attempts(conn, str(worker_subloop_id))
        latest_attempt = latest_attempts[-1] if latest_attempts else None
        result_ref = team_task.get("result_ref")
        if latest_attempt is not None:
            worker_run = dispatcher_repo.get_worker_run_result_ref(conn, latest_attempt["worker_run_id"])
            if worker_run is not None and worker_run["result_ref"]:
                result_ref = worker_run["result_ref"]
        complete_worker_team_task(
            conn,
            config,
            worker_team_task_id=str(team_task["id"]),
            status=team_task_status_from_subloop_status(subloop["status"]),
            worker_subloop_id=str(worker_subloop_id),
            result_ref=result_ref,
            blocker=f"Recovered stale running team task from terminal subloop status {subloop['status']}",
            actor="team_lead",
        )
        reconciled = True
    return reconciled


def terminal_subloop_for_team_task(
    conn: sqlite3.Connection,
    *,
    worker_team_id: str,
    worker_team_task_id: str,
) -> dict[str, object] | None:
    rows = dispatcher_repo.list_terminal_worker_subloops(conn)
    for row in rows:
        metadata = json.loads(row["metadata"])
        if (
            metadata.get("worker_team_id") == worker_team_id
            and metadata.get("worker_team_task_id") == worker_team_task_id
        ):
            return _subloop_row_dict(row, metadata=metadata)
    return None


def select_resumable_running_team_tasks(
    conn: sqlite3.Connection,
    worker_team_id: str,
    *,
    limit: int,
) -> list[dict[str, object]]:
    selected: list[dict[str, object]] = []
    for team_task in list_worker_team_tasks(conn, worker_team_id, status="running"):
        worker_subloop_id = team_task.get("worker_subloop_id")
        if worker_subloop_id:
            subloop = get_worker_subloop(conn, str(worker_subloop_id))
        else:
            subloop = running_subloop_for_team_task(
                conn,
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
            )
            if subloop is None:
                continue
            worker_subloop_id = subloop["id"]
            dispatcher_repo.attach_worker_subloop_to_team_task(
                conn,
                worker_team_task_id=team_task["id"],
                worker_subloop_id=worker_subloop_id,
            )
            team_task = {**team_task, "worker_subloop_id": worker_subloop_id}
        if subloop["status"] not in RESUMABLE_SUBLOOP_STATUSES:
            continue
        selected.append(team_task)
        if len(selected) >= limit:
            break
    return selected


def running_subloop_for_team_task(
    conn: sqlite3.Connection,
    *,
    worker_team_id: str,
    worker_team_task_id: str,
) -> dict[str, object] | None:
    rows = dispatcher_repo.list_running_worker_subloops(conn)
    for row in rows:
        metadata = json.loads(row["metadata"])
        if (
            metadata.get("worker_team_id") == worker_team_id
            and metadata.get("worker_team_task_id") == worker_team_task_id
        ):
            return _subloop_row_dict(row, metadata=metadata)
    return None


def team_task_status_from_subloop_status(status: str) -> str:
    if status == "succeeded":
        return "succeeded"
    if status in {"blocked", "needs_operator"}:
        return "blocked"
    return "failed"


def _subloop_row_dict(row: sqlite3.Row, *, metadata: dict[str, object]) -> dict[str, object]:
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "status": row["status"],
        "max_attempts": row["max_attempts"],
        "started_by": row["started_by"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "metadata": metadata,
    }
