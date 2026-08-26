from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from ..control.storage.repositories.tasks import get_task
from ..monitoring.artifacts import try_read_artifact
from ..monitoring.storage.repositories.artifacts import get_artifact
from ..runtime.config import Config
from ..worker.storage.repositories.workers import get_task_status, get_worker_run
from .storage.repositories import engineering_lead as engineering_lead_repo


RELATED_WORK_LIMIT = 8
UNRELATED_SAMPLE_LIMIT = 3


def build_related_work_packet(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    limit: int = RELATED_WORK_LIMIT,
) -> dict[str, Any]:
    subject = build_worker_run_summary(conn, config, worker_run_id)
    project_id = subject["project_id"]
    worker_items = [
        _related_worker_item(subject, build_worker_run_summary(conn, config, row["id"]))
        for row in engineering_lead_repo.list_other_worker_run_ids(
            conn, project_id=project_id, worker_run_id=worker_run_id
        )
    ]
    candidate_items = [
        _related_candidate_item(conn, subject, row)
        for row in engineering_lead_repo.list_sprint_task_candidates_for_project(conn, project_id)
    ]
    items = worker_items + candidate_items
    related = [item for item in items if item["relationship"] != "unrelated"]
    unrelated = [item for item in items if item["relationship"] == "unrelated"]
    related.sort(key=lambda item: (_relationship_rank(item["relationship"]), item["kind"], item["id"]))
    return {
        "subject": subject,
        "related_items": related[:limit],
        "omitted_related_count": max(0, len(related) - limit),
        "unrelated_summary": {
            "count": len(unrelated),
            "sample": [
                {
                    "kind": item["kind"],
                    "id": item["id"],
                    "title": item.get("title"),
                    "reason": item["reason"],
                }
                for item in unrelated[:UNRELATED_SAMPLE_LIMIT]
            ],
        },
        "context_policy": {
            "bounded": True,
            "limit": limit,
            "included_relationships": ["duplicate", "superseding", "related", "same_task_attempt"],
            "omits_unrelated_details_after_sample": True,
        },
    }


def build_worker_run_summary(conn: DatabaseConnection, config: Config, worker_run_id: str) -> dict[str, Any]:
    row = get_worker_run(conn, worker_run_id)
    if row is None:
        raise ValueError(f"worker run not found: {worker_run_id}")
    task = get_task(conn, row["task_id"])
    if task is None:
        raise ValueError(f"task not found: {row['task_id']}")
    result = _worker_result_payload(conn, config, row["result_ref"])
    blocker_report = actionable_blocker_report(result.get("blocker_report")) if isinstance(result, dict) else None
    return {
        "kind": "worker_run",
        "id": row["id"],
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "status": row["status"],
        "title": task["title"],
        "goal": task["goal"],
        "owned_paths": json_list(task["owned_paths"]),
        "worker_run_metadata": json_object_column(row, "metadata"),
        "task_metadata": json_object_column(task, "metadata"),
        "result": compact_result(result),
        "blocker_type": blocker_report.get("blocker_type") if isinstance(blocker_report, dict) else None,
        "blocker_owned_paths": _blocker_owned_paths(blocker_report),
    }


def compact_result(result: dict[str, Any] | None) -> dict[str, Any] | None:
    if result is None:
        return None
    blocker_report = actionable_blocker_report(result.get("blocker_report"))
    return {
        "test_status": result.get("test_status"),
        "tests_run": result.get("tests_run", []),
        "changed_files": result.get("changed_files", []),
        "failures": result.get("failures", []),
        "failure_records": result.get("failure_records", []),
        "acceptance_criteria_coverage": result.get("acceptance_criteria_coverage", []),
        "deliverables": result.get("deliverables", []),
        "path_expansion_requests": result.get("path_expansion_requests", []),
        "notes": result.get("notes"),
        "artifact_availability": result.get("artifact_availability"),
        "has_blocker_report": blocker_report is not None,
        "blocker_report": blocker_report,
    }


