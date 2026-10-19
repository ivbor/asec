from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

import json

from asec.control.tasks import get_task
from asec.control.storage.repositories.tasks import get_task_sprint_id
from asec.graph.main.action_helpers import blocked_action, skipped_action
from asec.graph.main.operator_escalations import escalate_terminal_team
from asec.graph.main.results import MainTickActionResult
from asec.planning.pm import list_interview_turns
from asec.review.engineering_lead import (
    create_pm_clarification_from_worker_blocker,
    ensure_worker_blocker_follow_up_relation,
    triage_worker_result,
)
from asec.review.post_review_recommendations import ensure_post_review_recommendations
from asec.runtime.config import Config
from asec.worker.storage.repositories.workers import list_worker_runs_for_main_review
from asec.worker.models import WorkerReviewCreate
from asec.worker.team_results import WORKER_TEAM_PARENT_REVIEW_SCHEMA_VERSION
from asec.worker.team_parent_review_metadata import (
    TERMINAL_PARENT_REVIEW_BLOCK_DECISIONS,
    ensure_parent_task_blocked_after_terminal_team_block,
    record_parent_review_decision,
)
from asec.worker.worker_subloops import list_worker_attempts
from asec.graph.main.parent_validation import (
    retry_review_can_be_superseded_by_parent_validation as _retry_review_can_be_superseded_by_parent_validation,
    try_reconcile_parent_validation as _try_reconcile_parent_validation,
)
from asec.graph.main.review_builders import (
    deterministic_triage_review as _deterministic_triage_review,
    deterministic_worker_review as _deterministic_worker_review,
    triage_action as _triage_action,
    triage_policy_outcome as _triage_policy_outcome,
    worker_review_policy_outcome as _worker_review_policy_outcome,
)
from asec.worker.worker_teams import (
    apply_worker_team_parent_review,
    complete_worker_team_task,
    complete_worker_team,
    create_worker_team_parent_review,
    ensure_parent_task_needs_review_after_team_acceptance,
    list_worker_team_tasks,
    list_worker_teams,
)
from asec.worker.workers import create_follow_up_task_candidate_from_worker_blocker, create_worker_review


async def review_submitted_worker_results(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
    team_lead_client_factory: Any = None,
    automatic_team_recovery: bool = True,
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
        await review_completed_worker_teams(
            conn,
            config,
            project_id=project_id,
            actor=actor,
            team_lead_client_factory=team_lead_client_factory,
            automatic_team_recovery=automatic_team_recovery,
        )
    )
    return actions


