from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from asec.storage.types import DatabaseConnection

from ..monitoring.artifacts import now, read_artifact
from ..monitoring.audit import record_event
from ..runtime.config import Config
from .storage.repositories import worker_execution as execution_repo
from .storage.repositories import worker_teams as team_repo
from .subloop_attempts import list_worker_attempts
from .team_specs import WorkerTeamTaskSpec
from .task_intent import task_intent_metadata
from .tool_contracts import MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS, MAX_WORKER_READ_FILE_REQUESTS


@dataclass(frozen=True)
class ContinuationPlan:
    reused_task_ids: list[str]
    specs: list[WorkerTeamTaskSpec]


def pending_parent_validation_retry_can_continue_without_model(
    *,
    team_tasks: list[dict[str, Any]],
    retry_internal_task_ids: list[str],
    review: dict[str, Any],
) -> bool:
    if not retry_internal_task_ids:
        return False
    tasks_by_id = {str(task["id"]): task for task in team_tasks}
    retry_policies = review.get("retry_policies")
    if not isinstance(retry_policies, dict):
        return False
    allowed_modes = {"implementation_repair", "validation_only", "same_slice"}
    for task_id in retry_internal_task_ids:
        task = tasks_by_id.get(str(task_id))
        if task is None:
            return False
        metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
        is_existing_continuation = bool(metadata.get("continued_from_worker_team_task_id"))
        if metadata.get("validation_scope") != "parent" and not is_existing_continuation:
            return False
        policy = retry_policies.get(str(task_id))
        if not isinstance(policy, dict) or policy.get("mode") not in allowed_modes:
            return False
    return True


