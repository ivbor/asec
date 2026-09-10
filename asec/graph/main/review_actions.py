from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

import json
import shlex
import sqlite3
from pathlib import Path

from asec.control.tasks import get_task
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
from asec.review.post_review_recommendations import ensure_post_review_recommendations
from asec.runtime.config import Config
from asec.tools.models import ToolRequestCreate
from asec.tools.tool_requests import create_tool_request
from asec.tools.tool_runner import run_tool_request
from asec.worker.storage.repositories.workers import list_worker_runs_for_main_review
from asec.worker.models import WorkerReviewCreate
from asec.worker.team_results import WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION
from asec.worker.worker_subloops import list_worker_attempts
from asec.worker.worker_teams import (
    apply_worker_team_parent_review,
    complete_worker_team,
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
    actions.extend(_finalize_accepted_reopened_worker_teams(conn, config, project_id=project_id, actor=actor))
    actions.extend(_reconcile_pending_replan_worker_teams(conn, config, project_id=project_id, actor=actor))
    for status in ["succeeded", "blocked", "failed"]:
        for team in list_worker_teams(conn, project_id=project_id, status=status):
            try:
                if _parent_team_review_acceptance_already_applied(team):
                    if team["status"] == "succeeded":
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
                    review = team["metadata"]["last_parent_review_decision"]["review"]
                    actions.append(
                        _post_review_recommendations_action(
                            conn,
                            config,
                            worker_team_id=team["id"],
                            review=review,
                            validation=None,
                            actor=actor,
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
                if review["recommended_action"] in {"retry_some", "retry_all"}:
                    validation = _try_reconcile_parent_validation(
                        conn,
                        config,
                        review=review,
                        actor=actor,
                    )
                    if validation["attempted"]:
                        actions.append(
                            MainTickActionResult(
                                action_type="parent_validation.reconcile",
                                target_type="task",
                                target_id=str(review["task_id"]),
                                status="done" if validation["passed"] else "blocked",
                                summary=validation["summary"],
                                metadata=validation,
                            )
                        )
                    if validation["passed"]:
                        applied_review = apply_worker_team_parent_review(
                            conn,
                            config,
                            worker_team_id=team["id"],
                            decision="accept",
                            actor=actor,
                        )
                        actions.append(
                            MainTickActionResult(
                                action_type="worker_team_review.apply",
                                target_type="worker_team",
                                target_id=team["id"],
                                status="done",
                                summary="accepted parent task after declared validation passed",
                                metadata=_worker_team_review_metadata(
                                    applied_review,
                                    decision="accept",
                                    validation=validation,
                                ),
                            )
                        )
                        actions.append(
                            _post_review_recommendations_action(
                                conn,
                                config,
                                worker_team_id=team["id"],
                                review=applied_review,
                                validation=validation,
                                actor=actor,
                            )
                        )
                        continue
                    if _validation_blocked_by_policy(validation):
                        actions.append(
                            MainTickActionResult(
                                action_type="worker_team_review.apply",
                                target_type="worker_team",
                                target_id=team["id"],
                                status="blocked",
                                summary="blocked parent-task retry because validation needs tool-policy approval",
                                metadata=_worker_team_review_metadata(
                                    review,
                                    decision="blocked_validation_policy",
                                    validation=validation,
                                ),
                            )
                        )
                        continue
                    if _retry_loop_limit_reached(team, review):
                        actions.append(
                            MainTickActionResult(
                                action_type="worker_team_review.apply",
                                target_type="worker_team",
                                target_id=team["id"],
                                status="blocked",
                                summary="blocked repeated parent-task retry with the same stale blocker signature",
                                metadata=_worker_team_review_metadata(
                                    review,
                                    decision="blocked_stale_retry_loop",
                                    validation=validation,
                                    retry_signature=_retry_signature(review),
                                ),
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
                if str(review["recommended_action"]) == "accept":
                    actions.append(
                        _post_review_recommendations_action(
                            conn,
                            config,
                            worker_team_id=team["id"],
                            review=applied_review,
                            validation=None,
                            actor=actor,
                        )
                    )
            except Exception as exc:
                actions.append(skipped_action("worker_team_review.create", "worker_team", team["id"], exc))
    return actions


def _finalize_accepted_reopened_worker_teams(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
) -> list[MainTickActionResult]:
    actions: list[MainTickActionResult] = []
    for team in list_worker_teams(conn, project_id=project_id, status="planning"):
        metadata = team.get("metadata") if isinstance(team.get("metadata"), dict) else {}
        if isinstance(metadata.get("pending_replan"), dict):
            continue
        last_decision = metadata.get("last_parent_review_decision")
        if not isinstance(last_decision, dict) or last_decision.get("decision") != "accept":
            continue
        complete_worker_team(conn, config, worker_team_id=team["id"], status="succeeded", actor=actor)
        actions.append(
            MainTickActionResult(
                action_type="worker_team.finalize",
                target_type="worker_team",
                target_id=team["id"],
                status="done",
                summary="finalized reopened worker team after accepted parent review",
                metadata={"decision": "accept", "task_id": team["task_id"]},
            )
        )
    return actions


def _reconcile_pending_replan_worker_teams(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
) -> list[MainTickActionResult]:
    actions: list[MainTickActionResult] = []
    for team in list_worker_teams(conn, project_id=project_id, status="planning"):
        pending_replan = team["metadata"].get("pending_replan")
        if not isinstance(pending_replan, dict):
            continue
        review = pending_replan.get("review")
        if not isinstance(review, dict):
            continue
        if review.get("recommended_action") not in {"retry_some", "retry_all"}:
            continue
        validation = _try_reconcile_parent_validation(conn, config, review=review, actor=actor)
        if validation["attempted"]:
            actions.append(
                MainTickActionResult(
                    action_type="parent_validation.reconcile",
                    target_type="task",
                    target_id=str(review["task_id"]),
                    status="done" if validation["passed"] else "blocked",
                    summary=validation["summary"],
                    metadata={**validation, "source": "pending_replan"},
                )
            )
        if validation["passed"]:
            applied_review = apply_worker_team_parent_review(
                conn,
                config,
                worker_team_id=team["id"],
                decision="accept",
                actor=actor,
            )
            actions.append(
                MainTickActionResult(
                    action_type="worker_team_review.apply",
                    target_type="worker_team",
                    target_id=team["id"],
                    status="done",
                    summary="accepted reopened parent task after declared validation passed",
                    metadata=_worker_team_review_metadata(
                        applied_review,
                        decision="accept",
                        validation=validation,
                        source="pending_replan",
                    ),
                )
            )
            actions.append(
                _post_review_recommendations_action(
                    conn,
                    config,
                    worker_team_id=team["id"],
                    review=applied_review,
                    validation=validation,
                    actor=actor,
                )
            )
            continue
        if _validation_blocked_by_policy(validation):
            actions.append(
                MainTickActionResult(
                    action_type="worker_team_review.apply",
                    target_type="worker_team",
                    target_id=team["id"],
                    status="blocked",
                    summary="blocked reopened parent-task retry because validation needs tool-policy approval",
                    metadata=_worker_team_review_metadata(
                        review,
                        decision="blocked_validation_policy",
                        validation=validation,
                        source="pending_replan",
                    ),
                )
            )
            continue
        if _retry_loop_limit_reached(team, review):
            actions.append(
                MainTickActionResult(
                    action_type="worker_team_review.apply",
                    target_type="worker_team",
                    target_id=team["id"],
                    status="blocked",
                    summary="blocked reopened parent-task retry with the same stale blocker signature",
                    metadata=_worker_team_review_metadata(
                        review,
                        decision="blocked_stale_retry_loop",
                        validation=validation,
                        retry_signature=_retry_signature(review),
                        source="pending_replan",
                    ),
                )
            )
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


def _post_review_recommendations_action(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    review: dict[str, Any],
    validation: dict[str, Any] | None,
    actor: str,
) -> MainTickActionResult:
    result = ensure_post_review_recommendations(
        conn,
        config,
        worker_team_id=worker_team_id,
        review=review,
        validation=validation,
        actor=actor,
    )
    return MainTickActionResult(
        action_type="task.post_review_recommendations.create",
        target_type="task",
        target_id=str(result["task_id"]),
        status="done",
        summary="created post-review recommendations"
        if result["created"]
        else "reused existing post-review recommendations",
        metadata=result,
    )


def _try_reconcile_parent_validation(
    conn: DatabaseConnection,
    config: Config,
    *,
    review: dict[str, Any],
    actor: str,
) -> dict[str, Any]:
    task_id = str(review["task_id"])
    task = get_task(conn, task_id)
    if task is None:
        return {
            "attempted": False,
            "passed": False,
            "summary": f"parent task not found: {task_id}",
            "commands": [],
            "tool_request_ids": [],
            "failures": [f"parent task not found: {task_id}"],
            "failure_records": [],
        }
    if str(task["status"]) not in {"ready", "running", "needs_review"}:
        return {
            "attempted": False,
            "passed": False,
            "summary": f"parent task status {task['status']} is not active for validation reconciliation",
            "commands": [],
            "tool_request_ids": [],
            "failures": [],
            "failure_records": [],
        }
    commands = _task_test_commands(task)
    if not commands:
        return {
            "attempted": False,
            "passed": False,
            "summary": "parent task has no declared test expectations to reconcile",
            "commands": [],
            "tool_request_ids": [],
            "failures": [],
            "failure_records": [],
        }
    working_directory = _task_repo_path(conn, task_id=task_id) or str(config.root)
    workspace_config = _workspace_config_for_validation(config, working_directory)
    request_ids: list[str] = []
    failures: list[str] = []
    failure_records: list[dict[str, Any]] = []
    for command in commands:
        request_id = create_tool_request(
            conn,
            config,
            ToolRequestCreate(
                requesting_agent=f"parent_validation:{task_id}",
                tool_name="test_command",
                arguments={"command": command},
                working_directory=working_directory,
                task_id=task_id,
            ),
            workspace_config=workspace_config,
            actor=actor,
        )
        request_ids.append(request_id)
        result = run_tool_request(conn, config, request_id, timeout=120, workspace_config=workspace_config)
        if result.exit_code != 0:
            failures.append(f"{_command_text(command)} failed: {result.summary}")
            failure_records.append(
                {
                    "command": _command_text(command),
                    "tool_request_id": request_id,
                    "exit_code": result.exit_code,
                    "error_class": result.error_class,
                    "summary": result.summary,
                }
            )
            break
    passed = not failures
    if passed and not _retry_review_can_be_superseded_by_parent_validation(review):
        failures.append("parent validation passed, but retry blockers are not stale validation-only blockers")
        failure_records.append(
            {
                "command": None,
                "tool_request_id": None,
                "exit_code": None,
                "error_class": "non_validation_retry_blocker",
                "summary": "parent validation cannot supersede worker result-contract or implementation blockers",
            }
        )
        passed = False
    return {
        "attempted": True,
        "passed": passed,
        "summary": (
            "parent task declared validation passed; retry recommendation is stale"
            if passed
            else "parent task declared validation still fails; retry recommendation remains active"
        ),
        "commands": [_command_text(command) for command in commands],
        "tool_request_ids": request_ids,
        "failures": failures,
        "failure_records": failure_records,
    }


def _retry_review_can_be_superseded_by_parent_validation(review: dict[str, Any]) -> bool:
    retry_ids = {str(task_id) for task_id in review.get("retry_internal_task_ids", [])}
    if not retry_ids:
        return False
    retry_tasks = [
        task
        for task in review.get("internal_tasks", [])
        if isinstance(task, dict) and str(task.get("id")) in retry_ids
    ]
    if not retry_tasks:
        return False
    return all(_retry_task_blocker_is_validation_only(task) for task in retry_tasks)


def _retry_task_blocker_is_validation_only(task: dict[str, Any]) -> bool:
    blocker = " ".join(str(task.get("blocker") or "").lower().split())
    if not blocker:
        return False
    hard_blocker_markers = [
        "result_contract_error",
        "missing_tool",
        "implementation",
        "deliverable",
        "tool execution is unavailable",
        "could not start",
        "contract",
    ]
    if any(marker in blocker for marker in hard_blocker_markers):
        return False
    validation_markers = ["validation", "test", "gate", "check"]
    return any(marker in blocker for marker in validation_markers)


def _task_test_commands(task: Any) -> list[list[str]]:
    try:
        expectations = json.loads(task["test_expectations"] or "[]")
    except (KeyError, TypeError, json.JSONDecodeError):
        return []
    if not isinstance(expectations, list):
        return []
    commands: list[list[str]] = []
    for expectation in expectations:
        if not isinstance(expectation, str) or not expectation.strip():
            continue
        try:
            command = shlex.split(expectation)
        except ValueError:
            continue
        if command:
            commands.append(command)
    return commands


def _command_text(command: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)


def _task_repo_path(conn: DatabaseConnection, *, task_id: str) -> str | None:
    row = conn.execute(
        """
        SELECT p.repo_path
        FROM tasks t
        JOIN projects p ON p.id = t.project_id
        WHERE t.id = ?
        """,
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    value = row["repo_path"] if isinstance(row, sqlite3.Row) else row[0]
    if not isinstance(value, str) or not value.strip():
        return None
    return str(Path(value))


def _workspace_config_for_validation(config: Config, working_directory: str) -> Config | None:
    path = Path(working_directory)
    root = path if path.is_absolute() else config.root / path
    try:
        if root.resolve() == config.root.resolve():
            return None
    except OSError:
        return None
    return Config.from_root(root)


def _retry_loop_limit_reached(team: dict[str, Any], review: dict[str, Any], *, limit: int = 2) -> bool:
    signature = _retry_signature(review)
    if not signature:
        return False
    metadata = team.get("metadata") if isinstance(team.get("metadata"), dict) else {}
    history = metadata.get("parent_review_history")
    if not isinstance(history, list):
        return False
    seen = 0
    for item in history:
        if not isinstance(item, dict):
            continue
        if item.get("decision") not in {"retry_some", "retry_all", "continue_some"}:
            continue
        prior_review = item.get("review")
        if isinstance(prior_review, dict) and _retry_signature(prior_review) == signature:
            seen += 1
    return seen >= limit


def _validation_blocked_by_policy(validation: dict[str, Any]) -> bool:
    records = validation.get("failure_records")
    return isinstance(records, list) and any(
        isinstance(record, dict) and record.get("error_class") == "permission_denied" for record in records
    )


def _retry_signature(review: dict[str, Any]) -> str:
    retry_ids = sorted(str(item) for item in review.get("retry_internal_task_ids", []) if str(item).strip())
    blockers: list[str] = []
    retry_id_set = set(retry_ids)
    for task in review.get("internal_tasks", []):
        if not isinstance(task, dict):
            continue
        if retry_id_set and str(task.get("id")) not in retry_id_set:
            continue
        blocker = " ".join(str(task.get("blocker") or "").split())
        if blocker:
            blockers.append(blocker[:500])
    return json.dumps(
        {
            "action": review.get("recommended_action"),
            "retry_ids": retry_ids,
            "blockers": sorted(blockers),
        },
        sort_keys=True,
    )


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
