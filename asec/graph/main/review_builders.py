from __future__ import annotations

from typing import Any

from asec.policies import evaluate_product_acceptance, worker_subloop_review_policy_outcome
from asec.review.quality_benchmarks import (
    has_regression_coverage_evidence,
    is_code_path,
    regression_coverage_command_text,
    requires_regression_coverage_benchmark,
)
from asec.worker.models import WorkerReviewCreate


def triage_action(triage: dict[str, Any]) -> str:
    return str(triage["recommended_action"])


def triage_policy_outcome(triage: dict[str, Any]) -> dict[str, Any]:
    outcome = triage.get("policy_outcome")
    return dict(outcome) if isinstance(outcome, dict) else {}


def worker_review_policy_outcome(
    triage: dict[str, Any],
    *,
    verdict: str,
    product_acceptance: Any,
) -> dict[str, Any]:
    if verdict == "approve":
        outcome = worker_subloop_review_policy_outcome(
            recommended_action="implementation_review",
            verdict="approve",
            reason=product_acceptance.reason,
        ).to_dict()
    else:
        outcome = triage_policy_outcome(triage)
    outcome["product_acceptance"] = product_acceptance.to_dict()
    return outcome


def deterministic_worker_review(worker_run_id: str, triage: dict[str, Any]) -> WorkerReviewCreate:
    subject = triage["related_work_packet"]["subject"]
    result = subject["result"] or {}
    product_acceptance = evaluate_product_acceptance(
        task=subject,
        result=result,
        node_status="accepted" if triage_action(triage) == "implementation_review" else None,
    )
    changed_files = result.get("changed_files", [])
    failures = result.get("failures", [])
    test_status = result.get("test_status")
    acceptance_coverage = result.get("acceptance_criteria_coverage", [])
    tests_run = result.get("tests_run", [])
    changed_code_files = [path for path in changed_files if is_code_path(path)]
    regression_benchmarks = triage.get("repo_regression_benchmarks", {})
    missing_regression_coverage = (
        bool(changed_code_files)
        and requires_regression_coverage_benchmark(regression_benchmarks)
        and not has_regression_coverage_evidence(tests_run)
    )
    if (
        product_acceptance.status == "completed"
        and test_status == "passed"
        and not failures
        and (changed_files or acceptance_coverage)
        and not missing_regression_coverage
    ):
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="approve",
            findings=[
                "Worker provided passing test evidence for the submitted result",
                f"Product acceptance: {product_acceptance.status} - {product_acceptance.reason}",
                triage["reason"],
            ],
            tests_reviewed=tests_run or ["worker result reported passing tests"],
            architecture_alignment="Within submitted worker-result scope",
            policy_outcome=worker_review_policy_outcome(
                triage,
                verdict="approve",
                product_acceptance=product_acceptance,
            ),
        )
    required_changes = []
    if product_acceptance.status in {"failed_product_goal", "false_success"}:
        required_changes.append(product_acceptance.reason)
    if test_status != "passed":
        required_changes.append(f"Provide passing test evidence before operator acceptance; current status is {test_status}")
    if failures:
        required_changes.append("Resolve worker-reported failures before operator acceptance")
    if missing_regression_coverage:
        minimum_percent = regression_benchmarks.get("coverage", {}).get("minimum_percent", 88)
        required_changes.append(
            "Run repo regression coverage benchmark for changed code: "
            f"{regression_coverage_command_text()} with coverage at or above {minimum_percent}%"
        )
    return WorkerReviewCreate(
        worker_run_id=worker_run_id,
        verdict="request_changes",
        findings=[
            "Worker changed files but review evidence is incomplete",
            f"Product acceptance: {product_acceptance.status} - {product_acceptance.reason}",
            triage["reason"],
        ],
        required_changes=required_changes,
        tests_reviewed=[],
        architecture_alignment="Requires repo benchmark evidence before acceptance",
        policy_outcome=worker_review_policy_outcome(
            triage,
            verdict="request_changes",
            product_acceptance=product_acceptance,
        ),
    )


