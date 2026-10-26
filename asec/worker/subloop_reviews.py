"""Deterministic local review rules for worker-subloop attempts.

The worker-team subloop uses these rules to decide whether a worker attempt is
accepted locally, retried with actionable feedback, or blocked for escalation.
They validate deliverable evidence, blockers, test status, and regression
coverage expectations before a subloop can succeed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..review.quality_benchmarks import (
    has_regression_coverage_evidence,
    is_code_path,
    regression_coverage_command_text,
    requires_regression_coverage_benchmark,
)
from .execution_results import WorkerExecutionResult
from .models import WorkerReviewCreate
from .task_intent import classify_task_intent_metadata


@dataclass(frozen=True)
class LocalReviewFailureClassification:
    nonblocking_analysis_failure: bool
    has_changed_files: bool
    has_only_analysis_deliverables: bool
    matched_nonblocking_reason: str | None


def classify_local_review_failure(failure: str, result: dict[str, Any]) -> LocalReviewFailureClassification:
    has_changed_files = _has_changed_files(result)
    has_only_analysis_deliverables = _has_only_analysis_deliverables(result)
    text = failure.lower()
    matched_reason: str | None = None
    if not has_changed_files and has_only_analysis_deliverables:
        if "no focused tests were run" in text:
            matched_reason = "analysis_result_without_focused_tests"
        elif "test gap" in text or "tests are missing" in text:
            matched_reason = "analysis_result_reports_test_gap"
    if matched_reason is None:
        schema_or_supervision_marker = any(
            marker in text for marker in ["schema_invalid", "tool_contract_error", "supervisor", "read_file"]
        )
        corrected_marker = any(
            marker in text
            for marker in ["corrected", "reconciled", "not used as evidence", "not used as completion evidence"]
        )
        if schema_or_supervision_marker and corrected_marker:
            matched_reason = "corrected_supervised_tool_issue"
    return LocalReviewFailureClassification(
        nonblocking_analysis_failure=matched_reason is not None,
        has_changed_files=has_changed_files,
        has_only_analysis_deliverables=has_only_analysis_deliverables,
        matched_nonblocking_reason=matched_reason,
    )


def attempt_status_from_execution(execution: WorkerExecutionResult) -> str:
    if execution.exit_code != 0:
        return "failed"
    if execution.failures:
        return "blocked"
    return "submitted"


def local_review_from_triage(worker_run_id: str, triage: dict[str, Any]) -> WorkerReviewCreate:
    action = triage["recommended_action"]
    if action in {"needs_follow_up_candidate", "create_follow_up_candidate", "request_structured_blocker_or_follow_up"} and _is_deferred_parent_slice_with_only_parent_failures(
        triage
    ):
        return _implementation_review(worker_run_id, triage)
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
    if action == "retry_model_invocation":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[triage["reason"], "The model invocation ended before producing a complete worker result."],
            required_changes=["Retry the worker slice with the same scope and provide the complete result package."],
            tests_reviewed=[],
            architecture_alignment="No implementation evidence is accepted from the incomplete model invocation",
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
    if action == "request_result_contract_correction":
        result = triage.get("related_work_packet", {}).get("subject", {}).get("result") or {}
        result_contract_failures = [
            str(failure)
            for failure in result.get("failures", [])
            if isinstance(failure, str) and "result_contract_error" in failure
        ]
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[triage["reason"], "Worker submitted result claims contradicted by recorded execution evidence"],
            required_changes=result_contract_failures + [
                "Retry with a result package that only marks code/test/docs/tooling deliverables satisfied "
                "when recorded changed_files and changed_file evidence prove the change; otherwise report "
                "analysis_report or no_change_decision with concrete prose evidence"
            ],
            tests_reviewed=[],
            architecture_alignment="Result package correction is required before implementation review",
        )
    if action == "request_denied_tool_command_correction":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[triage["reason"], "The requested command is permanently forbidden and cannot be allowlisted"],
            required_changes=[
                "Retry with an allowed validation command, structured inspected-fact evidence, or prose/report evidence "
                "instead of arbitrary shell, interpreter eval, generic utility, or inline-script execution"
            ],
            tests_reviewed=[],
            architecture_alignment="Validation method must comply with supervised tool policy before implementation review",
        )
    if action == "request_tool_policy_remediation":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="block",
            findings=[triage["reason"], "Worker requested a supervised tool command that current policy denies"],
            required_changes=[
                "Escalate to engineering lead to either add the needed command to the allowlist "
                "or choose an already allowed validation command; if the target environment is missing a "
                "dependency, request its installation or an approved target runtime"
            ],
            tests_reviewed=[],
            architecture_alignment="Blocked on tool policy, not implementation evidence",
        )
    if action == "retry_resolved_tool_policy":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[triage["reason"]],
            required_changes=[
                "Retry the worker-team subloop now that the requested repository-scoped test command is approved",
                "Run the approved command and include its result in tests_run before submitting again",
            ],
            tests_reviewed=[],
            architecture_alignment="Tool policy blocker resolved; implementation retry can proceed inside the worker subloop",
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
    if action == "request_pm_clarification":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="block",
            findings=[triage["reason"], "Worker-team lead requires engineering lead PM clarification before retry"],
            required_changes=["Escalate the unclear requirement to PM/client before retrying implementation"],
            tests_reviewed=[],
            architecture_alignment="Blocked on product or requirements ambiguity",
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
    failures = _blocking_failures(result)
    test_status = result.get("test_status")
    acceptance_coverage = result.get("acceptance_criteria_coverage", [])
    tests_run = result.get("tests_run", [])
    subject = triage.get("related_work_packet", {}).get("subject", {})
    validation_scope = _subject_validation_scope(subject)
    task_intent = _subject_task_intent(subject)
    discovery_only_completion = (
        task_intent.requires_implementation
        and task_intent.has_discovery_activity
    )
    if test_status == "blocked" and not failures:
        test_status = "not_run"
    deliverable_failures = _deliverable_validation_failures(result, failures=failures, test_status=test_status)
    no_change_pressure_failures = _no_change_pressure_failures(
        result,
        discovery_only_completion=discovery_only_completion,
    )
    changed_code_files = [path for path in changed_files if is_code_path(path)]
    interrupted_failure = next(
        (failure for failure in failures if failure.startswith("worker model exited with code 130")),
        None,
    )
    if interrupted_failure:
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[
                "Worker model invocation was interrupted before the result package was complete",
                triage["reason"],
            ],
            required_changes=[
                "Retry the interrupted worker slice; do not treat the partial result as an implementation failure",
                *_test_evidence_requirements(subject),
            ],
            tests_reviewed=[],
            architecture_alignment="Retry required before implementation evidence can be reviewed",
        )
    if _can_defer_validation_failures(subject=subject, validation_scope=validation_scope, changed_files=changed_files, failures=failures):
        ownership_note = _validation_ownership_note(subject)
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="approve",
            findings=[
                "Worker changed files for an intermediate slice; parent-suite failures are deferred to final validation",
                ownership_note,
                triage["reason"],
            ],
            tests_reviewed=tests_run or ["parent validation deferred until dependent slices complete"],
            architecture_alignment="Within submitted worker-result scope; final parent validation remains required",
        )
    if _can_accept_deferred_no_change_verification(
        validation_scope=validation_scope,
        changed_files=changed_files,
        failures=failures,
        test_status=test_status,
        tests_run=tests_run,
        acceptance_coverage=acceptance_coverage,
    ):
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="approve",
            findings=[
                "Deferred parent slice needed no new edits because existing implementation already satisfied its checks",
                triage["reason"],
            ],
            tests_reviewed=tests_run,
            architecture_alignment="Accepted as verification-only deferred slice with passing test evidence",
        )
    regression_benchmarks = triage.get("repo_regression_benchmarks", {})
    missing_regression_coverage = (
        bool(changed_code_files)
        and requires_regression_coverage_benchmark(regression_benchmarks)
        and not has_regression_coverage_evidence(tests_run)
    )
    no_change_completion = (
        not changed_files
        and not failures
        and not deliverable_failures
        and not no_change_pressure_failures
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
        required_changes.extend(_test_evidence_requirements(subject))
    if failures:
        required_changes.append("Resolve worker-reported failures before local subloop acceptance")
    required_changes.extend(deliverable_failures)
    required_changes.extend(no_change_pressure_failures)
    if missing_regression_coverage:
        minimum_percent = (
            regression_benchmarks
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


def _is_deferred_parent_slice_with_only_parent_failures(triage: dict[str, Any]) -> bool:
    subject = triage.get("related_work_packet", {}).get("subject", {})
    result = subject.get("result") if isinstance(subject, dict) else None
    if not isinstance(result, dict):
        return False
    failures = _blocking_failures(result)
    return (
        _subject_validation_scope(subject) == "deferred_parent"
        and bool(result.get("changed_files"))
        and bool(failures)
        and all(_is_deferred_parent_validation_failure(failure) for failure in failures)
    )


def _no_change_pressure_failures(
    result: dict[str, Any],
    *,
    discovery_only_completion: bool,
) -> list[str]:
    changed_files = result.get("changed_files", [])
    if changed_files:
        return []
    if discovery_only_completion:
        return [
            "Do not complete implementation/refactor work by only finding, locating, confirming, or mapping files; "
            "continue into a bounded code change, submit a concrete no_change_decision, or report a structured blocker"
        ]
    return []


def _subject_task_intent(subject: dict[str, Any]) -> Any:
    for metadata_key in ["worker_run_metadata", "task_metadata", "metadata"]:
        metadata = subject.get(metadata_key)
        if isinstance(metadata, dict):
            task_intent = metadata.get("task_intent")
            if isinstance(task_intent, dict):
                return classify_task_intent_metadata(task_intent)
    return classify_task_intent_metadata(None)


def _subject_validation_scope(subject: dict[str, Any]) -> str:
    for metadata_key in ["worker_run_metadata", "task_metadata", "metadata"]:
        metadata = subject.get(metadata_key)
        if not isinstance(metadata, dict):
            continue
        scope = str(metadata.get("validation_scope") or "").strip()
        if scope in {"slice", "parent", "deferred_parent"}:
            return scope
        team_task_metadata = metadata.get("worker_team_task_metadata")
        if isinstance(team_task_metadata, dict):
            scope = str(team_task_metadata.get("validation_scope") or "").strip()
            if scope in {"slice", "parent", "deferred_parent"}:
                return scope
    return "slice"


def _is_deferred_parent_validation_failure(failure: str) -> bool:
    text = failure.lower()
    if (
        "importerror" in text
        or "modulenotfounderror" in text
        or "syntaxerror" in text
        or "error collecting" in text
        or "interrupted:" in text
    ):
        return False
    return (
        ("tool request" in text and "failed" in text)
        or "command failed" in text
        or "test_status is failed" in text
    )


def _can_defer_validation_failures(
    *,
    subject: dict[str, Any],
    validation_scope: str,
    changed_files: list[Any],
    failures: list[str],
) -> bool:
    if validation_scope not in {"slice", "deferred_parent"}:
        return False
    if not (changed_files and failures and all(_is_deferred_parent_validation_failure(failure) for failure in failures)):
        return False
    contract = _subject_validation_contract(subject)
    if not contract:
        return True
    return bool(_string_list(contract.get("parent_acceptance_owned")))


def _validation_ownership_note(subject: dict[str, Any]) -> str:
    contract = _subject_validation_contract(subject)
    owned = _string_list(contract.get("parent_acceptance_owned")) if contract else []
    if not owned:
        return "Deferred parent-suite failures without explicit validation ownership metadata; final validation must re-check ownership."
    return "Deferred parent-suite failures under validation_contract.parent_acceptance_owned: " + "; ".join(owned)


def _subject_validation_contract(subject: dict[str, Any]) -> dict[str, Any]:
    for metadata_key in ["worker_run_metadata", "task_metadata", "metadata"]:
        metadata = subject.get(metadata_key)
        if not isinstance(metadata, dict):
            continue
        contract = metadata.get("validation_contract")
        if isinstance(contract, dict):
            return contract
        team_task_metadata = metadata.get("worker_team_task_metadata")
        if isinstance(team_task_metadata, dict):
            contract = team_task_metadata.get("validation_contract")
            if isinstance(contract, dict):
                return contract
    return {}


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if isinstance(item, str) and item.strip()]


def _can_accept_deferred_no_change_verification(
    *,
    validation_scope: str,
    changed_files: list[Any],
    failures: list[str],
    test_status: str | None,
    tests_run: list[Any],
    acceptance_coverage: list[Any],
) -> bool:
    if validation_scope != "deferred_parent":
        return False
    if changed_files or test_status != "passed" or not tests_run or not acceptance_coverage:
        return False
    return bool(failures) and all(_is_no_change_result_contract_failure(failure) for failure in failures)


def _is_no_change_result_contract_failure(failure: str) -> bool:
    text = failure.lower()
    return (
        "result_contract_error" in text
        and "claimed satisfied" in text
        and "without recorded changed files" in text
    )


def _test_evidence_requirements(subject: dict[str, Any]) -> list[str]:
    expectations = subject.get("test_expectations", [])
    if not isinstance(expectations, list):
        return []
    commands = [str(item).strip() for item in expectations if str(item).strip()]
    if not commands:
        return []
    return ["Run and report passing evidence for the task test expectation(s): " + "; ".join(commands)]


def _deliverable_validation_failures(
    result: dict[str, Any],
    *,
    failures: list[str] | None = None,
    test_status: str | None = None,
) -> list[str]:
    deliverables = result.get("deliverables", [])
    if not isinstance(deliverables, list) or not deliverables:
        return []
    failures = failures if failures is not None else result.get("failures", [])
    changed_files = result.get("changed_files", [])
    result_metadata = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}
    current_changed_files = result_metadata.get("current_changed_files", changed_files)
    if not isinstance(current_changed_files, list):
        current_changed_files = changed_files
    tests_run = result.get("tests_run", [])
    test_status = test_status if test_status is not None else result.get("test_status")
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
                current_changed_files=current_changed_files,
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
    current_changed_files: list[str],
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
    if deliverable_type == "no_change_decision" and current_changed_files:
        validation_failures.append(f"Required deliverable {deliverable_id} is no_change_decision but files changed")
    if deliverable_type in {"prose_answer", "analysis_report"} and not _has_prose_evidence(evidence_items):
        validation_failures.append(f"Required deliverable {deliverable_id} lacks prose/report evidence")
    if deliverable_type in {"code_change", "test_change", "tooling_change"} and test_status == "passed" and not tests_run:
        validation_failures.append(f"Required deliverable {deliverable_id} reports passing tests without tests_run evidence")
    return validation_failures


def _evidence_status(evidence: dict[str, Any]) -> str:
    return str(evidence.get("status") or "").strip().lower()


def _has_prose_evidence(evidence_items: list[Any]) -> bool:
    prose_types = {"prose_artifact", "report", "final_answer", "inspected_fact"}
    return any(
        isinstance(item, dict)
        and str(item.get("type") or "") in prose_types
        and bool(str(item.get("summary") or item.get("ref") or "").strip())
        for item in evidence_items
    )


def _blocking_failures(result: dict[str, Any]) -> list[str]:
    raw_failures = result.get("failures", [])
    if not isinstance(raw_failures, list):
        return []
    return [
        str(failure)
        for failure in raw_failures
        if isinstance(failure, str) and not _is_nonblocking_analysis_failure(failure, result)
    ]


def _is_nonblocking_analysis_failure(failure: str, result: dict[str, Any]) -> bool:
    return classify_local_review_failure(failure, result).nonblocking_analysis_failure


def _has_changed_files(result: dict[str, Any]) -> bool:
    changed_files = result.get("changed_files", [])
    return isinstance(changed_files, list) and bool(changed_files)


def _has_only_analysis_deliverables(result: dict[str, Any]) -> bool:
    deliverables = result.get("deliverables", [])
    if not isinstance(deliverables, list) or not deliverables:
        return False
    allowed = {"analysis_report", "prose_answer", "no_change_decision", "blocker_report"}
    for deliverable in deliverables:
        if not isinstance(deliverable, dict):
            return False
        if str(deliverable.get("type") or "") not in allowed:
            return False
    return True
