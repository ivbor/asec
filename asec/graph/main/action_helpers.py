from __future__ import annotations

from asec.graph.main.results import MainTickActionResult


def failed_action(action_type: str, target_type: str, target_id: str, exc: Exception) -> MainTickActionResult:
    return MainTickActionResult(
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        status="failed",
        summary=f"{type(exc).__name__}: {exc}",
    )


def skipped_action(action_type: str, target_type: str, target_id: str, exc: Exception) -> MainTickActionResult:
    return MainTickActionResult(
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        status="skipped",
        summary=str(exc),
        metadata={"gate": "operator_or_readiness"},
    )