async def review_completed_worker_teams(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
    team_lead_client_factory: Any = None,
    automatic_team_recovery: bool = True,
) -> list[MainTickActionResult]:
    actions: list[MainTickActionResult] = []
    actions.extend(_finalize_accepted_reopened_worker_teams(conn, config, project_id=project_id, actor=actor))
    actions.extend(await _reconcile_pending_replan_worker_teams(conn, config, project_id=project_id, actor=actor))
    for status in ["succeeded", "blocked", "failed"]:
        for team in list_worker_teams(conn, project_id=project_id, status=status):
            try:
                if not automatic_team_recovery and team["status"] in {"blocked", "failed"}:
                    escalation, created = escalate_terminal_team(conn, config, team=team, actor=actor)
                    actions.append(
                        blocked_action(
                            "operator_escalation.create" if created else "operator_escalation.skip",
                            "worker_team", team["id"],
                            "terminal worker team awaits operator action",
                            metadata={"task_id": team["task_id"], "operator_escalation": escalation},
                        )
                    )
                    continue
                if _parent_team_review_acceptance_already_applied(team):
                    transitioned = False
                    if team["status"] == "succeeded":
                        transitioned = ensure_parent_task_needs_review_after_team_acceptance(
                            conn,
                            config,
                            task_id=str(team["task_id"]),
                            worker_team_id=str(team["id"]),
                            actor=actor,
                        )
                    actions.append(
                        MainTickActionResult(
                            action_type="worker_team_review.skip",
                            target_type="worker_team",
                            target_id=team["id"],
                            status="done",
                            summary="skipped already-applied parent-task acceptance review",
                            metadata={
                                "decision": "accept",
                                "task_id": team["task_id"],
                                "parent_task_transitioned": transitioned,
                            },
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
                if _parent_team_review_terminal_block_already_applied(team):
                    last_decision = team["metadata"]["last_parent_review_decision"]
                    decision = str(last_decision["decision"])
                    transitioned = ensure_parent_task_blocked_after_terminal_team_block(
                        conn,
                        config,
                        task_id=str(team["task_id"]),
                        actor=actor,
                        reason=decision,
                    )
                    actions.append(
                        blocked_action(
                            action_type="worker_team_review.skip",
                            target_type="worker_team",
                            target_id=team["id"],
                            summary=f"skipped already-applied terminal parent-review block {decision}",
                            metadata={
                                "decision": decision,
                                "task_id": team["task_id"],
                                "parent_task_transitioned": transitioned,
                            },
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
                    review = await create_worker_team_parent_review(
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
                        blocked_action(
                            action_type="worker_team_review.apply",
                            target_type="worker_team",
                            target_id=team["id"],
                            summary="parent-task retry is waiting for PM clarification before reopening work",
                            metadata=_worker_team_review_metadata(review, decision=review["recommended_action"]),
                        )
                    )
                    continue
                if review["recommended_action"] in {"retry_some", "retry_all"}:
                    validation = await _try_reconcile_parent_validation(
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
                                status="done",
                                summary=validation["summary"],
                                metadata=validation,
                            )
                            if validation["passed"]
                            else blocked_action(
                                action_type="parent_validation.reconcile",
                                target_type="task",
                                target_id=str(review["task_id"]),
                                summary=validation["summary"],
                                metadata=validation,
                            )
                        )
                    if validation["passed"]:
                        _supersede_pending_tasks_after_parent_validation(
                            conn,
                            config,
                            worker_team_id=str(team["id"]),
                            actor=actor,
                        )
                        applied_review = await apply_worker_team_parent_review(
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
                            blocked_action(
                                action_type="worker_team_review.apply",
                                target_type="worker_team",
                                target_id=team["id"],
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
                        record_parent_review_decision(
                            conn,
                            config,
                            worker_team_id=team["id"],
                            decision="blocked_stale_retry_loop",
                            review=review,
                            actor=actor,
                            retry_internal_task_ids=[
                                str(task_id)
                                for task_id in review.get("retry_internal_task_ids", [])
                                if str(task_id).strip()
                            ],
                        )
                        actions.append(
                            blocked_action(
                                action_type="worker_team_review.apply",
                                target_type="worker_team",
                                target_id=team["id"],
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
                applied_review = await apply_worker_team_parent_review(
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


async def _reconcile_pending_replan_worker_teams(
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
        if not _retry_review_can_be_superseded_by_parent_validation(review):
            continue
        validation = await _try_reconcile_parent_validation(conn, config, review=review, actor=actor)
        if validation["attempted"]:
            actions.append(
                MainTickActionResult(
                    action_type="parent_validation.reconcile",
                    target_type="task",
                    target_id=str(review["task_id"]),
                    status="done",
                    summary=validation["summary"],
                    metadata={**validation, "source": "pending_replan"},
                )
                if validation["passed"]
                else blocked_action(
                    action_type="parent_validation.reconcile",
                    target_type="task",
                    target_id=str(review["task_id"]),
                    summary=validation["summary"],
                    metadata={**validation, "source": "pending_replan"},
                )
            )
        if validation["passed"]:
            _supersede_pending_tasks_after_parent_validation(
                conn,
                config,
                worker_team_id=str(team["id"]),
                actor=actor,
            )
            applied_review = await apply_worker_team_parent_review(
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
                blocked_action(
                    action_type="worker_team_review.apply",
                    target_type="worker_team",
                    target_id=team["id"],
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
            if _pending_replan_can_continue_in_dispatch(conn, worker_team_id=str(team["id"]), review=review):
                actions.append(
                    MainTickActionResult(
                        action_type="worker_team_review.apply",
                        target_type="worker_team",
                        target_id=team["id"],
                        status="done",
                        summary="left retryable pending replan for worker dispatch",
                        metadata=_worker_team_review_metadata(
                            review,
                            decision="dispatch_pending_replan",
                            validation=validation,
                            retry_signature=_retry_signature(review),
                            source="pending_replan",
                        ),
                    )
                )
                continue
            record_parent_review_decision(
                conn,
                config,
                worker_team_id=team["id"],
                decision="blocked_stale_retry_loop",
                review=review,
                actor=actor,
                retry_internal_task_ids=[
                    str(task_id)
                    for task_id in review.get("retry_internal_task_ids", [])
                    if str(task_id).strip()
                ],
            )
            actions.append(
                blocked_action(
                    action_type="worker_team_review.apply",
                    target_type="worker_team",
                    target_id=team["id"],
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


def _parent_team_review_terminal_block_already_applied(team: dict[str, Any]) -> bool:
    metadata = team.get("metadata", {})
    if metadata.get("parent_review"):
        return False
    last_decision = metadata.get("last_parent_review_decision")
    return isinstance(last_decision, dict) and last_decision.get("decision") in TERMINAL_PARENT_REVIEW_BLOCK_DECISIONS


def _supersede_pending_tasks_after_parent_validation(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    actor: str,
) -> None:
    for team_task in list_worker_team_tasks(conn, worker_team_id, status="pending"):
        complete_worker_team_task(
            conn,
            config,
            worker_team_task_id=str(team_task["id"]),
            status="skipped",
            blocker="superseded by passing parent validation",
            actor=actor,
        )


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


def _pending_replan_can_continue_in_dispatch(
    conn: DatabaseConnection,
    *,
    worker_team_id: str,
    review: dict[str, Any],
) -> bool:
    retry_ids = [str(item) for item in review.get("retry_internal_task_ids", []) if str(item).strip()]
    if not retry_ids:
        return False
    tasks_by_id = {str(task["id"]): task for task in list_worker_team_tasks(conn, worker_team_id)}
    policies = review.get("retry_policies")
    if not isinstance(policies, dict):
        return False
    allowed_modes = {"implementation_repair", "validation_only", "same_slice"}
    for retry_id in retry_ids:
        task = tasks_by_id.get(retry_id)
        metadata = task.get("metadata") if isinstance(task, dict) and isinstance(task.get("metadata"), dict) else {}
        if metadata.get("continued_from_worker_team_task_id"):
            return False
        policy = policies.get(retry_id)
        if not isinstance(policy, dict):
            return False
        if policy.get("mode") not in allowed_modes:
            return False
        if policy.get("retryable") is False:
            return False
    return True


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
