from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now, read_artifact
from ..monitoring.audit import record_event
from ..monitoring.storage.repositories.artifacts import get_artifact
from ..runtime.config import Config
from asec.planning.models import SprintTaskCandidateCreate
from ..planning.sprint_tasks import create_sprint_task_candidate
from .storage.repositories import workers as worker_repo


def create_follow_up_task_candidate_from_worker_blocker(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    sprint_plan_id: str,
    actor: str = "engineering_lead",
) -> str:
    worker_run = worker_repo.get_worker_run(conn, worker_run_id)
    if worker_run is None:
        raise ValueError(f"worker run not found: {worker_run_id}")
    result_payload = _worker_result_payload(conn, config, worker_run)
    blocker_report = result_payload.get("blocker_report")
    if not isinstance(blocker_report, dict):
        raise ValueError("worker result has no blocker report")
    suggested_task = blocker_report.get("suggested_task_candidate")
    if not isinstance(suggested_task, dict):
        raise ValueError("blocker report has no suggested task candidate")
    if not _has_actionable_suggested_task_candidate(suggested_task):
        raise ValueError("blocker report suggested task candidate is empty")
    plan = worker_repo.get_sprint_plan(conn, sprint_plan_id)
    if plan is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    if plan["project_id"] != worker_run["project_id"]:
        raise ValueError("follow-up sprint plan project must match worker run project")
    existing = worker_repo.get_worker_blocker_follow_up_link(
        conn,
        worker_run_id=worker_run_id,
        blocker_key="suggested_task_candidate",
    )
    if existing is not None:
        return existing["sprint_task_candidate_id"]
    task = worker_repo.get_task(conn, worker_run["task_id"])
    if task is None:
        raise ValueError(f"task not found: {worker_run['task_id']}")
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        _candidate_from_blocker_report(
            blocker_report,
            suggested_task,
            sprint_plan_id=sprint_plan_id,
            project_id=worker_run["project_id"],
            task=task,
            worker_run_id=worker_run_id,
        ),
        actor=actor,
    )
    worker_repo.insert_worker_blocker_follow_up_link(
        conn,
        link_id=str(uuid.uuid4()),
        worker_run_id=worker_run_id,
        sprint_task_candidate_id=candidate_id,
        blocker_key="suggested_task_candidate",
        created_at=now(),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_blocker.follow_up_task_candidate_created",
        target_type="worker_run",
        target_id=worker_run_id,
        metadata={
            "project_id": worker_run["project_id"],
            "task_id": worker_run["task_id"],
            "sprint_plan_id": sprint_plan_id,
            "candidate_id": candidate_id,
            "blocker_type": blocker_report.get("blocker_type"),
        },
    )
    return candidate_id


def _worker_result_payload(conn: DatabaseConnection, config: Config, worker_run: sqlite3.Row) -> dict[str, Any]:
    result_ref = worker_run["result_ref"]
    if result_ref is None:
        raise ValueError("worker run has no submitted result")
    artifact = get_artifact(conn, result_ref)
    if artifact is None:
        raise ValueError(f"worker result artifact not found: {result_ref}")
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    if not isinstance(payload, dict):
        raise ValueError("worker result artifact must contain a JSON object")
    return payload


def _candidate_from_blocker_report(
    blocker_report: dict[str, Any],
    suggested_task: dict[str, Any],
    *,
    sprint_plan_id: str,
    project_id: str,
    task: sqlite3.Row,
    worker_run_id: str,
) -> SprintTaskCandidateCreate:
    title = _string_or_default(
        suggested_task.get("title"),
        f"Repair blocker for task {task['id']}",
    )
    goal = _string_or_default(
        suggested_task.get("goal"),
        _string_or_default(blocker_report.get("recommended_repair"), f"Repair blocker for task {task['id']}"),
    )
    owned_paths = _normalize_target_repo_paths(
        _string_list_or_default(suggested_task.get("owned_paths"), json.loads(task["owned_paths"]))
    )
    acceptance_criteria = _string_list_or_default(
        suggested_task.get("acceptance_criteria"),
        [f"blocker resolved: {_string_or_default(blocker_report.get('blocked_on'), 'worker blocker')}"],
    )
    test_expectations = _string_list_or_default(
        suggested_task.get("test_expectations"),
        json.loads(task["test_expectations"]) or ["manual review verifies blocker repair"],
    )
    required_capabilities = _string_list_or_default(
        suggested_task.get("required_capabilities"),
        json.loads(task["required_capabilities"]),
    )
    dependencies = _string_list_or_default(suggested_task.get("dependencies"), [f"source_task:{task['id']}"])
    risk_notes = _string_list_or_default(suggested_task.get("risk_notes"), [])
    risk_notes.extend(
        [
            f"source:worker_run:{worker_run_id}",
            f"blocker_type:{_string_or_default(blocker_report.get('blocker_type'), 'unknown')}",
        ]
    )
    return SprintTaskCandidateCreate(
        sprint_plan_id=sprint_plan_id,
        project_id=project_id,
        title=title,
        goal=goal,
        owner_role=_string_or_default(suggested_task.get("owner_role"), task["owner_role"]),
        owned_paths=owned_paths,
        acceptance_criteria=acceptance_criteria,
        test_expectations=test_expectations,
        dependencies=dependencies,
        required_capabilities=required_capabilities,
        risk_notes=risk_notes,
    )


def _has_actionable_suggested_task_candidate(value: dict[str, Any]) -> bool:
    text_fields = ["title", "goal", "owner_role"]
    list_fields = [
        "owned_paths",
        "acceptance_criteria",
        "test_expectations",
        "dependencies",
        "required_capabilities",
        "risk_notes",
    ]
    if any(isinstance(value.get(field), str) and value[field].strip() for field in text_fields):
        return True
    return any(_clean_string_list(value.get(field)) for field in list_fields)


def _clean_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _string_or_default(value: Any, default: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


def _string_list_or_default(value: Any, default: list[str]) -> list[str]:
    if isinstance(value, list):
        cleaned = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        if cleaned:
            return cleaned
    return default


def _normalize_target_repo_paths(paths: list[str]) -> list[str]:
    normalized = []
    for path in paths:
        clean = path.strip()
        if clean == "/target_repo":
            continue
        if clean.startswith("/target_repo/"):
            normalized.append(clean.removeprefix("/target_repo/"))
            continue
        if clean.startswith("target_repo/"):
            normalized.append(clean.removeprefix("target_repo/"))
            continue
        normalized.append(clean)
    return normalized
