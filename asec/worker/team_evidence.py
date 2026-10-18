"""Compact accepted-evidence packets for worker-team internal tasks."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from asec.monitoring.artifacts import read_artifact
from asec.runtime.config import Config

from .storage.repositories import worker_execution as worker_execution_repo
from .storage.repositories import worker_teams as team_repo
from .team_views import team_task_dict


MAX_ACCEPTED_EVIDENCE_ITEMS = 3
MAX_ACCEPTED_FACTS = 4
MAX_EVIDENCE_LIST_ITEMS = 8
MAX_EVIDENCE_TEXT_CHARS = 300


def worker_team_memory_packet(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    current_team_task: dict[str, Any],
) -> dict[str, Any]:
    accepted_tasks = [
        team_task_dict(row)
        for row in team_repo.list_all_worker_team_tasks(conn, worker_team_id)
        if row["status"] == "succeeded" and row["id"] != current_team_task["id"] and row["result_ref"]
    ]
    selected = _select_relevant_accepted_tasks(accepted_tasks, current_team_task)
    return {
        "schema_version": 1,
        "current_internal_task_id": current_team_task["id"],
        "selection_policy": (
            "Explicit dependencies first, then accepted prior slices that share paths or are referenced by title. "
            "Only compact accepted facts are included; use result_ref for traceability."
        ),
        "accepted_results": [
            _accepted_task_evidence(conn, config, task)
            for task in selected[:MAX_ACCEPTED_EVIDENCE_ITEMS]
        ],
    }


def _select_relevant_accepted_tasks(
    accepted_tasks: list[dict[str, Any]],
    current_team_task: dict[str, Any],
) -> list[dict[str, Any]]:
    explicit_dependencies = {str(item).casefold() for item in current_team_task.get("dependencies", [])}
    explicit: list[dict[str, Any]] = []
    related: list[dict[str, Any]] = []
    fallback: list[dict[str, Any]] = []
    current_text = _task_text(current_team_task)
    current_paths = _path_set(current_team_task.get("owned_paths", []))
    for task in accepted_tasks:
        task_id = str(task["id"]).casefold()
        title = str(task["title"]).casefold()
        if task_id in explicit_dependencies or title in explicit_dependencies:
            explicit.append(task)
        elif title and title in current_text:
            related.append(task)
        elif current_paths & _path_set(task.get("owned_paths", [])):
            related.append(task)
        else:
            fallback.append(task)
    return explicit + related + fallback


def _accepted_task_evidence(conn: DatabaseConnection, config: Config, task: dict[str, Any]) -> dict[str, Any]:
    payload = _result_payload(conn, config, str(task["result_ref"]))
    blocker_report = payload.get("blocker_report") if isinstance(payload.get("blocker_report"), dict) else None
    structured_report = payload.get("structured_report") if isinstance(payload.get("structured_report"), dict) else {}
    return {
        "internal_task_id": task["id"],
        "title": task["title"],
        "status": task["status"],
        "owned_paths": task.get("owned_paths", []),
        "result_ref": task["result_ref"],
        "changed_files": _string_list(payload.get("changed_files"))[:MAX_EVIDENCE_LIST_ITEMS],
        "created_artifacts": _string_list(payload.get("artifact_ids") or payload.get("artifacts"))[:MAX_EVIDENCE_LIST_ITEMS],
        "accepted_facts": _accepted_facts(payload, structured_report),
        "blocking_evidence": _string_list(blocker_report.get("evidence") if blocker_report else [])[:MAX_EVIDENCE_LIST_ITEMS],
        "follow_up_dependencies": _string_list(blocker_report.get("dependencies") if blocker_report else [])[:MAX_EVIDENCE_LIST_ITEMS],
    }


def _result_payload(conn: DatabaseConnection, config: Config, result_ref: str) -> dict[str, Any]:
    artifact = worker_execution_repo.get_artifact(conn, result_ref)
    if artifact is None:
        return {}
    try:
        payload = json.loads(read_artifact(config, artifact["content_ref"]))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _accepted_facts(payload: dict[str, Any], structured_report: dict[str, Any]) -> list[str]:
    facts: list[str] = []
    facts.extend(_string_list(payload.get("acceptance_criteria_coverage")))
    notes = payload.get("notes")
    if isinstance(notes, str) and notes.strip():
        facts.append(notes.strip())
    facts.extend(_string_list(structured_report.get("execution_notes")))
    return [_truncate_text(fact) for fact in facts[:MAX_ACCEPTED_FACTS]]


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_truncate_text(str(item)) for item in value if str(item).strip()]


def _truncate_text(value: str) -> str:
    text = " ".join(value.split())
    if len(text) <= MAX_EVIDENCE_TEXT_CHARS:
        return text
    return f"{text[:MAX_EVIDENCE_TEXT_CHARS - 3].rstrip()}..."


def _task_text(task: dict[str, Any]) -> str:
    values = [task.get("title"), task.get("goal")]
    values.extend(task.get("acceptance_criteria", []) if isinstance(task.get("acceptance_criteria"), list) else [])
    return " ".join(str(value).casefold() for value in values if value)


def _path_set(paths: Any) -> set[str]:
    if not isinstance(paths, list):
        return set()
    return {str(path).strip("/") for path in paths if str(path).strip()}
