"""Deterministic consistency checks for worker result packages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


FILE_CHANGE_DELIVERABLE_TYPES = {"code_change", "test_change", "docs_change", "tooling_change"}


@dataclass(frozen=True)
class ControlledWorkerResult:
    deliverables: list[dict[str, Any]]
    failures: list[str]


def enforce_result_control(
    *,
    changed_files: list[str],
    deliverables: list[dict[str, Any]],
) -> ControlledWorkerResult:
    """Reject impossible file-change claims before model-driven/local review."""

    controlled_deliverables: list[dict[str, Any]] = []
    failures: list[str] = []
    changed_file_set = {path for path in changed_files if path}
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
                evidence=controlled.get("evidence"),
            )
            if mismatch:
                controlled["status"] = "unsatisfied"
                _append_control_evidence(controlled, mismatch)
                failures.append(mismatch)
        controlled_deliverables.append(controlled)
    return ControlledWorkerResult(deliverables=controlled_deliverables, failures=failures)


def _satisfied_claim_mismatch(
    *,
    deliverable_id: str,
    deliverable_type: str,
    changed_files: set[str],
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
    if deliverable_type == "no_change_decision" and changed_files:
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
