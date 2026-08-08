"""Deterministic local review rules for worker-subloop attempts.

The worker-team subloop uses these rules to decide whether a worker attempt is
accepted locally, retried with actionable feedback, or blocked for escalation.
They validate deliverable evidence, blockers, test status, and regression
coverage expectations before a subloop can succeed.
"""

from __future__ import annotations

from typing import Any

from ..review.quality_benchmarks import (
    has_regression_coverage_evidence,
    is_code_path,
    regression_coverage_command_text,
)
from .execution_results import WorkerExecutionResult
from .models import WorkerReviewCreate


def attempt_status_from_execution(execution: WorkerExecutionResult) -> str:
    if execution.exit_code != 0:
        return "failed"
    if execution.failures:
        return "blocked"
    return "submitted"


def local_review_from_triage(worker_run_id: str, triage: dict[str, Any]) -> WorkerReviewCreate:
    action = triage["recommended_action"]
    if action == "implementation_review":
        return _implementation_review(worker_run_id, triage)
    if action == "reject_attempt":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="block",
            findings=[
                triage["reason"],
                "No implementation or structured blocker evidence is available for local subloop review",
            ],
            required_changes=["Retry the task after resolving the worker transport or initialization failure"],
            tests_reviewed=[],
            architecture_alignment="No implementation evidence to review",
        )
    if action == "request_tool_contract_correction":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[triage["reason"], "Worker submitted invalid supervised tool request schemas"],
            required_changes=["Retry with valid supervised tool request argument contracts"],
            tests_reviewed=[],
            architecture_alignment="Tool contract correction is required before implementation review",
        )
    if action in {"needs_follow_up_candidate", "create_follow_up_candidate"}:
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="block",
            findings=[triage["reason"], "Worker result is blocked on scope or follow-up task creation"],
            required_changes=["Create or link the required follow-up task before retrying this implementation"],
            tests_reviewed=[],
            architecture_alignment="Blocked on scoped follow-up before local retry",
        )
    if action == "request_structured_blocker_or_follow_up":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[triage["reason"], "Worker result needs structured blocker handling before retry"],
            required_changes=["Submit or link structured blocker follow-up evidence before retrying"],
            tests_reviewed=[],
            architecture_alignment="Requires scoped blocker repair before local retry",
        )
    return WorkerReviewCreate(
        worker_run_id=worker_run_id,
        verdict="needs_human",
        findings=[triage["reason"]],
        required_changes=[],
        tests_reviewed=[],
        architecture_alignment="Local subloop review could not classify this worker result deterministically",
    )


def attempt_status_from_review(review: WorkerReviewCreate) -> str:
    if review.verdict == "approve":
        return "succeeded"
    if review.verdict == "request_changes":
        return "retry_requested"
    return "blocked"


def critique_from_review(review: WorkerReviewCreate) -> str:
    parts = review.required_changes or review.findings
    return "\n".join(parts)


def _implementation_review(worker_run_id: str, triage: dict[str, Any]) -> WorkerReviewCreate:
    result = triage["related_work_packet"]["subject"]["result"] or {}
    changed_files = result.get("changed_files", [])
    failures = result.get("failures", [])
    test_status = result.get("test_status")
    acceptance_coverage = result.get("acceptance_criteria_coverage", [])
    tests_run = result.get("tests_run", [])
    deliverable_failures = _deliverable_validation_failures(result)
    changed_code_files = [path for path in changed_files if is_code_path(path)]
    missing_regression_coverage = bool(changed_code_files) and not has_regression_coverage_evidence(tests_run)
    no_change_completion = (
        not changed_files
        and not failures
        and not deliverable_failures
        and bool(acceptance_coverage)
        and test_status in {"not_run", "not_applicable", "passed"}
    )
    if no_change_completion:
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="approve",
            findings=[
                "Worker completed a no-change local subloop attempt with acceptance evidence",
                triage["reason"],
            ],
            tests_reviewed=tests_run or ["no tests run because no code changed"],
            architecture_alignment="Within submitted worker-result scope",
        )
    if (
        test_status == "passed"
        and not failures
        and not deliverable_failures
        and (changed_files or acceptance_coverage)
        and not missing_regression_coverage
    ):
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="approve",
            findings=[
                "Worker provided passing test evidence for the local subloop attempt",
                triage["reason"],
            ],
            tests_reviewed=tests_run or ["worker result reported passing tests"],
            architecture_alignment="Within submitted worker-result scope",
        )
    required_changes = []
    if test_status != "passed":
        required_changes.append(f"Provide passing test evidence before local subloop acceptance; current status is {test_status}")
    if failures:
        required_changes.append("Resolve worker-reported failures before local subloop acceptance")
    required_changes.extend(deliverable_failures)
    if missing_regression_coverage:
        minimum_percent = (
            triage.get("repo_regression_benchmarks", {})
            .get("coverage", {})
            .get("minimum_percent", 88)
        )
        required_changes.append(
            "Run repo regression coverage benchmark for changed code: "
            f"{regression_coverage_command_text()} with coverage at or above {minimum_percent}%"
        )
    return WorkerReviewCreate(
        worker_run_id=worker_run_id,
        verdict="request_changes",
        findings=[
            "Worker attempt evidence is incomplete",
            triage["reason"],
        ],
        required_changes=required_changes,
        tests_reviewed=[],
        architecture_alignment="Requires evidence correction before local subloop acceptance",
    )