def deterministic_triage_review(worker_run_id: str, triage: dict[str, Any]) -> WorkerReviewCreate:
    action = triage_action(triage)
    policy_outcome = triage_policy_outcome(triage)
    if action == "retry_model_invocation":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[
                triage["reason"],
                "The model invocation timed out before producing implementation or blocker evidence",
            ],
            required_changes=[
                "Retry the worker-team subloop with the bounded model timeout; preserve the task scope and submit evidence"
            ],
            tests_reviewed=[],
            architecture_alignment="Retryable model transport failure; no implementation evidence was produced",
            policy_outcome=policy_outcome,
        )
    if action == "reject_attempt":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="block",
            findings=[
                triage["reason"],
                "No implementation or structured blocker evidence is available for review",
            ],
            required_changes=["Retry the task after resolving the worker transport or initialization failure"],
            tests_reviewed=[],
            architecture_alignment="No implementation evidence to review",
            policy_outcome=policy_outcome,
        )
    if action == "request_structured_blocker_or_follow_up":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[
                triage["reason"],
                "Ownership blocker was reported before structured blocker evidence was available",
            ],
            required_changes=["Submit a structured blocker report or create a scoped follow-up task before retrying"],
            tests_reviewed=[],
            architecture_alignment="Requires scoped ownership repair before acceptance",
            policy_outcome=policy_outcome,
        )
    if action == "create_follow_up_candidate":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="block",
            findings=[
                triage["reason"],
                "Worker is blocked by scope and supplied a structured follow-up candidate",
            ],
            required_changes=["Promote or revise the scoped follow-up task before retrying this worker result"],
            tests_reviewed=[],
            architecture_alignment="Original implementation remains blocked until task scope is explicitly expanded",
            policy_outcome=policy_outcome,
        )
    if action == "request_pm_clarification":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="block",
            findings=[
                triage["reason"],
                "Worker-team escalation requires engineering lead to ask PM/client clarification before retry",
            ],
            required_changes=[
                "Wait for the PM clarification answer, update requirements if needed, then retry with clarified scope"
            ],
            tests_reviewed=[],
            architecture_alignment="Implementation remains blocked by requirements ambiguity",
            policy_outcome=policy_outcome,
        )
    if action == "request_tool_contract_correction":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[
                triage["reason"],
                "The worker attempted malformed tool requests instead of following the supervised tool contract",
            ],
            required_changes=[
                "Retry with valid supervised tool schemas: edit_file requires path, old, and new; "
                "test_command requires command as a non-empty argv list"
            ],
            tests_reviewed=[],
            architecture_alignment="Partial implementation cannot be accepted until tool-contract failures are corrected",
            policy_outcome=policy_outcome,
        )
    if action == "request_denied_tool_command_correction":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[
                triage["reason"],
                "The worker requested a command that supervised tool policy permanently denies or the operator rejected",
            ],
            required_changes=[
                "Retry with a safer exact command or an existing supervised tool path that does not require the denied command"
            ],
            tests_reviewed=[],
            architecture_alignment="Partial implementation cannot be accepted until denied tool-command usage is corrected",
            policy_outcome=policy_outcome,
        )
    if action == "request_tool_policy_remediation":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="block",
            findings=[
                triage["reason"],
                "The worker reached a validation step that the current supervised tool policy denies",
            ],
            required_changes=[
                "Engineering lead must either add the required command to the tool allowlist "
                "or replan the task to use an already allowed validation command"
            ],
            tests_reviewed=[],
            architecture_alignment="Implementation remains blocked by tool-policy configuration, not PM requirements",
            policy_outcome=policy_outcome,
        )
    if action == "blocked_by_existing_follow_up":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="block",
            findings=[
                triage["reason"],
                "The related-work packet contains an unresolved follow-up linked to this worker blocker",
            ],
            required_changes=["Complete the linked blocker follow-up before retrying this worker result"],
            tests_reviewed=[],
            architecture_alignment="Original implementation remains blocked by the linked follow-up relation",
            policy_outcome=policy_outcome,
        )
    if action == "recheck_blocker_after_follow_up_completion":
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=[
                triage["reason"],
                "The linked follow-up is complete, so the original task should be retried with fresh blocker evidence",
            ],
            required_changes=[
                "Retry the original task and only create another follow-up if the blocker still reproduces"
            ],
            tests_reviewed=[],
            architecture_alignment="Original implementation can continue only after the blocker is rechecked",
            policy_outcome=policy_outcome,
        )
    raise ValueError(f"unsupported triage review action: {action}")
