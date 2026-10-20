from __future__ import annotations

import json
from typing import Any

from asec.escalations import operational_blocked_escalation
from asec.monitoring.audit import record_event
from asec.runtime.config import Config
from asec.worker.storage.repositories import worker_teams as team_repo
from asec.worker.team_parent_review_metadata import ensure_parent_task_blocked_after_terminal_team_block


def escalate_terminal_team(
    conn: Any, config: Config, *, team: dict[str, Any], actor: str
) -> tuple[dict[str, Any], bool]:
    """Persist one operator-owned escalation for a terminal failed team."""
    metadata = dict(team.get("metadata") or {})
    final_result_ref = metadata.get("final_result_ref")
    existing = metadata.get("operator_escalation")
    if isinstance(existing, dict) and existing.get("final_result_ref") == final_result_ref:
        return existing, False
    escalation = operational_blocked_escalation(
        reason=f"worker team ended {team['status']}; operator action is required before more work",
        created_by=actor,
        evidence={"worker_team_id": team["id"], "task_id": team["task_id"], "team_status": team["status"]},
    )
    escalation.update(
        {
            "final_result_ref": final_result_ref,
            # Scope approval only changes authorization.  Retrying a failed
            # slice or replacing its contract remains an explicit follow-up
            # decision, so neither is coupled to a scope request.
            "available_actions": [
                "retry_slice",
                "pivot_slice",
                "request_scope_expansion",
                "accept_with_exception",
                "abandon",
            ],
        }
    )
    metadata["operator_escalation"] = escalation
    team_repo.update_worker_team_metadata(conn, worker_team_id=str(team["id"]), metadata_json=json.dumps(metadata, sort_keys=True))
    ensure_parent_task_blocked_after_terminal_team_block(
        conn, config, task_id=str(team["task_id"]), actor=actor, reason="operator_escalation_required"
    )
    record_event(conn, config, actor=actor, event_type="worker_team.operator_escalated", target_type="worker_team", target_id=str(team["id"]), metadata=escalation)
    return escalation, True
