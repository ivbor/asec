"""Terminal escalation payloads for worker subloops."""

from __future__ import annotations

from typing import Any

from asec.escalations import operational_blocked_escalation
from asec.failure_triage import triage_failure
from asec.monitoring.artifacts import now
from asec.worker.subloop_results import WorkerSubloopEscalationResult


def terminal_escalation_payload(subloop: dict[str, Any], latest_attempt: dict[str, Any]) -> dict[str, Any]:
    status = subloop["status"]
    if status == "succeeded":
        recommended_decision = "accept"
        options = ["accept", "request_changes", "reject"]
        action = "operator_worker_decision"
        summary = "Subloop succeeded; final reviewed worker run is ready for the operator gate."
    elif status == "failed":
        recommended_decision = "request_changes"
        options = ["request_changes", "reject"]
        action = "operator_worker_decision"
        summary = "Subloop exhausted local attempts; operator should decide whether to retry, reformulate, or reject."
    elif status == "blocked":
        recommended_decision = "request_changes"
        options = ["request_changes", "reject"]
        action = "operator_worker_decision"
        summary = "Subloop ended on a blocker; operator should decide whether to repair scope/tooling or reject."
    else:
        recommended_decision = "request_changes"
        options = ["request_changes", "reject"]
        action = "operator_intervention"
        summary = "Subloop requires operator intervention before further execution."
    reason = _terminal_reason(summary, latest_attempt)
    escalation = operational_blocked_escalation(
        reason=reason,
        created_by="worker_subloop",
        evidence={
            "worker_subloop_id": subloop["id"],
            "task_id": subloop["task_id"],
            "project_id": subloop["project_id"],
            "status": status,
            "latest_attempt_id": latest_attempt["id"],
            "worker_run_id": latest_attempt["worker_run_id"],
        },
    )
    return {
        "task_id": subloop["task_id"],
        "project_id": subloop["project_id"],
        "status": status,
        "latest_attempt_id": latest_attempt["id"],
        "worker_run_id": latest_attempt["worker_run_id"],
        "attempt_number": latest_attempt["attempt_number"],
        "recommended_next_action": action,
        "recommended_operator_decision": recommended_decision,
        "operator_decision_options": options,
        "summary": summary,
        "failure_triage": triage_failure(reason).to_dict(),
        "escalation": escalation,
        "escalated_at": now(),
    }


def escalation_result_from_metadata(
    subloop: dict[str, Any],
    latest_attempt: dict[str, Any],
    payload: dict[str, Any],
    *,
    already_escalated: bool,
) -> WorkerSubloopEscalationResult:
    return WorkerSubloopEscalationResult(
        worker_subloop_id=subloop["id"],
        status=payload.get("status", subloop["status"]),
        task_id=payload.get("task_id", subloop["task_id"]),
        project_id=payload.get("project_id", subloop["project_id"]),
        latest_attempt_id=payload.get("latest_attempt_id", latest_attempt["id"]),
        worker_run_id=payload.get("worker_run_id", latest_attempt["worker_run_id"]),
        recommended_next_action=payload.get("recommended_next_action", "operator_worker_decision"),
        recommended_operator_decision=payload.get("recommended_operator_decision", "request_changes"),
        operator_decision_options=list(payload.get("operator_decision_options", ["request_changes", "reject"])),
        summary=payload.get("summary", "Subloop terminal state is ready for top-level handling."),
        already_escalated=already_escalated,
    )


def _terminal_reason(summary: str, latest_attempt: dict[str, Any]) -> str:
    critique = str(latest_attempt.get("critique") or "").strip()
    if critique:
        return f"{summary} {critique}"
    status = str(latest_attempt.get("status") or "").strip()
    if status:
        return f"{summary} latest attempt status: {status}"
    return summary
