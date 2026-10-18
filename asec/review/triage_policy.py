from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from asec.failure_triage import triage_failure
from asec.policies import PolicyOutcome, worker_triage_policy_outcome

from .related_work import clean_list


@dataclass(frozen=True)
class WorkerTriageDecision:
    recommended_action: str
    recommended_operator_decision: str | None
    reason: str
    policy_outcome: PolicyOutcome
    failure_triage: dict[str, Any]

    @classmethod
    def create(
        cls,
        *,
        recommended_action: str,
        recommended_operator_decision: str | None,
        reason: str,
    ) -> "WorkerTriageDecision":
        return cls(
            recommended_action=recommended_action,
            recommended_operator_decision=recommended_operator_decision,
            reason=reason,
            policy_outcome=worker_triage_policy_outcome(
                recommended_action=recommended_action,
                reason=reason,
            ),
            failure_triage=triage_failure(reason).to_dict(),
        )


TRIAGE_ACTION_LABELS = {
    "needs_result": "worker_result_missing",
    "request_pm_clarification": "pm_clarification_required",
    "reject_attempt": "worker_attempt_rejected",
    "retry_model_invocation": "retryable_model_invocation",
    "request_structured_blocker_or_follow_up": "structured_blocker_required",
    "request_denied_tool_command_correction": "denied_tool_command_correction_required",
    "request_tool_policy_remediation": "tool_policy_remediation_required",
    "retry_resolved_tool_policy": "resolved_tool_policy_retry_ready",
    "request_tool_contract_correction": "tool_contract_correction_required",
    "request_result_contract_correction": "result_contract_correction_required",
    "implementation_review": "implementation_review_required",
    "needs_human_review": "human_review_required",
    "recheck_blocker_after_follow_up_completion": "blocker_recheck_required",
    "blocked_by_existing_follow_up": "existing_follow_up_blocks_retry",
    "create_follow_up_candidate": "follow_up_candidate_required",
    "needs_follow_up_candidate": "follow_up_candidate_missing",
}


def triage_action_label(recommended_action: str) -> str:
    return TRIAGE_ACTION_LABELS.get(recommended_action, "unmapped_triage_action")


@dataclass(frozen=True)
class WorkerResultFailureClassification:
    transport_failure: bool
    missing_historical_result: bool
    ownership_blocker_without_report: bool
    tool_policy_blocker: bool
    permanently_denied_tool_command: bool
    rejected_allowlist_request: bool
    tool_contract_error: bool
    result_contract_error: bool
    dependency_blocker: bool
    unstructured_failure: bool
    retryable_transport_failure: bool


def classify_worker_result_failures(result: dict[str, Any]) -> WorkerResultFailureClassification:
    records = _failure_records(result)
    if records:
        error_classes = {str(record.get("error_class") or "") for record in records}
        operator_actions = {str(record.get("operator_action") or "") for record in records}
        return WorkerResultFailureClassification(
            transport_failure=bool(error_classes & {"model_transport_failure", "model_interrupted", "model_timeout"}),
            retryable_transport_failure=any(
                record.get("error_class") in {"model_transport_failure", "model_interrupted", "model_timeout"}
                and bool(record.get("retryable", False))
                for record in records
            ),
            missing_historical_result="historical_result_unavailable" in error_classes,
            ownership_blocker_without_report="ownership_violation" in error_classes and not isinstance(result.get("blocker_report"), dict),
            tool_policy_blocker=(
                "permission_denied" in error_classes
                or "request_tool_policy_remediation" in operator_actions
                or "request_denied_tool_command_correction" in operator_actions
            ),
            permanently_denied_tool_command="request_denied_tool_command_correction" in operator_actions,
            rejected_allowlist_request=any(record.get("allowlist_status") == "rejected" for record in records),
            tool_contract_error="tool_contract_error" in error_classes,
            result_contract_error="result_contract_error" in error_classes,
            dependency_blocker="dependency_blocked" in error_classes,
            unstructured_failure=False,
        )
    failures = clean_list(result.get("failures"))
    availability = result.get("artifact_availability")
    return WorkerResultFailureClassification(
        transport_failure=False,
        missing_historical_result=(
            isinstance(availability, dict)
            and availability.get("available") is False
            and availability.get("reason") == "missing_file"
        ),
        ownership_blocker_without_report=False,
        tool_policy_blocker=False,
        permanently_denied_tool_command=False,
        rejected_allowlist_request=False,
        tool_contract_error=False,
        result_contract_error=False,
        dependency_blocker=False,
        unstructured_failure=bool(failures),
        retryable_transport_failure=False,
    )


