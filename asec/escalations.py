from __future__ import annotations

from typing import Any

from .failure_triage import triage_failure
from .monitoring.artifacts import now


def blocked_escalation_payload(
    *,
    reason_code: str,
    reason: str,
    owner: str,
    recommended_action: str,
    repair_path: list[str],
    retry_conditions: list[str] | None = None,
    evidence: dict[str, Any] | None = None,
    created_by: str,
) -> dict[str, Any]:
    triage = triage_failure(reason, blocker_type=reason_code, evidence=evidence)
    return {
        "status": "blocked",
        "reason_code": reason_code,
        "reason": reason,
        "owner": owner,
        "recommended_action": recommended_action,
        "repair_path": repair_path,
        "retry_conditions": retry_conditions or [],
        "evidence": evidence or {},
        "failure_triage": triage.to_dict(),
        "created_at": now(),
        "created_by": created_by,
    }


def operational_blocked_escalation(
    *,
    reason: str,
    created_by: str,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    triage = triage_failure(reason, evidence=evidence)
    payload = blocked_escalation_payload(
        reason_code=triage.reason_code,
        reason=reason,
        owner=triage.owner,
        recommended_action=triage.recommended_action,
        repair_path=triage.repair_path,
        retry_conditions=triage.retry_conditions,
        evidence=triage.evidence,
        created_by=created_by,
    )
    payload["failure_triage"] = triage.to_dict()
    return payload


def _mentions_any(text: str, needles: tuple[str, ...]) -> bool:
    return any(needle in text for needle in needles)
