"""Recovery and resumability checks for worker-team internal tasks."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from asec.escalations import operational_blocked_escalation
from ..runtime.config import Config
from ..tools.locks import list_locks, release_locks
from .storage.repositories import worker_dispatcher as dispatcher_repo
from .worker_subloops import (
    complete_worker_subloop,
    get_worker_subloop,
    list_worker_attempts,
    reopen_worker_subloop_for_retry,
)
from .storage.repositories import worker_teams as team_repo
from .worker_teams import complete_worker_team_task, list_worker_team_tasks, list_worker_teams, start_worker_team_task

RESUMABLE_SUBLOOP_STATUSES = {"created", "running"}
STALE_RUNNING_TEAM_TASK_SECONDS = 300


def has_resumable_worker_team(conn: DatabaseConnection, task_id: str) -> bool:
    teams = list_worker_teams(conn, task_id=task_id)
    active_teams = [team for team in teams if team["status"] in {"created", "planning", "running"}]
    for team in active_teams:
        if isinstance(team.get("metadata"), dict) and isinstance(team["metadata"].get("pending_replan"), dict):
            return True
        if list_worker_team_tasks(conn, team["id"], status="pending"):
            return True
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
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
) -> bool:
    reconciled = False
    for team_task in list_worker_team_tasks(conn, worker_team_id):
        if team_task["status"] not in {"running", "blocked"}:
            continue
        worker_subloop_id = team_task.get("worker_subloop_id")
        if not worker_subloop_id:
            subloop = terminal_subloop_for_team_task(
                conn,
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
            )
            if subloop is None:
                subloop = running_subloop_for_team_task(
                    conn,
                    worker_team_id=worker_team_id,
                    worker_team_task_id=str(team_task["id"]),
                )
            if subloop is None:
                if _is_stale_running_team_task(team_task.get("started_at")):
                    blocker = "Recovered stale running team task; dispatch was interrupted before the worker subloop started"
                    _attach_stale_recovery_escalation(
                        conn,
                        team_task=team_task,
                        blocker=blocker,
                        worker_subloop_id=None,
                    )
                    complete_worker_team_task(
                        conn,
                        config,
                        worker_team_task_id=str(team_task["id"]),
                        status="blocked",
                        blocker=blocker,
                        actor="team_lead",
                    )
                    _release_stale_dispatch_locks(conn, team_task)
                    reconciled = True
                continue
            worker_subloop_id = subloop["id"]
        else:
            subloop = get_worker_subloop(conn, str(worker_subloop_id))
        if subloop["status"] in {"created", "running"}:
            if _is_stale_running_team_task(subloop.get("started_at")):
                if _retry_requested_attempt(list_worker_attempts(conn, str(worker_subloop_id))):
                    _resume_retryable_subloop(
                        conn,
                        config,
                        team_task=team_task,
                        worker_subloop_id=str(worker_subloop_id),
                    )
                    reconciled = True
                    continue
                blocker = "Recovered stale worker subloop; dispatch was interrupted before the attempt completed"
                complete_worker_subloop(
                    conn,
                    config,
                    worker_subloop_id=str(worker_subloop_id),
                    status="blocked",
                    actor="team_lead",
                )
                complete_worker_team_task(
                    conn,
                    config,
                    worker_team_task_id=str(team_task["id"]),
                    status="blocked",
                    worker_subloop_id=str(worker_subloop_id),
                    blocker=blocker,
                    actor="team_lead",
                )
                _attach_stale_recovery_escalation(
                    conn,
                    team_task=team_task,
                    blocker=blocker,
                    worker_subloop_id=str(worker_subloop_id),
                )
                _release_stale_dispatch_locks(conn, team_task)
                reconciled = True
            continue
        if _retry_requested_attempt(list_worker_attempts(conn, str(worker_subloop_id))):
            _resume_retryable_subloop(
                conn,
                config,
                team_task=team_task,
                worker_subloop_id=str(worker_subloop_id),
            )
            reconciled = True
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


def _attach_stale_recovery_escalation(
    conn: DatabaseConnection,
    *,
    team_task: dict[str, object],
    blocker: str,
    worker_subloop_id: str | None,
) -> None:
    metadata = dict(team_task.get("metadata") if isinstance(team_task.get("metadata"), dict) else {})
    metadata["stale_recovery_escalation"] = operational_blocked_escalation(
        reason=blocker,
        created_by="team_lead",
        evidence={
            "worker_team_id": team_task.get("worker_team_id"),
            "worker_team_task_id": team_task.get("id"),
            "worker_subloop_id": worker_subloop_id,
            "started_at": team_task.get("started_at"),
        },
    )
    team_repo.update_worker_team_task_metadata(
        conn,
        worker_team_task_id=str(team_task["id"]),
        metadata_json=json.dumps(metadata, sort_keys=True),
    )


def _retry_requested_attempt(attempts: list[dict[str, object]]) -> bool:
    return bool(attempts) and attempts[-1].get("status") == "retry_requested"


def _resume_retryable_subloop(
    conn: DatabaseConnection,
    config: Config,
    *,
    team_task: dict[str, object],
    worker_subloop_id: str,
) -> None:
    if team_task.get("status") != "running":
        reopen_worker_subloop_for_retry(
            conn,
            config,
            worker_subloop_id=worker_subloop_id,
            actor="team_lead",
        )
        start_worker_team_task(conn, config, worker_team_task_id=str(team_task["id"]), actor="team_lead")
    dispatcher_repo.attach_worker_subloop_to_team_task(
        conn,
        worker_team_task_id=str(team_task["id"]),
        worker_subloop_id=worker_subloop_id,
    )


def _is_stale_running_team_task(started_at: object) -> bool:
    if not isinstance(started_at, str) or not started_at:
        return False
    try:
        started = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - started > timedelta(seconds=STALE_RUNNING_TEAM_TASK_SECONDS)


def _release_stale_dispatch_locks(conn: DatabaseConnection, team_task: dict[str, object]) -> None:
    owned_paths = team_task.get("owned_paths")
    paths = list(owned_paths) if isinstance(owned_paths, list) else []
    task_id = team_task.get("task_id")
    if task_id:
        parent = dispatcher_repo.get_task_owned_paths(conn, str(task_id))
        if parent is not None:
            try:
                parent_paths = json.loads(parent["owned_paths"])
            except (KeyError, TypeError, json.JSONDecodeError):
                parent_paths = []
            if isinstance(parent_paths, list):
                paths.extend(parent_paths)
    keys = {f"worker:path:{str(path).strip('/')}" for path in paths if str(path).strip("/")}
    for lock in list_locks(conn):
        if lock["key"] in keys and "parallel-dispatch" in str(lock["owner"]):
            release_locks(
                conn,
                [lock["key"]],
                str(lock["owner"]),
                actor="team_lead",
                source="worker_team.recovery",
            )


def terminal_subloop_for_team_task(
    conn: DatabaseConnection,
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
    conn: DatabaseConnection,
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
    conn: DatabaseConnection,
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
