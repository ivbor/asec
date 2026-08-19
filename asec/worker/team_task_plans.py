"""Prompt-facing plan payloads for worker-team internal tasks."""

from __future__ import annotations

from typing import Any

from .team_specs import (
    DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
    DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
)
from .task_intent import is_discovery_only_task, requires_implementation
from .tool_contracts import MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS, MAX_WORKER_READ_FILE_REQUESTS


def worker_team_task_plan(
    team_task: dict[str, Any],
    parent_plan: str | dict[str, Any] | list[Any] | None,
    *,
    team_memory: dict[str, Any] | None = None,
) -> dict[str, Any]:
    metadata = team_task.get("metadata", {})
    estimated_writes = metadata.get("estimated_writes")
    implementation_pressure = bool(metadata.get("implementation_pressure")) or requires_implementation(
        [
            team_task.get("title", ""),
            team_task.get("goal", ""),
            *(team_task.get("acceptance_criteria") or []),
        ]
    )
    discovery_only = is_discovery_only_task(
        [
            team_task.get("title", ""),
            team_task.get("goal", ""),
            *(team_task.get("acceptance_criteria") or []),
        ]
    )
    max_read_file_requests = metadata.get("max_read_file_requests")
    if max_read_file_requests is None and estimated_writes == 0:
        max_read_file_requests = MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS
    if max_read_file_requests is None:
        max_read_file_requests = MAX_WORKER_READ_FILE_REQUESTS
    return {
        "mode": "worker_team_internal_task",
        "parent_plan": parent_plan,
        "team_memory": team_memory or {"schema_version": 1, "accepted_results": []},
        "team_task": {
            "id": team_task["id"],
            "sequence": team_task["sequence"],
            "title": team_task["title"],
            "goal": team_task["goal"],
            "owned_paths": team_task["owned_paths"],
            "acceptance_criteria": team_task["acceptance_criteria"],
            "test_expectations": team_task["test_expectations"],
        },
        "worker_effort_budget": {
            "estimated_reads": metadata.get("estimated_reads"),
            "estimated_writes": metadata.get("estimated_writes"),
            "max_reads": metadata.get("max_reads_per_worker", DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK),
            "max_writes": metadata.get("max_writes_per_worker", DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK),
            "max_read_file_requests": max_read_file_requests,
            "split_reason": metadata.get("split_reason"),
            "parallel_group": metadata.get("parallel_group"),
            "rules": [
                "Treat estimated_reads as the maximum distinct source files/modules this slice should inspect.",
                "Treat estimated_writes as the maximum distinct files this slice should modify.",
                "Read-only analysis/report slices may use max_read_file_requests focused raw reads without expanding edit scope.",
                "If the slice cannot be completed within this budget, stop with a blocker requesting a narrower split.",
            ],
        },
        "team_lead_instruction": (
            "Execute only this internal team task. Do not attempt the whole parent task unless this slice "
            "explicitly requires it. Report blockers instead of broadening scope."
        ),
        "implementation_pressure": {
            "required": implementation_pressure,
            "discovery_only_slice": discovery_only,
            "rules": [
                "For implementation/refactor slices, use discovery only as the first step inside the same attempt.",
                "Do not report completion merely because candidate files were found or confirmed.",
                "Complete with changed_files and focused verification, or submit a no_change_decision/blocker with concrete evidence.",
            ],
        },
        "deliverable_guidance": {
            "file_change_types": ["code_change", "test_change", "docs_change", "tooling_change"],
            "no_file_change_types": ["analysis_report", "prose_answer", "no_change_decision"],
            "rules": [
                "Use file_change_types only when this internal task actually changes files.",
                "Use analysis_report for investigation, audit, or validation work that produces conclusions without edits.",
                "Use no_change_decision when the requested condition is already satisfied and no edit is needed.",
                "For verification-only internal tasks, cite command/test evidence and inspected facts instead of inventing changed files.",
            ],
        },
    }