def _failure_records(result: dict[str, Any]) -> list[dict[str, Any]]:
    records = result.get("failure_records")
    if isinstance(records, list):
        return [record for record in records if isinstance(record, dict)]
    structured_report = result.get("structured_report")
    if isinstance(structured_report, dict):
        records = structured_report.get("failure_records")
        if isinstance(records, list):
            return [record for record in records if isinstance(record, dict)]
    return []


def _all_allowlist_requests_approved(result: dict[str, Any]) -> bool:
    statuses = result.get("allowlist_request_statuses")
    return isinstance(statuses, dict) and bool(statuses) and all(status == "approved" for status in statuses.values())


def decide_worker_triage(
    result: dict[str, Any] | None,
    *,
    related_work_packet: dict[str, Any],
    existing_follow_up: dict[str, Any] | None,
    sprint_plan_id: str | None = None,
) -> WorkerTriageDecision:
    if result is None:
        return WorkerTriageDecision.create(
            recommended_action="needs_result",
            recommended_operator_decision=None,
            reason="worker run has no submitted result package",
        )
    if result.get("blocker_report") is not None:
        if _is_unclear_requirements_blocker(result):
            return _decision_with_triage(
                recommended_action="request_pm_clarification",
                recommended_operator_decision="request_changes",
                reason="worker-team blocker describes unclear product or requirements context",
                blocker_report=result.get("blocker_report"),
            )
        return _blocker_triage(
            result=result,
            related_work_packet=related_work_packet,
            existing_follow_up=existing_follow_up,
            sprint_plan_id=sprint_plan_id,
        )
    failure_classification = classify_worker_result_failures(result)
    if failure_classification.transport_failure:
        return WorkerTriageDecision.create(
            recommended_action=("retry_model_invocation" if failure_classification.retryable_transport_failure else "reject_attempt"),
            recommended_operator_decision=("request_changes" if failure_classification.retryable_transport_failure else "reject"),
            reason=(
                "retryable model transport failure produced no implementation or blocker evidence"
                if failure_classification.retryable_transport_failure
                else "model transport/init failure produced no implementation or blocker evidence"
            ),
        )
    if failure_classification.missing_historical_result:
        return WorkerTriageDecision.create(
            recommended_action="reject_attempt",
            recommended_operator_decision="reject",
            reason="historical worker result artifact is missing and cannot be reviewed",
        )
    if failure_classification.ownership_blocker_without_report:
        return WorkerTriageDecision.create(
            recommended_action="request_structured_blocker_or_follow_up",
            recommended_operator_decision="request_changes",
            reason="worker found an ownership blocker before structured blocker reporting was available",
        )
    if failure_classification.dependency_blocker:
        return WorkerTriageDecision.create(
            recommended_action="request_tool_policy_remediation",
            recommended_operator_decision="request_changes",
            reason=(
                "worker detected a missing target-repository dependency; escalate to engineering lead to install "
                "the dependency or provide an approved target runtime before retrying verification"
            ),
        )
    if failure_classification.tool_policy_blocker:
        if failure_classification.permanently_denied_tool_command or failure_classification.rejected_allowlist_request:
            return WorkerTriageDecision.create(
                recommended_action="request_denied_tool_command_correction",
                recommended_operator_decision="request_changes",
                reason="worker requested a denied supervised tool command that must be replaced",
            )
        if _all_allowlist_requests_approved(result):
            return WorkerTriageDecision.create(
                recommended_action="retry_resolved_tool_policy",
                recommended_operator_decision="request_changes",
                reason="worker tool-policy blocker was resolved; retry the team subloop now",
            )
        return WorkerTriageDecision.create(
            recommended_action="request_tool_policy_remediation",
            recommended_operator_decision="request_changes",
            reason="worker is blocked by supervised tool policy or allowlist configuration",
        )
    if failure_classification.tool_contract_error and _has_passing_code_validation(result):
        return WorkerTriageDecision.create(
            recommended_action="implementation_review",
            recommended_operator_decision=None,
            reason="worker corrected supervised tool request issues and provided passing code validation",
        )
    if failure_classification.tool_contract_error:
        return WorkerTriageDecision.create(
            recommended_action="request_tool_contract_correction",
            recommended_operator_decision="request_changes",
            reason="worker used invalid supervised tool request schemas",
        )
    if failure_classification.result_contract_error:
        return WorkerTriageDecision.create(
            recommended_action="request_result_contract_correction",
            recommended_operator_decision="request_changes",
            reason="worker result package made a claim contradicted by deterministic execution evidence",
        )
    if _needs_implementation_review(result):
        return WorkerTriageDecision.create(
            recommended_action="implementation_review",
            recommended_operator_decision=None,
            reason=_implementation_review_reason(result),
        )
    if failure_classification.unstructured_failure:
        return WorkerTriageDecision.create(
            recommended_action="request_result_contract_correction",
            recommended_operator_decision="request_changes",
            reason="worker result contains unstructured failures; retry with failure_records or a structured blocker report",
        )
    return WorkerTriageDecision.create(
        recommended_action="needs_human_review",
        recommended_operator_decision=None,
        reason="worker result has no changes and no recognized blocker classification",
    )


