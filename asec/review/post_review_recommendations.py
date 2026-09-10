from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
from typing import Any

from asec.monitoring.artifacts import now, write_artifact
from asec.monitoring.audit import record_event
from asec.monitoring.storage.repositories.artifacts import get_artifact
from asec.runtime.config import Config
from asec.worker.storage.repositories import worker_teams as team_repo
from asec.worker.team_views import team_dict, team_task_dict


POST_REVIEW_RECOMMENDATIONS_SCHEMA_VERSION = 1


def ensure_post_review_recommendations(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    review: dict[str, Any],
    validation: dict[str, Any] | None = None,
    actor: str,
) -> dict[str, Any]:
    row = team_repo.get_worker_team(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    team = team_dict(row)
    metadata = dict(team["metadata"])
    existing = metadata.get("post_review_recommendations")
    if _existing_recommendations_available(conn, existing):
        return {
            "created": False,
            "artifact_id": existing["artifact_id"],
            "schema_version": existing["schema_version"],
            "task_id": team["task_id"],
            "worker_team_id": worker_team_id,
        }

    task = team_repo.get_task(conn, str(team["task_id"]))
    if task is None:
        raise ValueError(f"task not found: {team['task_id']}")
    team_tasks = [team_task_dict(task_row) for task_row in team_repo.list_all_worker_team_tasks(conn, worker_team_id)]
    payload = build_post_review_recommendations(
        team=team,
        task=task,
        team_tasks=team_tasks,
        review=review,
        validation=validation,
    )
    artifact_id = write_artifact(
        conn,
        config,
        "review_report",
        payload,
        created_by=actor,
        project_id=str(team["project_id"]),
        task_id=str(team["task_id"]),
    )
    inactive_slices = payload["inactive_internal_slices"]
    metadata["post_review_recommendations"] = {
        "schema_version": POST_REVIEW_RECOMMENDATIONS_SCHEMA_VERSION,
        "artifact_id": artifact_id,
        "created_at": payload["created_at"],
        "completion_classification": payload["completion"]["classification"],
        "inactive_internal_slice_ids": [item["worker_team_task_id"] for item in inactive_slices],
        "next_suggested_task_count": len(payload["next_suggested_tasks"]),
    }
    if inactive_slices:
        metadata["inactive_internal_slices"] = inactive_slices
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="task.post_review_recommendations.created",
        target_type="task",
        target_id=str(team["task_id"]),
        metadata={
            "artifact_id": artifact_id,
            "worker_team_id": worker_team_id,
            "completion_classification": payload["completion"]["classification"],
            "inactive_internal_slice_ids": [item["worker_team_task_id"] for item in inactive_slices],
            "next_suggested_task_count": len(payload["next_suggested_tasks"]),
        },
    )
    return {
        "created": True,
        "artifact_id": artifact_id,
        "schema_version": POST_REVIEW_RECOMMENDATIONS_SCHEMA_VERSION,
        "task_id": team["task_id"],
        "worker_team_id": worker_team_id,
        "completion_classification": payload["completion"]["classification"],
        "inactive_internal_slice_count": len(inactive_slices),
        "next_suggested_task_count": len(payload["next_suggested_tasks"]),
    }


def build_post_review_recommendations(
    *,
    team: dict[str, Any],
    task: Any,
    team_tasks: list[dict[str, Any]],
    review: dict[str, Any],
    validation: dict[str, Any] | None,
) -> dict[str, Any]:
    owned_paths = _json_list(task["owned_paths"])
    task_tests = _json_list(task["test_expectations"])
    validation_commands = _validation_commands(validation) or task_tests
    inactive_slices = _inactive_internal_slices(team_tasks, review)
    return {
        "schema_version": POST_REVIEW_RECOMMENDATIONS_SCHEMA_VERSION,
        "created_at": now(),
        "project_id": str(team["project_id"]),
        "task_id": str(team["task_id"]),
        "worker_team_id": str(team["id"]),
        "task": {
            "title": str(task["title"]),
            "goal": str(task["goal"]),
            "owned_paths": owned_paths,
            "acceptance_criteria": _json_list(task["acceptance_criteria"]),
            "test_expectations": task_tests,
        },
        "completion": {
            "classification": "iteration",
            "is_full_product_completion": False,
            "reason": (
                "needs_review means the accepted worker team satisfied the current task evidence. "
                "It is not full-product completion unless a separate full-product acceptance gate says so."
            ),
            "completed_summary": _completed_summary(task, team_tasks, validation_commands, review),
        },
        "validation_evidence": {
            "parent_validation_attempted": bool(validation and validation.get("attempted")),
            "parent_validation_passed": bool(validation and validation.get("passed")),
            "commands": validation_commands,
            "tool_request_ids": list(validation.get("tool_request_ids", [])) if validation else [],
            "failure_records": list(validation.get("failure_records", [])) if validation else [],
        },
        "remaining_readme_mvp_gaps": _remaining_gaps(task, inactive_slices),
        "inactive_internal_slices": inactive_slices,
        "next_suggested_tasks": _next_suggested_tasks(task, owned_paths, validation_commands, inactive_slices),
    }


