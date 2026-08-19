from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .related_work import clean_list


@dataclass(frozen=True)
class WorkerTriageDecision:
    recommended_action: str
    recommended_operator_decision: str | None
    reason: str


def decide_worker_triage(
    result: dict[str, Any] | None,
    *,
    related_work_packet: dict[str, Any],
    existing_follow_up: dict[str, Any] | None,
    sprint_plan_id: str | None = None,
) -> WorkerTriageDecision:
    if result is None:
        return WorkerTriageDecision(
            recommended_action="needs_result",
            recommended_operator_decision=None,
            reason="worker run has no submitted result package",
        )
    if result.get("blocker_report") is not None:
        if _is_unclear_requirements_blocker(result):
            return WorkerTriageDecision(
                recommended_action="request_pm_clarification",
                recommended_operator_decision="request_changes",
                reason="worker-team blocker describes unclear product or requirements context",
            )
        return _blocker_triage(
            related_work_packet=related_work_packet,
            existing_follow_up=existing_follow_up,
            sprint_plan_id=sprint_plan_id,
        )
    if _is_transport_failure(result):
        return WorkerTriageDecision(
            recommended_action="reject_attempt",
            recommended_operator_decision="reject",
            reason="model transport/init failure produced no implementation or blocker evidence",
        )
    if _is_missing_historical_result(result):
        return WorkerTriageDecision(
            recommended_action="reject_attempt",
            recommended_operator_decision="reject",
            reason="historical worker result artifact is missing and cannot be reviewed",
        )
    if _has_ownership_blocker_without_report(result):
        return WorkerTriageDecision(
            recommended_action="request_structured_blocker_or_follow_up",
            recommended_operator_decision="request_changes",
            reason="worker found an ownership blocker before structured blocker reporting was available",
        )
    if _has_tool_policy_blocker(result):
        if _has_permanently_denied_tool_command(result) or _has_rejected_allowlist_request(result):
            return WorkerTriageDecision(
                recommended_action="request_denied_tool_command_correction",
                recommended_operator_decision="request_changes",
                reason="worker requested a denied supervised tool command that must be replaced",
            )
        return WorkerTriageDecision(
            recommended_action="request_tool_policy_remediation",
            recommended_operator_decision="request_changes",
            reason="worker is blocked by supervised tool policy or allowlist configuration",
        )
    if _has_tool_contract_error(result):
        return WorkerTriageDecision(
            recommended_action="request_tool_contract_correction",
            recommended_operator_decision="request_changes",
            reason="worker used invalid supervised tool request schemas",
        )
    if _has_result_contract_error(result):
        return WorkerTriageDecision(
            recommended_action="request_result_contract_correction",
            recommended_operator_decision="request_changes",
            reason="worker result package made a claim contradicted by deterministic execution evidence",
        )
    if _needs_implementation_review(result):
        return WorkerTriageDecision(
            recommended_action="implementation_review",
            recommended_operator_decision=None,
            reason=_implementation_review_reason(result),
        )
    return WorkerTriageDecision(
        recommended_action="needs_human_review",
        recommended_operator_decision=None,
        reason="worker result has no changes and no recognized blocker classification",
    )


def _blocker_triage(
    *,
    related_work_packet: dict[str, Any],
    existing_follow_up: dict[str, Any] | None,
    sprint_plan_id: str | None,
) -> WorkerTriageDecision:
    superseding = _superseding_follow_up_item(related_work_packet)
    if existing_follow_up is not None or superseding is not None:
        follow_up = existing_follow_up or superseding
        if _follow_up_is_completed(follow_up):
            return WorkerTriageDecision(
                recommended_action="recheck_blocker_after_follow_up_completion",
                recommended_operator_decision="request_changes",
                reason="linked blocker follow-up is complete; re-check the original blocker before suggesting new work",
            )
        return WorkerTriageDecision(
            recommended_action="blocked_by_existing_follow_up",
            recommended_operator_decision="request_changes",
            reason="related-work relevancy found an unresolved follow-up that blocks retrying this worker result",
        )
    if sprint_plan_id is not None:
        return WorkerTriageDecision(
            recommended_action="create_follow_up_candidate",
            recommended_operator_decision="request_changes",
            reason="structured blocker report includes follow-up evidence and a sprint plan is available",
        )
    return WorkerTriageDecision(
        recommended_action="needs_follow_up_candidate",
        recommended_operator_decision="request_changes",
        reason="structured blocker report needs an engineering-lead follow-up proposal",
    )


