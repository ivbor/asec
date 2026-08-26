from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

import sqlite3

from asec.control.storage.repositories.tasks import get_task_sprint_id
from asec.graph.main.action_helpers import skipped_action
from asec.graph.main.results import MainTickActionResult
from asec.planning.pm import list_interview_turns
from asec.policies import evaluate_product_acceptance, worker_subloop_review_policy_outcome
from asec.review.engineering_lead import (
    create_pm_clarification_from_worker_blocker,
    ensure_worker_blocker_follow_up_relation,
    triage_worker_result,
)
from asec.review.quality_benchmarks import (
    has_regression_coverage_evidence,
    is_code_path,
    regression_coverage_command_text,
    requires_regression_coverage_benchmark,
)
from asec.runtime.config import Config
from asec.worker.storage.repositories.workers import list_worker_runs_for_main_review
from asec.worker.models import WorkerReviewCreate
from asec.worker.team_results import WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION
from asec.worker.worker_subloops import list_worker_attempts
from asec.worker.worker_teams import (
    apply_worker_team_parent_review,
    create_worker_team_parent_review,
    ensure_parent_task_needs_review_after_team_acceptance,
    list_worker_teams,
)
from asec.worker.workers import create_follow_up_task_candidate_from_worker_blocker, create_worker_review


def review_submitted_worker_results(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
    team_lead_client_factory: Any = None,
) -> list[MainTickActionResult]:
    rows = list_worker_runs_for_main_review(conn, project_id=project_id, status="submitted_for_review")
    actions: list[MainTickActionResult] = []
    for row in rows:
        try:
            sprint_plan_id = get_task_sprint_id(conn, row["task_id"])
            triage = triage_worker_result(conn, config, worker_run_id=row["id"], sprint_plan_id=sprint_plan_id)
            triage_action = _triage_action(triage)
            if triage_action == "request_pm_clarification":
                turn_id = create_pm_clarification_from_worker_blocker(
                    conn,
                    config,
                    worker_run_id=row["id"],
                    actor=actor,
                )
                actions.append(
                    MainTickActionResult(
                        action_type="pm_interview.clarification.create",
                        target_type="worker_run",
                        target_id=row["id"],
                        status="done",
                        summary="created PM clarification turn from worker-team requirements blocker",
                        metadata=_triage_metadata(triage, pm_interview_turn_id=turn_id),
                    )
                )
                review = _deterministic_triage_review(row["id"], triage)
                review_id = create_worker_review(conn, config, review, actor=actor)
                actions.append(
                    MainTickActionResult(
                        action_type="worker_review.triage",
                        target_type="worker_run",
                        target_id=row["id"],
                        status="done",
                        summary=f"created {review.verdict} engineering-lead triage review",
                        metadata=_triage_metadata(triage, pm_interview_turn_id=turn_id, review_id=review_id),
                    )
                )
                continue
            if triage_action == "create_follow_up_candidate":
                if sprint_plan_id is None:
                    raise ValueError("structured blocker follow-up requires task sprint lineage")
                candidate_id = create_follow_up_task_candidate_from_worker_blocker(
                    conn,
                    config,
                    worker_run_id=row["id"],
                    sprint_plan_id=sprint_plan_id,
                    actor=actor,
                )
                actions.append(
                    MainTickActionResult(
                        action_type="worker_blocker.follow_up_candidate.create",
                        target_type="worker_run",
                        target_id=row["id"],
                        status="done",
                        summary="created draft follow-up candidate from structured worker blocker",
                        metadata=_triage_metadata(triage, candidate_id=candidate_id, sprint_plan_id=sprint_plan_id),
                    )
                )
                review = _deterministic_triage_review(row["id"], triage)
                review_id = create_worker_review(conn, config, review, actor=actor)
                actions.append(
                    MainTickActionResult(
                        action_type="worker_review.triage",
                        target_type="worker_run",
                        target_id=row["id"],
                        status="done",
                        summary=f"created {review.verdict} engineering-lead triage review",
                        metadata=_triage_metadata(
                            triage,
                            candidate_id=candidate_id,
                            review_id=review_id,
                            sprint_plan_id=sprint_plan_id,
                        ),
                    )
                )
                continue
            if triage_action == "blocked_by_existing_follow_up":
                _ensure_relevancy_blocker_relations(conn, config, row["id"], triage, actor=actor)
            if triage_action in {
                "reject_attempt",
                "retry_model_invocation",
                "request_structured_blocker_or_follow_up",
                "request_denied_tool_command_correction",
                "request_tool_contract_correction",
                "request_tool_policy_remediation",
                "blocked_by_existing_follow_up",
                "recheck_blocker_after_follow_up_completion",
            }:
                review = _deterministic_triage_review(row["id"], triage)
                review_id = create_worker_review(conn, config, review, actor=actor)
                actions.append(
                    MainTickActionResult(
                        action_type="worker_review.triage",
                        target_type="worker_run",
                        target_id=row["id"],
                        status="done",
                        summary=f"created {review.verdict} engineering-lead triage review",
                        metadata=_triage_metadata(triage, review_id=review_id),
                    )
                )
                continue
            if triage_action != "implementation_review":
                actions.append(
                    MainTickActionResult(
                        action_type="worker_review.triage",
                        target_type="worker_run",
                        target_id=row["id"],
                        status="skipped",
                        summary=triage["reason"],
                        metadata=_triage_metadata(triage),
                    )
                )
                continue
            review = _deterministic_worker_review(row["id"], triage)
            review_id = create_worker_review(conn, config, review, actor=actor)
            actions.append(
                MainTickActionResult(
                    action_type="worker_review.create",
                    target_type="worker_run",
                    target_id=row["id"],
                    status="done",
                    summary=f"created {review.verdict} engineering-lead review",
                    metadata=_worker_review_action_metadata(triage, review, review_id=review_id),
                )
            )
        except Exception as exc:
            actions.append(skipped_action("worker_review.create", "worker_run", row["id"], exc))
    actions.extend(
        review_completed_worker_teams(
            conn,
            config,
            project_id=project_id,
            actor=actor,
            team_lead_client_factory=team_lead_client_factory,
        )
    )
    return actions


