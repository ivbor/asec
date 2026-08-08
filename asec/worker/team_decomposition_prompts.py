"""Prompt builders for team-lead worker-task decomposition."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .team_specs import (
    DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
    DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
)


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
            ),
            "worker_effort_budget": {
                "max_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                "max_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                "read_definition": "distinct source files/modules a worker may inspect before reporting completion or blocker",
                "write_definition": "distinct files a worker may create or modify",
            },
            "output_contract": {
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
                        "split_reason": "why this is small enough for one worker",
                        "parallel_group": "optional stable label for independent sibling work",
                    }
                ]
            },
            "max_internal_tasks": max_internal_tasks,
            "parent_task": _task_payload(task),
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
                "worker task inside this package's owned_paths."
            ),
            "worker_effort_budget": {
                "max_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                "max_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                "read_definition": "distinct source files/modules a worker may inspect before reporting completion or blocker",
                "write_definition": "distinct files a worker may create or modify",
            },
            "output_contract": {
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
                        "split_reason": "why this is small enough for one worker",
                        "parallel_group": "optional stable label for independent sibling work",
                    }
                ]
            },
            "max_internal_tasks": max_internal_tasks,
            "parent_task": _task_payload(task),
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