def continuation_plan_for_retry_tasks(
    conn: DatabaseConnection,
    config: Config,
    *,
    team_tasks: list[dict[str, Any]],
    retry_internal_task_ids: list[str],
    review: dict[str, Any],
    actor: str,
) -> ContinuationPlan:
    tasks_by_id = {str(task["id"]): task for task in team_tasks}
    timestamp = now()
    specs: list[WorkerTeamTaskSpec] = []
    reused_task_ids: list[str] = []
    used_titles = {str(task["title"]) for task in team_tasks}
    for task_id in retry_internal_task_ids:
        original = tasks_by_id[task_id]
        metadata = dict(original["metadata"]) if isinstance(original.get("metadata"), dict) else {}
        prior_changed_files = prior_changed_files_for_task(conn, config, original, tasks_by_id)
        prior_attempts = task_attempts_for_lineage(conn, original, tasks_by_id)
        verification_only = needs_verification_continuation(original, prior_changed_files, prior_attempts)
        retry_policy = (review.get("retry_policies") or {}).get(str(task_id), {})
        retry_mode = retry_policy.get("mode")
        if retry_mode == "implementation_repair":
            verification_only = False
            parent_validation_repair = metadata.get("validation_scope") == "parent"
            metadata["verification_only"] = False
            metadata["implementation_pressure"] = True
            if parent_validation_repair:
                metadata["validation_scope"] = "deferred_parent"
            estimated_writes = metadata.get("estimated_writes", 1)
            if not isinstance(estimated_writes, int) or isinstance(estimated_writes, bool) or estimated_writes <= 0:
                estimated_writes = 1
            metadata["estimated_writes"] = estimated_writes
            metadata["task_intent"] = task_intent_metadata(
                task_kind="implementation",
                deliverable_types=["code_change"],
                estimated_writes=estimated_writes,
                requires_code_change=True,
                allows_no_change=False,
                requires_discovery=False,
                scope_kind="implementation_slice",
            )
            if metadata.get("repair_task_for_worker_team_task_id"):
                metadata["retry_policy"] = retry_policy
                metadata["retry_mode"] = retry_mode
                failure_summary = str(original.get("blocker") or retry_policy.get("reason") or "implementation failure")
                metadata["repair_failure"] = shorten_failure_summary(failure_summary)
                team_repo.update_worker_team_task_metadata(
                    conn,
                    worker_team_task_id=task_id,
                    metadata_json=json.dumps(metadata, sort_keys=True),
                )
                team_repo.reset_worker_team_task_for_retry(conn, worker_team_task_id=task_id)
                reused_task_ids.append(task_id)
                record_event(
                    conn,
                    config,
                    actor=actor,
                    event_type="worker_team.repair_task.reused",
                    target_type="worker_team_task",
                    target_id=task_id,
                    metadata={"retry_mode": retry_mode, "repair_failure": metadata.get("repair_failure")},
                )
                continue
        elif retry_mode == "validation_only":
            verification_only = True
        if metadata.get("continued_from_worker_team_task_id"):
            metadata.update({
                "continuation_reason": review.get("reason"),
                "retry_policy": retry_policy,
                "retry_mode": retry_mode,
            })
            team_repo.update_worker_team_task_metadata(
                conn,
                worker_team_task_id=task_id,
                metadata_json=json.dumps(metadata, sort_keys=True),
            )
            team_repo.reset_worker_team_task_for_retry(conn, worker_team_task_id=task_id)
            reused_task_ids.append(task_id)
            record_event(
                conn,
                config,
                actor=actor,
                event_type="worker_team.continuation_task.reused",
                target_type="worker_team_task",
                target_id=task_id,
                metadata={"retry_mode": retry_mode, "reason": review.get("reason")},
            )
            continue
        prior_max_read_file_requests = metadata.get("max_read_file_requests")
        if not isinstance(prior_max_read_file_requests, int) or isinstance(prior_max_read_file_requests, bool):
            prior_max_read_file_requests = MAX_WORKER_READ_FILE_REQUESTS
        max_read_file_requests = prior_max_read_file_requests
        if retry_mode != "implementation_repair":
            max_read_file_requests = max(
                prior_max_read_file_requests,
                MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS,
            )
        metadata.update({
            "continued_from_worker_team_task_id": task_id,
            "continuation_reason": review.get("reason"),
            "retry_policy": retry_policy,
            "retry_mode": retry_mode,
            "estimated_writes": 0 if verification_only else metadata.get("estimated_writes", 0),
            "max_read_file_requests": max_read_file_requests,
        })
        if prior_changed_files:
            metadata["prior_changed_files"] = prior_changed_files
        if verification_only:
            metadata.update({
                "verification_only": True,
                "implementation_pressure": False,
                "prior_changed_files": prior_changed_files,
                "task_intent": task_intent_metadata(
                    task_kind="verification",
                    deliverable_types=["analysis_report"],
                    estimated_writes=0,
                    requires_code_change=False,
                    allows_no_change=True,
                    requires_discovery=False,
                    scope_kind="verification_slice",
                ),
            })
        title = continuation_title(str(original["title"]), used_titles)
        used_titles.add(title)
        goal = str(original["goal"])
        acceptance_criteria = list(original["acceptance_criteria"])
        test_expectations = list(original["test_expectations"])
        if retry_mode == "implementation_repair":
            failure_summary = str(original.get("blocker") or retry_policy.get("reason") or "implementation failure")
            failure_summary = shorten_failure_summary(failure_summary)
            parent_validation_repair = metadata.get("validation_scope") == "deferred_parent" and original.get("metadata", {}).get(
                "validation_scope"
            ) == "parent"
            if parent_validation_repair:
                title = continuation_title("Repair Parent Acceptance Failure", used_titles)
                used_titles.add(title)
                goal = (
                    "Repair the implementation defect revealed by parent acceptance validation. Apply the smallest "
                    "code change in the prior implementation files; do not only rerun validation. Failure evidence: "
                    f"{failure_summary}"
                )
            else:
                goal = (
                    "Repair the implementation failure in this slice. Apply the smallest code change that fixes the "
                    "recorded failure; do not only rerun validation. Failure evidence: "
                    f"{failure_summary}"
                )
            acceptance_criteria = [
                "Implement the smallest code change that fixes the recorded failure.",
                "Run focused validation for the repaired code path.",
                "Report the changed files and the validation result.",
            ]
            test_expectations = test_expectations or [
                "Run the narrowest relevant test command after implementing the repair."
            ]
            metadata["repair_failure"] = failure_summary
            metadata["repair_task_for_worker_team_task_id"] = task_id
        elif verification_only:
            goal = (
                "Verify the existing changes from the previous attempt without editing files again. "
                f"Previously changed files: {', '.join(prior_changed_files)}. "
                "Run the narrowest relevant checks and report concrete evidence."
            )
            acceptance_criteria = [
                "Do not modify files unless a verification failure proves the prior change is incomplete.",
                f"Verify the recorded changes in: {', '.join(prior_changed_files)}.",
                "Submit an analysis_report with the commands run, results, and any remaining blocker.",
            ]
            test_expectations = test_expectations or [
                "Run the focused test or validation command for the previously changed files."
            ]
        specs.append(
            WorkerTeamTaskSpec(
                title=title,
                goal=goal,
                owned_paths=list(original["owned_paths"]),
                acceptance_criteria=acceptance_criteria,
                test_expectations=test_expectations,
                dependencies=list(original["dependencies"]),
                assigned_role=str(original["assigned_role"]),
                metadata=metadata,
            )
        )
        team_repo.skip_worker_team_task_for_replan(
            conn,
            worker_team_task_id=task_id,
            blocker="continued by same-slice worker-team parent review",
            completed_at=timestamp,
        )
    return ContinuationPlan(reused_task_ids=reused_task_ids, specs=specs)


