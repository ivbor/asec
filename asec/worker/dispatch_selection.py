"""Candidate grouping and selection for worker dispatch."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3

from asec.control.states import validate_worker_dispatch_readiness
from asec.worker.dispatch_locks import paths_overlap
from asec.worker.dispatch_results import DispatchSkippedTask
from asec.worker.dispatch_team_tasks import has_resumable_worker_team
from asec.worker.storage.repositories import worker_dispatcher as dispatcher_repo


def candidate_tasks(
    conn: DatabaseConnection,
    *,
    task_ids: list[str] | None,
    project_id: str | None,
    sprint_plan_id: str | None,
) -> list[sqlite3.Row]:
    return dispatcher_repo.list_candidate_tasks(
        conn,
        task_ids=task_ids,
        project_id=project_id,
        sprint_plan_id=sprint_plan_id,
    )


def dispatch_grouping(
    conn: DatabaseConnection,
    rows: list[sqlite3.Row],
    *,
    project_id: str | None,
    sprint_plan_id: str | None,
) -> dict[str, str | None]:
    row_project_ids = {row["project_id"] for row in rows}
    if project_id is not None and project_id not in row_project_ids:
        raise ValueError("worker dispatch project_id does not match candidate tasks")
    if len(row_project_ids) != 1:
        raise ValueError("sprint worker run grouping requires tasks from one project")
    row_sprint_ids = {row["sprint_id"] for row in rows}
    if sprint_plan_id is not None:
        if row_sprint_ids != {sprint_plan_id}:
            raise ValueError("worker dispatch sprint_plan_id does not match candidate tasks")
        plan = dispatcher_repo.get_sprint_plan_project(conn, sprint_plan_id)
        if plan is None:
            raise ValueError(f"sprint plan not found: {sprint_plan_id}")
        if plan["project_id"] not in row_project_ids:
            raise ValueError("sprint worker run sprint plan project does not match candidate tasks")
        return {"project_id": plan["project_id"], "sprint_plan_id": sprint_plan_id}
    inferred_sprint_id = row_sprint_ids.pop() if len(row_sprint_ids) == 1 else None
    return {"project_id": next(iter(row_project_ids)), "sprint_plan_id": inferred_sprint_id}


def select_dispatchable_tasks(
    conn: DatabaseConnection,
    rows: list[sqlite3.Row],
    *,
    limit: int,
) -> tuple[list[sqlite3.Row], list[DispatchSkippedTask]]:
    selected: list[sqlite3.Row] = []
    selected_paths: list[str] = []
    skipped: list[DispatchSkippedTask] = []
    for row in rows:
        try:
            if row["status"] == "running" and has_resumable_worker_team(conn, row["id"]):
                pass
            else:
                validate_worker_dispatch_readiness(conn, row["id"])
                dependency_blocker = dependency_blocker_for_row(conn, row)
                if dependency_blocker is not None:
                    raise ValueError(dependency_blocker)
        except ValueError as exc:
            skipped.append(DispatchSkippedTask(task_id=row["id"], reason=str(exc)))
            continue
        owned_paths = json.loads(row["owned_paths"])
        if any(paths_overlap(path, selected_path) for path in owned_paths for selected_path in selected_paths):
            skipped.append(DispatchSkippedTask(task_id=row["id"], reason="owned paths overlap with selected task"))
            continue
        selected.append(row)
        selected_paths.extend(owned_paths)
        if len(selected) >= limit:
            break
    selected_ids = {row["id"] for row in selected}
    skipped.extend(
        DispatchSkippedTask(task_id=row["id"], reason="max worker capacity reached")
        for row in rows
        if row["id"] not in selected_ids and not already_skipped(skipped, row["id"])
    )
    return selected, skipped


def dependency_blocker_for_row(conn: DatabaseConnection, row: sqlite3.Row) -> str | None:
    dependencies = json.loads(row["dependencies"])
    for dependency_id in dependencies:
        if is_lineage_dependency_ref(dependency_id):
            continue
        dependency = dispatcher_repo.get_dependency_task_status(conn, dependency_id)
        if dependency is None:
            return f"dependency task not found: {dependency_id}"
        if dependency["status"] != "merged":
            return f"dependency task is not merged: {dependency_id}"
    return None


def is_lineage_dependency_ref(value: object) -> bool:
    if not isinstance(value, str):
        return False
    return value.startswith(("source_task:", "source:task:", "source_worker_run:", "source:worker_run:"))


def already_skipped(skipped: list[DispatchSkippedTask], task_id: str) -> bool:
    return any(task.task_id == task_id for task in skipped)
