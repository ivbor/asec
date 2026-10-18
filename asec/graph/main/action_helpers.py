from __future__ import annotations

from asec.escalations import operational_blocked_escalation
from asec.graph.main.results import MainTickActionResult


def blocked_action(
    action_type: str,
    target_type: str,
    target_id: str,
    summary: str,
    *,
    metadata: dict | None = None,
    actor: str = "main_tick",
) -> MainTickActionResult:
    payload = dict(metadata or {})
    payload.setdefault(
        "escalation",
        operational_blocked_escalation(
            reason=summary,
            created_by=actor,
            evidence={"action_type": action_type, "target_type": target_type, "target_id": target_id, **payload},
        ),
    )
    return MainTickActionResult(
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        status="blocked",
        summary=summary,
        metadata=payload,
    )


def failed_action(action_type: str, target_type: str, target_id: str, exc: Exception) -> MainTickActionResult:
    summary = f"{type(exc).__name__}: {exc}"
    return MainTickActionResult(
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        status="failed",
        summary=summary,
        metadata={
            "escalation": operational_blocked_escalation(
                reason=summary,
                created_by="main_tick",
                evidence={"action_type": action_type, "target_type": target_type, "target_id": target_id},
            )
        },
    )


def skipped_action(action_type: str, target_type: str, target_id: str, exc: Exception) -> MainTickActionResult:
    summary = str(exc)
    return MainTickActionResult(
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        status="skipped",
        summary=summary,
        metadata={
            "gate": "operator_or_readiness",
            "escalation": operational_blocked_escalation(
                reason=summary,
                created_by="main_tick",
                evidence={"action_type": action_type, "target_type": target_type, "target_id": target_id},
            ),
        },
    )