def review_completed_worker_teams(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
    team_lead_client_factory: Any = None,
) -> list[MainTickActionResult]:
    actions: list[MainTickActionResult] = []
    for status in ["succeeded", "blocked", "failed"]:
        for team in list_worker_teams(conn, project_id=project_id, status=status):
            try:
                if _parent_team_review_acceptance_already_applied(team):
                    ensure_parent_task_needs_review_after_team_acceptance(
                        conn,
                        config,
                        task_id=str(team["task_id"]),
                        actor=actor,
                    )
                    actions.append(
                        MainTickActionResult(
                            action_type="worker_team_review.skip",
                            target_type="worker_team",
                            target_id=team["id"],
                            status="done",
                            summary="skipped already-applied parent-task acceptance review",
                            metadata={"decision": "accept", "task_id": team["task_id"]},
                        )
                    )
                    continue
                existing_review = team["metadata"].get("parent_review", {})
                if existing_review.get("schema_version") == WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION:
                    review = existing_review
                    actions.append(
                        MainTickActionResult(
                            action_type="worker_team_review.resume",
                            target_type="worker_team",
                            target_id=team["id"],
                            status="done",
                            summary=f"resumed pending parent-task review recommending {review['recommended_action']}",
                            metadata=_worker_team_review_metadata(review),
                        )
                    )
                else:
                    review = create_worker_team_parent_review(
                        conn,
                        config,
                        worker_team_id=team["id"],
                        actor=actor,
                        failure_classifier_client=(team_lead_client_factory() if team_lead_client_factory else None),
                    )
                    actions.append(
                        MainTickActionResult(
                            action_type="worker_team_review.create",
                            target_type="worker_team",
                            target_id=team["id"],
                            status="done",
                            summary=f"created parent-task review recommending {review['recommended_action']}",
                            metadata=_worker_team_review_metadata(review),
                        )
                    )
                if review["recommended_action"] in {"retry_some", "retry_all"} and _review_waits_for_pm_clarification(
                    conn,
                    config,
                    review,
                ):
                    actions.append(
                        MainTickActionResult(
                            action_type="worker_team_review.apply",
                            target_type="worker_team",
                            target_id=team["id"],
                            status="blocked",
                            summary="parent-task retry is waiting for PM clarification before reopening work",
                            metadata=_worker_team_review_metadata(review, decision=review["recommended_action"]),
                        )
                    )
                    continue
                applied_review = apply_worker_team_parent_review(
                    conn,
                    config,
                    worker_team_id=team["id"],
                    decision=str(review["recommended_action"]),
                    actor=actor,
                )
                actions.append(
                    MainTickActionResult(
                        action_type="worker_team_review.apply",
                        target_type="worker_team",
                        target_id=team["id"],
                        status="done",
                        summary=f"applied parent-task review decision {review['recommended_action']}",
                        metadata=_worker_team_review_metadata(applied_review, decision=review["recommended_action"]),
                    )
                )
            except Exception as exc:
                actions.append(skipped_action("worker_team_review.create", "worker_team", team["id"], exc))
    return actions