def _superseding_follow_up_item(packet: dict[str, Any]) -> dict[str, Any] | None:
    for item in packet["related_items"]:
        if item["kind"] == "sprint_task_candidate" and item["relationship"] == "superseding":
            return item
    return None


def _follow_up_is_completed(item: dict[str, Any] | None) -> bool:
    if item is None:
        return False
    promoted_task_id = item.get("promoted_task_id")
    if not promoted_task_id:
        return False
    return item.get("promoted_task_status") == "merged"


def _is_transport_failure(result: dict[str, Any]) -> bool:
    failures = clean_list(result.get("failures"))
    return bool(failures) and any("worker model exited with code" in failure for failure in failures)


def _is_missing_historical_result(result: dict[str, Any]) -> bool:
    availability = result.get("artifact_availability")
    failures = clean_list(result.get("failures"))
    return (
        isinstance(availability, dict)
        and availability.get("available") is False
        and availability.get("reason") == "missing_file"
        and any("historical worker result unavailable" in failure for failure in failures)
    )


def _has_ownership_blocker_without_report(result: dict[str, Any]) -> bool:
    if isinstance(result.get("blocker_report"), dict):
        return False
    if result.get("test_status") == "passed" and not clean_list(result.get("failures")):
        return False
    text = " ".join(clean_list(result.get("failures")) + [str(result.get("notes") or "")]).lower()
    return "ownership" in text or "owned path" in text or "owned-path" in text


def _has_tool_contract_error(result: dict[str, Any]) -> bool:
    return any("tool_contract_error" in failure for failure in clean_list(result.get("failures")))


def _has_result_contract_error(result: dict[str, Any]) -> bool:
    return any("result_contract_error" in failure for failure in clean_list(result.get("failures")))


def _has_tool_policy_blocker(result: dict[str, Any]) -> bool:
    failures = " ".join(clean_list(result.get("failures"))).lower()
    return (
        "tool_policy_blocker" in failures
        or "permission_denied" in failures
        or "not in the configured allowlist" in failures
    )


def _has_permanently_denied_tool_command(result: dict[str, Any]) -> bool:
    failures = " ".join(clean_list(result.get("failures"))).lower()
    return (
        "arbitrary interpreter evaluation commands are forbidden" in failures
        or "arbitrary shell evaluation commands are forbidden" in failures
        or "test_command must be an exact recognized test, build, check, or program-start command" in failures
    )


def _has_rejected_allowlist_request(result: dict[str, Any]) -> bool:
    statuses = result.get("allowlist_request_statuses")
    return isinstance(statuses, dict) and any(status == "rejected" for status in statuses.values())


def _is_unclear_requirements_blocker(result: dict[str, Any]) -> bool:
    blocker_report = result.get("blocker_report")
    if not isinstance(blocker_report, dict):
        return False
    blocker_type = str(blocker_report.get("blocker_type") or "").strip()
    return blocker_type == "unclear_requirements"


def _needs_implementation_review(result: dict[str, Any]) -> bool:
    return bool(
        result.get("changed_files")
        or _is_verified_no_change_result(result)
        or _has_structured_deliverables(result)
        or _has_path_expansion_requests(result)
    )


def _implementation_review_reason(result: dict[str, Any]) -> str:
    if result.get("changed_files"):
        return "worker changed files and needs implementation review"
    if _has_path_expansion_requests(result):
        return "worker requested path expansion and needs implementation review"
    if _has_structured_deliverables(result):
        return "worker submitted structured deliverables for implementation review"
    return "worker completed a no-change task with acceptance evidence"


def _is_verified_no_change_result(result: dict[str, Any]) -> bool:
    if clean_list(result.get("failures")):
        return False
    if not clean_list(result.get("acceptance_criteria_coverage")):
        return False
    test_status = result.get("test_status")
    if test_status == "passed":
        return True
    return test_status in {"not_run", "not_applicable"}


def _has_structured_deliverables(result: dict[str, Any]) -> bool:
    deliverables = result.get("deliverables")
    return isinstance(deliverables, list) and any(isinstance(item, dict) for item in deliverables)


def _has_path_expansion_requests(result: dict[str, Any]) -> bool:
    requests = result.get("path_expansion_requests")
    return isinstance(requests, list) and any(isinstance(item, dict) for item in requests)
