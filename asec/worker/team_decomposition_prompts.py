"""Prompt builders for team-lead worker-task decomposition."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .team_specs import (
    DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
    DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
)
from .parent_contract_ledger import replan_contract_deficit


MAX_REPLAN_ACCEPTED_TASKS = 8
MAX_REPLAN_STALLED_TASKS = 16


TEAM_LEAD_SYSTEM_PROMPT = (
    "You are a local team lead. Decompose one assigned engineering task into small, ordered internal tasks. "
    "Return only valid JSON. Do not propose work outside the provided owned paths."
)


def decomposition_prompt(task: sqlite3.Row, *, max_internal_tasks: int) -> str:
    return json.dumps(
        {
            "instruction": (
                "Split this parent task into small internal worker-team tasks. Each internal task must be "
                "independently reviewable, stay inside parent owned_paths, and preserve the parent task goal. "
                "Estimate the maximum number of distinct files/modules a worker should read and write for each "
                "slice. Keep every slice within the worker effort budget; if a slice would exceed it, split it "
                "again, even when that creates more worker tasks. Prefer dependencies only for true ordering "
                "constraints; independent slices should be parallel-safe."
                " Every implementation slice must be test-owned: include focused_validation describing the narrow "
                "test command or concrete evidence that proves only this slice, and parent_acceptance_owned listing "
                "the parent acceptance criteria this slice truly owns. Parent end-to-end tests are final integration "
                "validation and must not be the only feedback loop for broad multi-slice work."
                " Use estimated_writes=0 for read-only analysis, mapping, inspection, validation, or report slices "
                "that should not edit files. If the parent task requires implementation, refactor, cleanup, or code "
                "changes, do not create pure find/locate/confirm/map slices. Discovery must be part of a worker "
                "slice that also decides and either implements a bounded change or reports a structured blocker. "
                "Never create standalone file-location tasks; likely file and symbol locations come from the "
                "code intelligence context bundle prepared before worker execution."
            ),
            "worker_effort_budget": {
                "max_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                "max_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                "read_definition": "distinct source files/modules a worker may inspect before reporting completion or blocker",
                "write_definition": "distinct files a worker may create or modify",
            },
            "output_contract": {
                "oversized_response": {
                    "status": "requires_further_parent_split",
                    "reason": "why the parent task cannot fit this worker-team budget",
                    "suggested_parent_tasks": [_parent_split_contract()],
                },
                "internal_tasks": [
                    {
                        "title": "short task title",
                        "goal": "specific implementation goal",
                        "owned_paths": ["path/from/parent"],
                        "acceptance_criteria": ["criterion covered by this internal task"],
                        "test_expectations": ["optional command or evidence"],
                        "dependencies": ["optional prior internal task title"],
                        "assigned_role": "worker role",
                        "estimated_reads": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "estimated_writes": 1,
                        "focused_validation": ["narrow command or concrete evidence for this slice"],
                        "parent_acceptance_owned": ["exact parent acceptance criterion this slice owns"],
                        "split_reason": "why this is small enough for one worker",
                        "parallel_group": "optional stable label for independent sibling work",
                    }
                ]
            },
            "max_internal_tasks": max_internal_tasks,
            "parent_task": _task_payload(task),
            "parent_acceptance_contract": _acceptance_contract(json.loads(task["acceptance_criteria"])),
        },
        indent=2,
        sort_keys=True,
    )


def package_decomposition_prompt(
    task: sqlite3.Row,
    *,
    package: dict[str, Any],
    team_plan: dict[str, Any],
    max_internal_tasks: int,
) -> str:
    plan_metadata = team_plan.get("metadata", {})
    return json.dumps(
        {
            "instruction": (
                "Decompose this engineering-team package into small worker tasks for this team. "
                "Do not execute the full engineering package as one worker task unless it is already small enough "
                "for one worker under the effort budget. Preserve the parent objective and the package goal. "
                "Use the coordination ledger for shared invariants and integration context, but keep every "
                "worker task inside this package's owned_paths. Use estimated_writes=0 for read-only analysis, "
                "mapping, inspection, validation, or report slices that should not edit files. Every implementation "
                "slice must be test-owned: include focused_validation describing the narrow test command or concrete "
                "evidence that proves only this slice, and parent_acceptance_owned listing the package or parent "
                "acceptance criteria this slice truly owns. Parent/package end-to-end tests are final integration "
                "validation and must not be the only feedback loop for broad multi-slice work. If the package or "
                "parent task requires implementation, refactor, cleanup, or code changes, do not create pure "
                "find/locate/confirm/map slices. Discovery must be part of a worker slice that also decides and "
                "either implements a bounded change or reports a structured blocker. Never create standalone "
                "file-location tasks; likely file and symbol locations come from the code intelligence context "
                "bundle prepared before worker execution."
            ),
            "worker_effort_budget": {
                "max_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                "max_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                "read_definition": "distinct source files/modules a worker may inspect before reporting completion or blocker",
                "write_definition": "distinct files a worker may create or modify",
            },
            "output_contract": {
                "oversized_response": {
                    "status": "requires_further_parent_split",
                    "reason": "why this package cannot fit this worker-team budget",
                    "suggested_parent_tasks": [_parent_split_contract()],
                },
                "internal_tasks": [
                    {
                        "title": "short worker task title",
                        "goal": "specific worker-level outcome",
                        "owned_paths": ["path/from/package"],
                        "acceptance_criteria": ["criterion covered by this worker task"],
                        "test_expectations": ["optional command or evidence"],
                        "dependencies": ["optional prior internal task title"],
                        "assigned_role": package.get("team_lead_role", "worker"),
                        "estimated_reads": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "estimated_writes": 1,
                        "focused_validation": ["narrow command or concrete evidence for this slice"],
                        "parent_acceptance_owned": ["exact package or parent acceptance criterion this slice owns"],
                        "split_reason": "why this is small enough for one worker",
                        "parallel_group": "optional stable label for independent sibling work",
                    }
                ]
            },
            "max_internal_tasks": max_internal_tasks,
            "parent_task": _task_payload(task),
            "parent_acceptance_contract": _acceptance_contract(json.loads(task["acceptance_criteria"])),
            "engineering_team_plan": {
                "id": team_plan["id"],
                "rationale": team_plan.get("rationale"),
                "coordination_ledger": plan_metadata.get("coordination_ledger"),
            },
            "engineering_team_package": {
                "id": package["id"],
                "sequence": package["sequence"],
                "title": package["title"],
                "goal": package["goal"],
                "owned_paths": package["owned_paths"],
                "acceptance_criteria": package["acceptance_criteria"],
                "test_expectations": package["test_expectations"],
                "dependencies": package["dependencies"],
                "metadata": package.get("metadata", {}),
            },
        },
        indent=2,
        sort_keys=True,
    )


def replan_decomposition_prompt(
    task: sqlite3.Row,
    *,
    worker_team: dict[str, Any],
    team_tasks: list[dict[str, Any]],
    retry_internal_task_ids: list[str],
    review: dict[str, Any],
    max_internal_tasks: int,
) -> str:
    retry_ids = {str(task_id) for task_id in retry_internal_task_ids}
    accepted_tasks = [
        task for task in team_tasks
        if task["status"] == "succeeded" and task.get("blocker") != "superseded by team-lead replan"
    ][-MAX_REPLAN_ACCEPTED_TASKS:]
    stalled_tasks = [
        task for task in team_tasks
        if str(task["id"]) in retry_ids
        and task["status"] in {"pending", "running", "blocked", "failed"}
    ][-MAX_REPLAN_STALLED_TASKS:]
    repair_contract_deficit = replan_contract_deficit(review, [str(task["id"]) for task in stalled_tasks])
    return json.dumps(
        {
            "instruction": (
                "Replan only the remaining stalled worker-team work. Preserve succeeded internal tasks as accepted "
                "evidence and do not ask workers to redo them. Replace the retry_internal_task_ids with fresh, "
                "smaller worker tasks that address the blockers and stay inside the parent owned_paths. "
                "Prefer more small parallel-safe tasks over one broad retry. Do not include already-succeeded "
                "tasks in the output."
                " Replacement implementation tasks must restore test ownership: include focused_validation for the "
                "specific failing behavior and parent_acceptance_owned for the exact parent criteria the replacement "
                "owns. Use repair_contract_deficit as the authoritative list of parent acceptance IDs/texts this "
                "replan must repair; do not re-own acceptance already assigned to healthy pending or succeeded tasks. "
                "Do not expand into overlapping packages; split only by failing behavior ownership."
                " Use estimated_writes=0 for read-only continuation slices that only need more focused inspection. "
                "If the stalled parent requires implementation, refactor, cleanup, or code changes, do not replace "
                "it with pure find/locate/confirm/map slices. Replacement tasks must include decide and "
                "implement-or-block responsibility. Never create standalone file-location replacement tasks; "
                "likely file and symbol locations come from the code intelligence context bundle."
            ),
            "worker_effort_budget": {
                "max_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                "max_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                "read_definition": "distinct source files/modules a worker may inspect before reporting completion or blocker",
                "write_definition": "distinct files a worker may create or modify",
            },
            "output_contract": {
                "oversized_response": {
                    "status": "requires_further_parent_split",
                    "reason": "why the remaining work cannot fit this retry budget",
                    "suggested_parent_tasks": [_parent_split_contract()],
                },
                "internal_tasks": [
                    {
                        "title": "short replacement task title",
                        "goal": "specific retry goal based on blocker evidence",
                        "owned_paths": ["path/from/parent"],
                        "acceptance_criteria": ["criterion covered by this replacement task"],
                        "test_expectations": ["optional command or evidence"],
                        "dependencies": ["optional prior internal task title"],
                        "assigned_role": worker_team.get("team_lead_role", "worker"),
                        "estimated_reads": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "estimated_writes": 1,
                        "focused_validation": ["narrow command or concrete evidence for this replacement"],
                        "parent_acceptance_owned": ["exact parent acceptance criterion this replacement owns"],
                        "split_reason": "why this replacement is smaller and retryable",
                        "parallel_group": "optional stable label for independent sibling retry work",
                    }
                ]
            },
            "max_internal_tasks": max_internal_tasks,
            "parent_task": _task_payload(task),
            "parent_acceptance_contract": _acceptance_contract(json.loads(task["acceptance_criteria"])),
            "repair_contract_deficit": repair_contract_deficit,
            "worker_team": {
                "id": worker_team["id"],
                "status": worker_team["status"],
                "team_lead_role": worker_team["team_lead_role"],
                "metadata": _compact_metadata(worker_team.get("metadata", {})),
            },
            "parent_review": _replan_review_payload(review),
            "retry_internal_task_ids": [str(task["id"]) for task in stalled_tasks],
            "accepted_internal_tasks": [_team_task_payload(task) for task in accepted_tasks],
            "stalled_internal_tasks": [_team_task_payload(task) for task in stalled_tasks],
        },
        indent=2,
        sort_keys=True,
    )


def _task_payload(task: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": task["id"],
        "title": task["title"],
        "goal": task["goal"],
        "owner_role": task["owner_role"],
        "owned_paths": json.loads(task["owned_paths"]),
        "acceptance_criteria": json.loads(task["acceptance_criteria"]),
        "test_expectations": json.loads(task["test_expectations"]),
    }


def _parent_split_contract() -> dict[str, Any]:
    return {
        "title": "bounded parent task title",
        "goal": "concrete parent-level outcome",
        "owned_paths": ["path/from/parent"],
        "acceptance_criteria": ["observable behavior this child parent owns"],
        "test_expectations": ["executable command or concrete evidence required before completion"],
        "dependencies": ["optional prior suggested parent task title"],
        "owner_role": "optional role for this child parent task",
    }


def _acceptance_contract(acceptance_criteria: list[str]) -> list[dict[str, str]]:
    return [
        {"id": f"AC{index}", "text": criterion}
        for index, criterion in enumerate(acceptance_criteria, start=1)
        if isinstance(criterion, str) and criterion.strip()
    ]


def _team_task_payload(team_task: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": team_task["id"],
        "sequence": team_task["sequence"],
        "title": team_task["title"],
        "goal": team_task["goal"],
        "status": team_task["status"],
        "owned_paths": team_task["owned_paths"],
        "acceptance_criteria": team_task["acceptance_criteria"],
        "test_expectations": team_task["test_expectations"],
        "dependencies": team_task["dependencies"],
        "worker_subloop_id": team_task["worker_subloop_id"],
        "result_ref": team_task["result_ref"],
        "blocker": team_task["blocker"],
        "metadata": _compact_metadata(team_task.get("metadata", {})),
    }


def _compact_metadata(metadata: Any) -> dict[str, Any]:
    if not isinstance(metadata, dict):
        return {}
    allowed = {
        "replanned",
        "replan_of_worker_team_id",
        "package_title",
        "parallel_group",
        "validation_contract",
        "validation_scope",
    }
    return {key: metadata[key] for key in allowed if key in metadata}


def _replan_review_payload(review: dict[str, Any]) -> dict[str, Any]:
    return {
        key: review[key]
        for key in (
            "policy_outcome",
            "recommended_action",
            "reason",
            "retry_internal_task_ids",
            "validation_ownership",
            "parent_contract_ledger",
        )
        if key in review
    }
