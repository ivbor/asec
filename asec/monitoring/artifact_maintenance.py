"""Artifact consistency checks and deterministic repair helpers."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from asec.code_intelligence import assemble_task_context
from asec.runtime.config import Config

from .artifacts import try_read_artifact
from .storage.repositories import artifacts as artifact_repo


def _missing_artifact_suggested_action(artifact_type: str) -> str:
    if artifact_type == "context_bundle":
        return "run debug artifact repair-context to regenerate the task context bundle"
    return "consider deleting the stale artifact record; the file is unavailable and this artifact is not regeneratable"


def check_artifacts(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None = None,
    artifact_type: str | None = None,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if artifact_type is not None:
        clauses.append("artifact_type = ?")
        params.append(artifact_type)
    rows = artifact_repo.list_artifacts(conn, clauses=clauses, params=params)
    missing: list[dict[str, Any]] = []
    present = 0
    for row in rows:
        read_result = try_read_artifact(config, row["content_ref"])
        if read_result.available:
            present += 1
            continue
        missing.append(
            {
                "artifact_id": row["id"],
                "project_id": row["project_id"],
                "task_id": row["task_id"],
                "artifact_type": row["artifact_type"],
                "content_ref": row["content_ref"],
                "reason": read_result.reason,
                "suggested_action": _missing_artifact_suggested_action(row["artifact_type"]),
            }
        )
    return {
        "checked": len(rows),
        "present": present,
        "missing": len(missing),
        "missing_artifacts": missing,
    }


def repair_missing_context_bundles(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None = None,
    actor: str = "operator:artifact-repair",
) -> dict[str, Any]:
    repaired: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    for task in artifact_repo.list_tasks_with_context_bundles(conn, project_id=project_id):
        artifact = artifact_repo.get_artifact(conn, task["context_bundle_id"])
        if artifact is None:
            reason = "missing_artifact_record"
        else:
            read_result = try_read_artifact(config, artifact["content_ref"])
            if read_result.available:
                skipped.append({"task_id": task["id"], "reason": "context_bundle_available"})
                continue
            reason = read_result.reason or "unavailable"
        try:
            context = assemble_task_context(conn, config, task["id"], actor=actor)
        except Exception as exc:
            skipped.append({"task_id": task["id"], "reason": f"{reason}; repair_failed:{type(exc).__name__}: {exc}"})
            continue
        repaired.append(
            {
                "task_id": task["id"],
                "old_context_bundle_id": task["context_bundle_id"],
                "new_context_bundle_id": context["context_bundle_id"],
                "reason": reason,
            }
        )
    return {
        "repaired": len(repaired),
        "skipped": len(skipped),
        "repaired_context_bundles": repaired,
        "skipped_context_bundles": skipped,
    }
