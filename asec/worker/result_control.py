"""Deterministic consistency checks for worker result packages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


FILE_CHANGE_DELIVERABLE_TYPES = {"code_change", "test_change", "docs_change", "tooling_change"}


@dataclass(frozen=True)
class ControlledWorkerResult:
    deliverables: list[dict[str, Any]]
    acceptance_criteria_coverage: list[str]
    validation_obligations: list[dict[str, Any]]
    failures: list[str]


def enforce_result_control(
    *,
    changed_files: list[str],
    current_changed_files: list[str] | None = None,
    deliverables: list[dict[str, Any]],
    reported_acceptance_coverage: list[str],
    allowed_acceptance_criteria: list[str],
    reported_validation_obligations: list[dict[str, Any]] | None = None,
    validation_obligations: list[dict[str, Any]] | None = None,
    tests_run: list[str] | None = None,
    test_status: str = "not_run",
    strict_acceptance_coverage: bool = False,
) -> ControlledWorkerResult:
    """Reject impossible file-change claims before model-driven/local review."""

    controlled_deliverables: list[dict[str, Any]] = []
    failures: list[str] = []
    controlled_coverage = _controlled_acceptance_coverage(
        reported_acceptance_coverage,
        allowed_acceptance_criteria=allowed_acceptance_criteria,
        strict_acceptance_coverage=strict_acceptance_coverage,
        failures=failures,
    )
    controlled_obligations, obligation_failures = _controlled_validation_obligations(
        validation_obligations or [],
        reported_validation_obligations=reported_validation_obligations or [],
        acceptance_coverage=controlled_coverage,
        tests_run=tests_run or [],
        test_status=test_status,
    )
    failures.extend(obligation_failures)
    changed_file_set = {path for path in changed_files if path}
    current_changed_file_set = {
        path for path in (current_changed_files if current_changed_files is not None else changed_files) if path
    }
    for deliverable in deliverables:
        controlled = dict(deliverable)
        deliverable_id = str(controlled.get("id") or f"D{len(controlled_deliverables) + 1}")
        deliverable_type = str(controlled.get("type") or "")
        status = str(controlled.get("status") or "")
        if bool(controlled.get("required", True)) and status == "satisfied":
            mismatch = _satisfied_claim_mismatch(
                deliverable_id=deliverable_id,
                deliverable_type=deliverable_type,
                changed_files=changed_file_set,
                current_changed_files=current_changed_file_set,
                evidence=controlled.get("evidence"),
            )
            if mismatch:
                controlled["status"] = "unsatisfied"
                _append_control_evidence(controlled, mismatch)
                failures.append(mismatch)
        controlled_deliverables.append(controlled)
    return ControlledWorkerResult(
        deliverables=controlled_deliverables,
        acceptance_criteria_coverage=controlled_coverage,
        validation_obligations=controlled_obligations,
        failures=failures,
    )


def _controlled_validation_obligations(
    validation_obligations: list[dict[str, Any]],
    *,
    reported_validation_obligations: list[dict[str, Any]],
    acceptance_coverage: list[str],
    tests_run: list[str],
    test_status: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    if not validation_obligations:
        return [], []
    from .validation_obligations import evaluate_validation_obligations

    return evaluate_validation_obligations(
        obligations=validation_obligations,
        reported_obligations=reported_validation_obligations,
        acceptance_coverage=acceptance_coverage,
        tests_run=tests_run,
        test_status=test_status,
    )


def _controlled_acceptance_coverage(
    reported_acceptance_coverage: list[str],
    *,
    allowed_acceptance_criteria: list[str],
    strict_acceptance_coverage: bool,
    failures: list[str],
) -> list[str]:
    if not reported_acceptance_coverage:
        return []
    if not strict_acceptance_coverage:
        return list(reported_acceptance_coverage)
    allowed = {criterion for criterion in allowed_acceptance_criteria if criterion}
    if not allowed:
        return list(reported_acceptance_coverage)
    controlled: list[str] = []
    for criterion in reported_acceptance_coverage:
        if criterion in allowed:
            controlled.append(criterion)
            continue
        # Coverage is scoped evidence, not a model assertion we need to
        # punish.  Drop an unowned claim so it cannot prove parent work, but
        # do not turn an otherwise verified slice into a retry solely because
        # the model narrated broader success.
    return controlled


def _satisfied_claim_mismatch(
    *,
    deliverable_id: str,
    deliverable_type: str,
    changed_files: set[str],
    current_changed_files: set[str],
    evidence: Any,
) -> str | None:
    if deliverable_type in FILE_CHANGE_DELIVERABLE_TYPES:
        if not changed_files:
            return (
                f"result_contract_error: deliverable {deliverable_id} claimed satisfied {deliverable_type} "
                "without recorded changed files; make the code change through supervised edit tools, "
                "or report analysis_report/no_change_decision if no code change was actually needed"
            )
        if not _has_matching_changed_file_evidence(evidence, changed_files):
            return (
                f"result_contract_error: deliverable {deliverable_id} claimed satisfied {deliverable_type} "
                "without changed_file evidence matching recorded changed files"
            )
    # "No change" describes this attempt, not the whole repair lineage. A
    # verification continuation can truthfully make no edit after an earlier
    # attempt supplied the implementation change.
    if deliverable_type == "no_change_decision" and current_changed_files:
        return (
            f"result_contract_error: deliverable {deliverable_id} claimed satisfied no_change_decision "
            "while changed files were recorded; report the concrete code/test/docs deliverable instead"
        )
    return None


def _has_matching_changed_file_evidence(evidence: Any, changed_files: set[str]) -> bool:
    if not isinstance(evidence, list):
        return False
    for item in evidence:
        if not isinstance(item, dict):
            continue
        if str(item.get("type") or "") != "changed_file":
            continue
        if str(item.get("ref") or "") in changed_files:
            return True
    return False


def _append_control_evidence(deliverable: dict[str, Any], message: str) -> None:
    evidence = deliverable.get("evidence")
    evidence_items = list(evidence) if isinstance(evidence, list) else []
    evidence_items.append({"type": "result_contract", "ref": message, "status": "failed"})
    deliverable["evidence"] = evidence_items