def actionable_blocker_report(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    text_fields = [
        "blocker_type",
        "blocked_on",
        "why_worker_cannot_continue",
        "recommended_repair",
    ]
    if any(isinstance(value.get(field), str) and value[field].strip() for field in text_fields):
        return value
    if clean_list(value.get("evidence")):
        return value
    suggested = value.get("suggested_task_candidate")
    if not isinstance(suggested, dict):
        return None
    suggested_text_fields = ["title", "goal", "owner_role"]
    suggested_list_fields = [
        "owned_paths",
        "acceptance_criteria",
        "test_expectations",
        "dependencies",
        "required_capabilities",
        "risk_notes",
    ]
    if any(isinstance(suggested.get(field), str) and suggested[field].strip() for field in suggested_text_fields):
        return value
    if any(clean_list(suggested.get(field)) for field in suggested_list_fields):
        return value
    return None


def json_list(value: Any) -> list[str]:
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return clean_list(parsed)
    return clean_list(value)


def json_object(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return value if isinstance(value, dict) else {}


def json_object_column(row: sqlite3.Row, column: str) -> dict[str, Any]:
    if column not in row.keys():
        return {}
    return json_object(row[column])


def clean_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def task_status(conn: DatabaseConnection, task_id: str | None) -> str | None:
    if task_id is None:
        return None
    row = get_task_status(conn, task_id)
    return row["status"] if row is not None else None


def _worker_result_payload(conn: DatabaseConnection, config: Config, result_ref: str | None) -> dict[str, Any] | None:
    if result_ref is None:
        return None
    artifact = get_artifact(conn, result_ref)
    if artifact is None:
        return _missing_result_payload(result_ref, "missing_artifact_record", None)
    read_result = try_read_artifact(config, artifact["content_ref"])
    if not read_result.available:
        return _missing_result_payload(result_ref, read_result.reason or "unavailable", artifact["content_ref"])
    try:
        payload = json.loads(read_result.content or "")
    except json.JSONDecodeError:
        return _missing_result_payload(result_ref, "invalid_json", artifact["content_ref"])
    return payload if isinstance(payload, dict) else None


def _missing_result_payload(result_ref: str, reason: str, content_ref: str | None) -> dict[str, Any]:
    return {
        "test_status": "unknown",
        "tests_run": [],
        "changed_files": [],
        "failures": [f"historical worker result unavailable: {reason}"],
        "failure_records": [
            {
                "error_class": "historical_result_unavailable",
                "source": "artifact_store",
                "retryable": False,
                "operator_action": "reject",
                "summary": f"historical worker result unavailable: {reason}",
            }
        ],
        "acceptance_criteria_coverage": [],
        "deliverables": [],
        "path_expansion_requests": [],
        "notes": "Historical worker result artifact is unavailable; use current attempt evidence for review.",
        "artifact_availability": {
            "available": False,
            "result_ref": result_ref,
            "reason": reason,
            "content_ref": content_ref,
        },
    }


def _related_worker_item(subject: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    relationship, reason = _classify_relationship(
        subject,
        {
            "task_id": other["task_id"],
            "title": other["title"],
            "goal": other["goal"],
            "owned_paths": other["owned_paths"],
            "blocker_type": other["blocker_type"],
            "blocker_owned_paths": other["blocker_owned_paths"],
            "source_refs": [],
        },
    )
    return {
        "kind": "worker_run",
        "id": other["id"],
        "task_id": other["task_id"],
        "title": other["title"],
        "status": other["status"],
        "relationship": relationship,
        "reason": reason,
        "owned_paths": other["owned_paths"],
        "blocker_type": other["blocker_type"],
    }


def _related_candidate_item(conn: DatabaseConnection, subject: dict[str, Any], row: sqlite3.Row) -> dict[str, Any]:
    owned_paths = json_list(row["owned_paths"])
    risk_notes = json_list(row["risk_notes"])
    dependencies = json_list(row["dependencies"])
    source_refs = risk_notes + dependencies
    promoted_task_status = task_status(conn, row["promoted_task_id"])
    relationship, reason = _classify_relationship(
        subject,
        {
            "task_id": row["promoted_task_id"],
            "title": row["title"],
            "goal": row["goal"],
            "owned_paths": owned_paths,
            "blocker_type": _blocker_type_from_notes(risk_notes),
            "blocker_owned_paths": owned_paths,
            "source_refs": source_refs,
        },
    )
    return {
        "kind": "sprint_task_candidate",
        "id": row["id"],
        "promoted_task_id": row["promoted_task_id"],
        "promoted_task_status": promoted_task_status,
        "title": row["title"],
        "status": row["status"],
        "relationship": relationship,
        "reason": reason,
        "owned_paths": owned_paths,
        "source_refs": source_refs,
    }


def _classify_relationship(subject: dict[str, Any], other: dict[str, Any]) -> tuple[str, str]:
    subject_paths = _context_paths(subject)
    other_paths = _context_paths(other)
    if _has_source_ref(other["source_refs"], subject["id"], subject["task_id"]):
        return "superseding", "item explicitly references the subject worker run or task"
    if other["task_id"] == subject["task_id"] and other["task_id"] is not None:
        return "same_task_attempt", "item belongs to the same task"
    if _normalized(other["title"]) == _normalized(subject["title"]) and _normalized(subject["title"]):
        return "duplicate", "item has the same normalized title"
    if (
        subject["blocker_type"] is not None
        and subject["blocker_type"] == other["blocker_type"]
        and _paths_overlap(subject_paths, other_paths)
    ):
        return "duplicate", "item has the same blocker type and overlapping paths"
    if _paths_overlap(subject_paths, other_paths):
        return "related", "item has overlapping owned or blocker paths"
    return "unrelated", "no lineage, blocker, title, or owned-path overlap"


def _blocker_owned_paths(blocker_report: Any) -> list[str]:
    if not isinstance(blocker_report, dict):
        return []
    suggested = blocker_report.get("suggested_task_candidate")
    if isinstance(suggested, dict):
        return clean_list(suggested.get("owned_paths"))
    return []


def _context_paths(item: dict[str, Any]) -> list[str]:
    return sorted(set(item.get("owned_paths", [])) | set(item.get("blocker_owned_paths", [])))


def _paths_overlap(left: list[str], right: list[str]) -> bool:
    return any(_path_related(a, b) for a in left for b in right)


def _path_related(left: str, right: str) -> bool:
    left = left.strip().strip("/")
    right = right.strip().strip("/")
    return bool(left and right and (left == right or left.startswith(right + "/") or right.startswith(left + "/")))


def _has_source_ref(source_refs: list[str], worker_run_id: str, task_id: str) -> bool:
    needles = {
        f"source_worker_run:{worker_run_id}",
        f"source:worker_run:{worker_run_id}",
        f"worker_run:{worker_run_id}",
        f"source_task:{task_id}",
        f"source:task:{task_id}",
        f"task:{task_id}",
    }
    return any(ref in needles for ref in source_refs)


def _blocker_type_from_notes(risk_notes: list[str]) -> str | None:
    for note in risk_notes:
        if note.startswith("blocker_type:"):
            return note.split(":", 1)[1]
    return None


def _normalized(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.lower().split())


def _relationship_rank(relationship: str) -> int:
    return {
        "duplicate": 0,
        "superseding": 1,
        "same_task_attempt": 2,
        "related": 3,
        "unrelated": 4,
    }.get(relationship, 5)
