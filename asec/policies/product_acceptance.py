from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from asec.worker.task_intent import classify_task_intent_metadata


ProductAcceptanceStatus = Literal[
    "completed",
    "completed_with_minor_issues",
    "blocked_with_actionable_reason",
    "failed_in_execution",
    "failed_product_goal",
    "false_success",
]


@dataclass(frozen=True)
class ProductAcceptance:
    status: ProductAcceptanceStatus
    reason: str
    evidence: list[str]

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "reason": self.reason,
            "evidence": self.evidence,
        }


def evaluate_product_acceptance(
    *,
    task: dict[str, Any],
    result: dict[str, Any] | None,
    node_status: str | None = None,
) -> ProductAcceptance:
    if result is None:
        return ProductAcceptance(
            status="failed_product_goal",
            reason="task has no worker result to evaluate against the product objective",
            evidence=[],
        )

    failures = _string_list(result.get("failures"))
    changed_files = _string_list(result.get("changed_files"))
    tests_run = _string_list(result.get("tests_run"))
    acceptance_coverage = _string_list(result.get("acceptance_criteria_coverage"))
    blocker_report = result.get("blocker_report")
    test_status = str(result.get("test_status") or "")
    task_intent = classify_task_intent_metadata(_task_intent_metadata(task, result))

    if isinstance(blocker_report, dict):
        return ProductAcceptance(
            status="blocked_with_actionable_reason",
            reason="worker reported a structured blocker instead of claiming completion",
            evidence=_evidence(changed_files, tests_run, acceptance_coverage),
        )
    if failures:
        return ProductAcceptance(
            status="failed_in_execution",
            reason="worker result contains execution failures",
            evidence=[*failures, *_evidence(changed_files, tests_run, acceptance_coverage)],
        )
    if task_intent.requires_implementation and not changed_files:
        if node_status in {"accepted", "approved", "completed", "succeeded"}:
            return ProductAcceptance(
                status="false_success",
                reason="implementation task was marked successful without recorded code changes or a blocker",
                evidence=_evidence(changed_files, tests_run, acceptance_coverage),
            )
        return ProductAcceptance(
            status="failed_product_goal",
            reason="implementation task produced no recorded code changes or blocker",
            evidence=_evidence(changed_files, tests_run, acceptance_coverage),
        )
    if changed_files and test_status != "passed":
        return ProductAcceptance(
            status="completed_with_minor_issues",
            reason=f"worker changed files but verification is not fully passing: {test_status or 'unknown'}",
            evidence=_evidence(changed_files, tests_run, acceptance_coverage),
        )
    if not changed_files and not acceptance_coverage:
        return ProductAcceptance(
            status="failed_product_goal",
            reason="worker result has no changed files and no acceptance evidence",
            evidence=[],
        )
    return ProductAcceptance(
        status="completed",
        reason="worker result contains evidence tied to the requested deliverable",
        evidence=_evidence(changed_files, tests_run, acceptance_coverage),
    )


def _task_intent_metadata(task: dict[str, Any], result: dict[str, Any]) -> dict[str, Any] | None:
    for source in [
        task.get("metadata"),
        task.get("worker_run_metadata"),
        task.get("task_metadata"),
        result.get("metadata"),
    ]:
        if isinstance(source, dict) and isinstance(source.get("task_intent"), dict):
            return source["task_intent"]
    return None


def _evidence(changed_files: list[str], tests_run: list[str], acceptance_coverage: list[str]) -> list[str]:
    evidence = []
    evidence.extend(f"changed_file:{path}" for path in changed_files)
    evidence.extend(f"test:{test}" for test in tests_run)
    evidence.extend(f"acceptance:{criterion}" for criterion in acceptance_coverage)
    return evidence


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item)]
