from __future__ import annotations

from typing import Any

import sqlite3

from asec.control.storage.repositories.tasks import get_task_sprint_id
from asec.graph.main.action_helpers import skipped_action
from asec.graph.main.results import MainTickActionResult
from asec.review.engineering_lead import ensure_worker_blocker_follow_up_relation, triage_worker_result
from asec.review.quality_benchmarks import (
    has_regression_coverage_evidence,
    is_code_path,
    regression_coverage_command_text,
)
from asec.runtime.config import Config
from asec.worker.storage.repositories.workers import list_worker_runs_for_main_review
from asec.worker.models import WorkerReviewCreate
from asec.worker.workers import create_follow_up_task_candidate_from_worker_blocker, create_worker_review


def review_submitted_worker_results(
    conn: sqlite3.Connection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
) -> list[MainTickActionResult]:
    rows = list_worker_runs_for_main_review(conn, project_id=project_id, status="submitted_for_review")
    actions: list[MainTickActionResult] = []
    for row in rows:
        try:
            sprint_plan_id = get_task_sprint_id(conn, row["task_id"])
            triage = triage_worker_result(conn, config, worker_run_id=row["id"], sprint_plan_id=sprint_plan_id)
            if triage["recommended_action"] == "create_follow_up_candidate":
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
                        metadata={"candidate_id": candidate_id, "sprint_plan_id": sprint_plan_id, "triage": triage},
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
                        metadata={
                            "candidate_id": candidate_id,
                            "review_id": review_id,
                            "sprint_plan_id": sprint_plan_id,
                            "triage": triage,
                        },
                    )
                )
                continue
            if triage["recommended_action"] == "blocked_by_existing_follow_up":
                _ensure_relevancy_blocker_relations(conn, config, row["id"], triage, actor=actor)
            if triage["recommended_action"] in {
                "reject_attempt",
                "request_structured_blocker_or_follow_up",
                "request_tool_contract_correction",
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
                        metadata={"review_id": review_id, "triage": triage},
                    )
                )
                continue
            if triage["recommended_action"] != "implementation_review":
                actions.append(
                    MainTickActionResult(
                        action_type="worker_review.triage",
                        target_type="worker_run",
                        target_id=row["id"],
                        status="skipped",
                        summary=triage["reason"],
                        metadata={"triage": triage},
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
                    metadata={"review_id": review_id, "triage": triage},
                )
            )
        except Exception as exc:
            actions.append(skipped_action("worker_review.create", "worker_run", row["id"], exc))
    return actions

def _deterministic_worker_review(worker_run_id: str, triage: dict[str, Any]) -> WorkerReviewCreate:
    result = triage["related_work_packet"]["subject"]["result"] or {}
    changed_files = result.get("changed_files", [])
    failures = result.get("failures", [])
    test_status = result.get("test_status")
    acceptance_coverage = result.get("acceptance_criteria_coverage", [])
    tests_run = result.get("tests_run", [])
    changed_code_files = [path for path in changed_files if is_code_path(path)]
    missing_regression_coverage = bool(changed_code_files) and not has_regression_coverage_evidence(tests_run)
    if test_status == "passed" and not failures and (changed_files or acceptance_coverage) and not missing_regression_coverage:
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="approve",
            findings=[
                "Worker provided passing test evidence for the submitted result",
                triage["reason"],
            ],
            tests_reviewed=tests_run or ["worker result reported passing tests"],
            architecture_alignment="Within submitted worker-result scope",
        )
    required_changes = []
    if test_status != "passed":
        required_changes.append(f"Provide passing test evidence before operator acceptance; current status is {test_status}")
    if failures:
        required_changes.append("Resolve worker-reported failures before operator acceptance")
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
            "Worker changed files but review evidence is incomplete",
            triage["reason"],
        ],
        required_changes=required_changes,
        tests_reviewed=[],
        architecture_alignment="Requires repo benchmark evidence before acceptance",
    )


def _deterministic_triage_review(worker_run_id: str, triage: dict[str, Any]) -> WorkerReviewCreate:
    if triage["recommended_action"] == "reject_attempt":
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
        )
    if triage["recommended_action"] == "request_structured_blocker_or_follow_up":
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
        )
    if triage["recommended_action"] == "create_follow_up_candidate":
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
        )
    if triage["recommended_action"] == "request_tool_contract_correction":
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
        )
    if triage["recommended_action"] == "blocked_by_existing_follow_up":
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
        )
    if triage["recommended_action"] == "recheck_blocker_after_follow_up_completion":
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
        )
    raise ValueError(f"unsupported triage review action: {triage['recommended_action']}")


def _ensure_relevancy_blocker_relations(
    conn: sqlite3.Connection,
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