def _parent_team_review_acceptance_already_applied(team: dict[str, Any]) -> bool:
    metadata = team.get("metadata", {})
    if metadata.get("parent_review"):
        return False
    last_decision = metadata.get("last_parent_review_decision")
    if not isinstance(last_decision, dict):
        return False
    if last_decision.get("decision") != "accept":
        return False
    review = last_decision.get("review")
    if not isinstance(review, dict):
        return False
    return review.get("final_result_ref") == metadata.get("final_result_ref")


def _triage_metadata(triage: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        **extra,
        "action_label": triage.get("action_label"),
        "policy_outcome": triage.get("policy_outcome"),
        "triage": triage,
    }


def _worker_review_action_metadata(triage: dict[str, Any], review: WorkerReviewCreate, **extra: Any) -> dict[str, Any]:
    return {
        **extra,
        "action_label": triage.get("action_label"),
        "policy_outcome": review.policy_outcome,
        "triage": triage,
    }


def _worker_team_review_metadata(review: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        **extra,
        "policy_outcome": review.get("policy_outcome"),
        "review": review,
    }


def _review_waits_for_pm_clarification(
    conn: DatabaseConnection,
    config: Config,
    review: dict[str, Any],
) -> bool:
    retry_ids = {str(task_id) for task_id in review.get("retry_internal_task_ids", [])}
    for task in review.get("internal_tasks", []):
        if retry_ids and str(task.get("id")) not in retry_ids:
            continue
        worker_subloop_id = task.get("worker_subloop_id")
        if not isinstance(worker_subloop_id, str) or not worker_subloop_id:
            continue
        attempts = list_worker_attempts(conn, worker_subloop_id)
        if not attempts:
            continue
        worker_run_id = attempts[-1]["worker_run_id"]
        triage = triage_worker_result(conn, config, worker_run_id=worker_run_id, sprint_plan_id=None)
        if _triage_action(triage) != "request_pm_clarification":
            continue
        source = f"engineering_lead:{worker_run_id}"
        for turn in list_interview_turns(conn, str(review["project_id"])):
            if turn["source"] == source and turn["answer"] is None:
                return True
    return False


def _triage_action(triage: dict[str, Any]) -> str:
    return str(triage["recommended_action"])


def _triage_policy_outcome(triage: dict[str, Any]) -> dict[str, Any]:
    outcome = triage.get("policy_outcome")
    return dict(outcome) if isinstance(outcome, dict) else {}


def _worker_review_policy_outcome(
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
        outcome = _triage_policy_outcome(triage)
    outcome["product_acceptance"] = product_acceptance.to_dict()
    return outcome


def _deterministic_worker_review(worker_run_id: str, triage: dict[str, Any]) -> WorkerReviewCreate:
    subject = triage["related_work_packet"]["subject"]
    result = subject["result"] or {}
    product_acceptance = evaluate_product_acceptance(
        task=subject,
        result=result,
        node_status="accepted" if _triage_action(triage) == "implementation_review" else None,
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
            policy_outcome=_worker_review_policy_outcome(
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
            "Worker changed files but review evidence is incomplete",
            f"Product acceptance: {product_acceptance.status} - {product_acceptance.reason}",
            triage["reason"],
        ],
        required_changes=required_changes,
        tests_reviewed=[],
        architecture_alignment="Requires repo benchmark evidence before acceptance",
        policy_outcome=_worker_review_policy_outcome(
            triage,
            verdict="request_changes",
            product_acceptance=product_acceptance,
        ),
    )


def _deterministic_triage_review(worker_run_id: str, triage: dict[str, Any]) -> WorkerReviewCreate:
    action = _triage_action(triage)
    policy_outcome = _triage_policy_outcome(triage)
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


def _ensure_relevancy_blocker_relations(
    conn: DatabaseConnection,
    config: Config,
    worker_run_id: str,
    triage: dict[str, Any],
    *,
    actor: str,
) -> None:
    for item in triage["related_work_packet"]["related_items"]:
        if item["kind"] == "sprint_task_candidate" and item["relationship"] == "superseding":
            ensure_worker_blocker_follow_up_relation(
                conn,
                config,
                worker_run_id=worker_run_id,
                sprint_task_candidate_id=item["id"],
                actor=actor,
            )