def _existing_recommendations_available(conn: DatabaseConnection, existing: object) -> bool:
    if not isinstance(existing, dict):
        return False
    if existing.get("schema_version") != POST_REVIEW_RECOMMENDATIONS_SCHEMA_VERSION:
        return False
    artifact_id = existing.get("artifact_id")
    return isinstance(artifact_id, str) and get_artifact(conn, artifact_id) is not None


def _completed_summary(
    task: Any,
    team_tasks: list[dict[str, Any]],
    validation_commands: list[str],
    review: dict[str, Any],
) -> list[str]:
    summary = [
        f"Accepted parent task: {task['title']}.",
        f"Worker-team parent review decision: {review.get('recommended_action', 'accept')}.",
    ]
    succeeded = [team_task["title"] for team_task in team_tasks if team_task["status"] == "succeeded"]
    if succeeded:
        summary.append("Succeeded internal slices: " + "; ".join(str(title) for title in succeeded[:5]) + ".")
    if validation_commands:
        summary.append("Validation commands recorded: " + "; ".join(validation_commands[:5]) + ".")
    return summary


def _remaining_gaps(task: Any, inactive_slices: list[dict[str, Any]]) -> list[str]:
    gaps = [
        "Full README/MVP completion has not been certified by this task-level needs_review transition.",
        "A separate product acceptance pass should compare the final repo state against every client requirement.",
    ]
    if inactive_slices:
        gaps.append("Stale retry slices were left inactive after parent validation accepted the task.")
    acceptance = _json_list(task["acceptance_criteria"])
    if acceptance:
        gaps.append("Acceptance criteria should be rechecked in final product review: " + "; ".join(acceptance[:3]) + ".")
    return gaps


def _inactive_internal_slices(team_tasks: list[dict[str, Any]], review: dict[str, Any]) -> list[dict[str, Any]]:
    retry_ids = {str(task_id) for task_id in review.get("retry_internal_task_ids", [])}
    accepted_ids = {str(task_id) for task_id in review.get("accepted_internal_task_ids", [])}
    inactive: list[dict[str, Any]] = []
    for team_task in team_tasks:
        task_id = str(team_task["id"])
        stale_retry = task_id in retry_ids and task_id not in accepted_ids
        incomplete = team_task["status"] in {"pending", "running", "failed", "blocked"}
        if not stale_retry and not incomplete:
            continue
        inactive.append(
            {
                "worker_team_task_id": task_id,
                "title": str(team_task["title"]),
                "previous_status": str(team_task["status"]),
                "inactive_reason": "inactive_after_parent_validation_acceptance"
                if stale_retry
                else "inactive_after_parent_task_needs_review",
                "blocker": team_task.get("blocker"),
                "owned_paths": list(team_task.get("owned_paths") or []),
                "test_expectations": list(team_task.get("test_expectations") or []),
            }
        )
    return inactive


def _next_suggested_tasks(
    task: Any,
    owned_paths: list[str],
    validation_commands: list[str],
    inactive_slices: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    suggested: list[dict[str, Any]] = []
    for inactive in inactive_slices[:2]:
        test_expectations = inactive["test_expectations"] or validation_commands or [
            "Run the focused validation for the changed paths."
        ]
        suggested.append(
            {
                "title": f"Replace inactive slice: {inactive['title']}",
                "goal": (
                    "Decide whether the inactive internal slice still represents real product work and implement it "
                    "as a fresh bounded task if needed."
                ),
                "owned_paths": inactive["owned_paths"] or owned_paths or ["."],
                "acceptance_criteria": [
                    "Confirm whether the inactive slice is still required by the README/MVP.",
                    "Implement only the remaining product behavior, not the stale retry loop.",
                    "Submit validation evidence for the fresh task.",
                ],
                "test_expectations": test_expectations,
            }
        )
    generic = [
        (
            "Run README/MVP Gap Audit",
            "Compare the delivered repo against the client README and produce a concrete missing-requirements checklist.",
        ),
        (
            "Complete Remaining Product Gaps",
            "Implement the highest-priority missing README/MVP requirements found by the gap audit.",
        ),
        (
            "Harden Product Acceptance Gates",
            "Add or repair tests that prove the completed program works beyond the current task-level validation.",
        ),
        (
            "Prepare Final Delivery Review",
            "Create final operator-facing evidence that links requirements, changed files, and passing commands.",
        ),
    ]
    for title, goal in generic:
        if len(suggested) >= 5:
            break
        suggested.append(
            {
                "title": title,
                "goal": goal,
                "owned_paths": owned_paths or ["."],
                "acceptance_criteria": [
                    "The task has concrete evidence tied to client-visible behavior.",
                    "Known gaps are either closed or explicitly deferred with rationale.",
                ],
                "test_expectations": validation_commands or ["Run the project's declared test or gate command."],
            }
        )
    return suggested[:5]


def _validation_commands(validation: dict[str, Any] | None) -> list[str]:
    if not validation:
        return []
    commands = validation.get("commands", [])
    if not isinstance(commands, list):
        return []
    return [str(command) for command in commands if str(command).strip()]


def _json_list(value: object) -> list[str]:
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if str(item).strip()]