def shorten_failure_summary(value: str, *, limit: int = 500) -> str:
    text = " ".join(value.split())
    if len(text) <= limit:
        return text
    failed_marker = "FAILED "
    assertion_marker = "AssertionError"
    parts: list[str] = []
    for marker in (assertion_marker, failed_marker):
        index = text.find(marker)
        if index >= 0:
            parts.append(text[index:index + 220])
    if parts:
        text = " | ".join(parts)
    if len(text) <= limit:
        return text
    return f"{text[:limit - 3].rstrip()}..."


def prior_changed_files_for_task(
    conn: DatabaseConnection,
    config: Config,
    task: dict[str, Any],
    tasks_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    changed_files: set[str] = set()
    for lineage_task in task_lineage(task, tasks_by_id):
        metadata = lineage_task.get("metadata") if isinstance(lineage_task.get("metadata"), dict) else {}
        values = metadata.get("prior_changed_files") if isinstance(metadata, dict) else []
        if isinstance(values, list):
            changed_files.update(str(path) for path in values if str(path).strip())
        subloop_id = lineage_task.get("worker_subloop_id")
        if subloop_id:
            for attempt in list_worker_attempts(conn, str(subloop_id)):
                attempt_metadata = attempt.get("metadata") if isinstance(attempt.get("metadata"), dict) else {}
                attempt_files = attempt_metadata.get("changed_files") if isinstance(attempt_metadata, dict) else []
                if isinstance(attempt_files, list):
                    changed_files.update(str(path) for path in attempt_files if str(path).strip())
        result_ref = lineage_task.get("result_ref")
        if result_ref:
            artifact = execution_repo.get_artifact(conn, str(result_ref))
            if artifact is not None:
                try:
                    payload = json.loads(read_artifact(config, artifact["content_ref"]))
                except (OSError, json.JSONDecodeError):
                    payload = {}
                result_files = payload.get("changed_files") if isinstance(payload, dict) else []
                if isinstance(result_files, list):
                    changed_files.update(str(path) for path in result_files if str(path).strip())
    return sorted(changed_files)


def task_attempts_for_lineage(
    conn: DatabaseConnection,
    task: dict[str, Any],
    tasks_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    attempts: list[dict[str, Any]] = []
    for lineage_task in task_lineage(task, tasks_by_id):
        subloop_id = lineage_task.get("worker_subloop_id")
        if subloop_id:
            attempts.extend(list_worker_attempts(conn, str(subloop_id)))
    return attempts


def task_lineage(task: dict[str, Any], tasks_by_id: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    lineage: list[dict[str, Any]] = []
    current = task
    seen: set[str] = set()
    while current:
        current_id = str(current.get("id"))
        if current_id in seen:
            break
        seen.add(current_id)
        lineage.append(current)
        metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
        parent_id = metadata.get("continued_from_worker_team_task_id")
        current = tasks_by_id.get(str(parent_id)) if parent_id else None
    return lineage


def needs_verification_continuation(
    task: dict[str, Any],
    prior_changed_files: list[str],
    attempts: list[dict[str, Any]],
) -> bool:
    if not prior_changed_files:
        return False
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    if metadata.get("verification_only"):
        return False
    intent = metadata.get("task_intent") if isinstance(metadata.get("task_intent"), dict) else {}
    deliverables = intent.get("deliverable_types", []) if isinstance(intent, dict) else []
    implementation_intent = bool(metadata.get("verification_only")) or bool(intent.get("requires_code_change")) or str(intent.get("task_kind") or "").lower() in {
        "implementation",
        "refactor",
        "bugfix",
        "docs_change",
        "test_change",
        "tooling_change",
    }
    if not implementation_intent and not {"code_change", "test_change", "docs_change", "tooling_change"}.intersection(
        str(item).lower() for item in deliverables
    ):
        return False
    latest_critique = str(task.get("blocker") or "")
    for attempt in attempts:
        latest_critique = str(attempt.get("critique") or latest_critique)
    text = latest_critique.lower()
    return any(marker in text for marker in (
        "test",
        "verification",
        "evidence",
        "validation",
        "result_contract",
        "changed_files",
    ))


def continuation_title(base_title: str, used_titles: set[str]) -> str:
    candidate = f"{base_title} continuation"
    suffix = 2
    while candidate in used_titles:
        candidate = f"{base_title} continuation {suffix}"
        suffix += 1
    return candidate