def _blocker_triage(
    *,
    result: dict[str, Any],
    related_work_packet: dict[str, Any],
    existing_follow_up: dict[str, Any] | None,
    sprint_plan_id: str | None,
) -> WorkerTriageDecision:
    superseding = _superseding_follow_up_item(related_work_packet)
    if existing_follow_up is not None or superseding is not None:
        follow_up = existing_follow_up or superseding
        if _follow_up_is_completed(follow_up):
            return _decision_with_triage(
                recommended_action="recheck_blocker_after_follow_up_completion",
                recommended_operator_decision="request_changes",
                reason="linked blocker follow-up is complete; re-check the original blocker before suggesting new work",
                blocker_report=result.get("blocker_report"),
            )
        return _decision_with_triage(
            recommended_action="blocked_by_existing_follow_up",
            recommended_operator_decision="request_changes",
            reason="related-work relevancy found an unresolved follow-up that blocks retrying this worker result",
            blocker_report=result.get("blocker_report"),
        )
    if sprint_plan_id is not None:
        return _decision_with_triage(
            recommended_action="create_follow_up_candidate",
            recommended_operator_decision="request_changes",
            reason="structured blocker report includes follow-up evidence and a sprint plan is available",
            blocker_report=result.get("blocker_report"),
        )
    return _decision_with_triage(
        recommended_action="needs_follow_up_candidate",
        recommended_operator_decision="request_changes",
        reason="structured blocker report needs an engineering-lead follow-up proposal",
        blocker_report=result.get("blocker_report"),
    )


def _decision_with_triage(
    *,
    recommended_action: str,
    recommended_operator_decision: str | None,
    reason: str,
    blocker_report: Any,
) -> WorkerTriageDecision:
    decision = WorkerTriageDecision.create(
        recommended_action=recommended_action,
        recommended_operator_decision=recommended_operator_decision,
        reason=reason,
    )
    if not isinstance(blocker_report, dict):
        return decision
    blocker_type = str(blocker_report.get("blocker_type") or "").strip() or None
    evidence = {
        "blocker_report": blocker_report,
        "blocked_on": blocker_report.get("blocked_on"),
        "recommended_repair": blocker_report.get("recommended_repair"),
    }
    triage = triage_failure(
        " ".join(
            str(item)
            for item in [
                blocker_type or "",
                blocker_report.get("blocked_on") or "",
                blocker_report.get("why_worker_cannot_continue") or "",
                blocker_report.get("recommended_repair") or "",
                reason,
            ]
            if item
        ),
        blocker_type=blocker_type,
        evidence=evidence,
    )
    return WorkerTriageDecision(
        recommended_action=decision.recommended_action,
        recommended_operator_decision=decision.recommended_operator_decision,
        reason=decision.reason,
        policy_outcome=decision.policy_outcome,
        failure_triage=triage.to_dict(),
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


def _has_passing_code_validation(result: dict[str, Any]) -> bool:
    changed_files = result.get("changed_files")
    tests_run = result.get("tests_run")
    return (
        isinstance(changed_files, list)
        and bool(changed_files)
        and result.get("test_status") == "passed"
        and isinstance(tests_run, list)
        and bool(tests_run)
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
