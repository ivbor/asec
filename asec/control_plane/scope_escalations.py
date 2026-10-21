"""Consolidated operator scope-expansion escalations.

Scope approval changes authorization only.  It deliberately does not retry or
pivot any worker node; those are separate operator decisions.
"""
from __future__ import annotations

import json
from typing import Any

from asec.control.tasks import get_task, replace_task_owned_paths
from asec.control.ownership import is_owned_path
from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.runtime.config import Config
from asec.worker.storage.repositories import worker_teams as team_repo
from asec.worker.worker_teams import get_worker_team, get_worker_team_task


def request_scope_expansion(
    conn: Any, config: Config, *, worker_team_id: str, paths: list[str], capabilities: list[str] | None = None,
    evidence: list[str] | None = None, worker_team_task_id: str | None = None, actor: str = "worker"
) -> dict[str, Any]:
    team = get_worker_team(conn, worker_team_id)
    metadata = dict(team.get("metadata") or {})
    current = metadata.get("scope_expansion") if isinstance(metadata.get("scope_expansion"), dict) else {}
    if current.get("worker_team_task_id") != worker_team_task_id:
        current = {}
    if current.get("status") not in {None, "pending_operator"}:
        raise ValueError("scope expansion is already decided; create a new escalation after the operator decision")
    requested_paths = sorted({*map(str, current.get("requested_paths", [])), *(path.strip() for path in paths if path.strip())})
    requested_capabilities = sorted({*map(str, current.get("requested_capabilities", [])), *(cap.strip() for cap in capabilities or [] if cap.strip())})
    if not requested_paths and not requested_capabilities:
        raise ValueError("scope expansion requires at least one path or capability")
    request = {
        "status": "pending_operator", "requested_paths": requested_paths,
        "requested_capabilities": requested_capabilities,
        "evidence": [*current.get("evidence", []), *(evidence or [])],
        "requested_at": current.get("requested_at") or now(), "requested_by": actor,
        "worker_team_task_id": worker_team_task_id,
    }
    metadata["scope_expansion"] = request
    team_repo.update_worker_team_metadata(conn, worker_team_id=worker_team_id, metadata_json=json.dumps(metadata, sort_keys=True))
    record_event(conn, config, actor=actor, event_type="worker_team.scope_expansion_requested", target_type="worker_team", target_id=worker_team_id, metadata=request)
    return request


def decide_scope_expansion(conn: Any, config: Config, *, worker_team_id: str, decision: str, actor: str = "operator") -> dict[str, Any]:
    if decision not in {"approve", "reject"}:
        raise ValueError("scope expansion decision must be approve or reject")
    team = get_worker_team(conn, worker_team_id)
    metadata = dict(team.get("metadata") or {})
    request = metadata.get("scope_expansion")
    if not isinstance(request, dict) or request.get("status") != "pending_operator":
        raise ValueError("no pending scope expansion for worker team")
    if decision == "approve":
        task = get_task(conn, str(team["task_id"]))
        target_id = request.get("worker_team_task_id")
        if target_id:
            target = get_worker_team_task(conn, str(target_id))
            if target["worker_team_id"] != worker_team_id:
                raise ValueError("scope expansion target does not belong to worker team")
            parent_paths = json.loads(task["owned_paths"])
            if any(not is_owned_path(".", path, parent_paths) for path in request.get("requested_paths", [])):
                raise ValueError("slice scope approval cannot exceed parent task ownership")
        else:
            owned_paths = sorted({*json.loads(task["owned_paths"]), *request.get("requested_paths", [])})
            replace_task_owned_paths(conn, config, task_id=str(team["task_id"]), owned_paths=owned_paths, actor=actor)
    request.update({"status": "approved" if decision == "approve" else "rejected", "decided_at": now(), "decided_by": actor})
    metadata["scope_expansion"] = request
    team_repo.update_worker_team_metadata(conn, worker_team_id=worker_team_id, metadata_json=json.dumps(metadata, sort_keys=True))
    record_event(conn, config, actor=actor, event_type=f"worker_team.scope_expansion_{request['status']}", target_type="worker_team", target_id=worker_team_id, metadata=request)
    return request