def _deliverable_validation_failures(result: dict[str, Any]) -> list[str]:
    deliverables = result.get("deliverables", [])
    if not isinstance(deliverables, list) or not deliverables:
        return []
    failures = result.get("failures", [])
    changed_files = result.get("changed_files", [])
    tests_run = result.get("tests_run", [])
    test_status = result.get("test_status")
    validation_failures: list[str] = []
    for index, deliverable in enumerate(deliverables):
        if not isinstance(deliverable, dict):
            validation_failures.append(f"deliverables[{index}] must be an object")
            continue
        if not bool(deliverable.get("required", True)):
            continue
        status = str(deliverable.get("status") or "")
        deliverable_id = deliverable.get("id") or index + 1
        if status != "satisfied":
            validation_failures.append(f"Required deliverable {deliverable_id} is {status or 'missing status'}")
            continue
        validation_failures.extend(
            _satisfied_deliverable_validation_failures(
                deliverable,
                changed_files=changed_files,
                tests_run=tests_run,
                test_status=test_status,
                failures=failures,
            )
        )
    return validation_failures


def _satisfied_deliverable_validation_failures(
    deliverable: dict[str, Any],
    *,
    changed_files: list[str],
    tests_run: list[str],
    test_status: str | None,
    failures: list[str],
) -> list[str]:
    deliverable_id = deliverable.get("id") or "unnamed deliverable"
    deliverable_type = str(deliverable.get("type") or "")
    evidence = deliverable.get("evidence", [])
    evidence_items = evidence if isinstance(evidence, list) else []
    validation_failures: list[str] = []
    if failures:
        validation_failures.append(f"Required deliverable {deliverable_id} is marked satisfied while worker failures exist")
    if not evidence_items:
        validation_failures.append(f"Required deliverable {deliverable_id} is marked satisfied without evidence")
    if any(_evidence_status(item) in {"failed", "not_run", "blocked"} for item in evidence_items if isinstance(item, dict)):
        validation_failures.append(f"Required deliverable {deliverable_id} has non-passing evidence")
    if deliverable_type in {"code_change", "test_change", "docs_change", "tooling_change"} and not changed_files:
        validation_failures.append(f"Required deliverable {deliverable_id} is {deliverable_type} but no changed files were recorded")
    if deliverable_type in {"code_change", "test_change", "tooling_change"} and test_status != "passed":
        validation_failures.append(
            f"Required deliverable {deliverable_id} depends on tests but worker test_status is {test_status}"
        )
    if deliverable_type == "no_change_decision" and changed_files:
        validation_failures.append(f"Required deliverable {deliverable_id} is no_change_decision but files changed")
    if deliverable_type in {"prose_answer", "analysis_report"} and not _has_prose_evidence(evidence_items):
        validation_failures.append(f"Required deliverable {deliverable_id} lacks prose/report evidence")
    if deliverable_type in {"code_change", "test_change", "tooling_change"} and test_status == "passed" and not tests_run:
        validation_failures.append(f"Required deliverable {deliverable_id} reports passing tests without tests_run evidence")
    return validation_failures


def _evidence_status(evidence: dict[str, Any]) -> str:
    return str(evidence.get("status") or "").strip().lower()


def _has_prose_evidence(evidence_items: list[Any]) -> bool:
    prose_types = {"prose_artifact", "report", "final_answer"}
    return any(isinstance(item, dict) and str(item.get("type") or "") in prose_types for item in evidence_items)
