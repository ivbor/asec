from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..runtime.config import Config
from .execution_results import ToolTrace
from .tool_contracts import (
    MAX_WORKER_READ_FILE_REQUESTS,
    SCOPED_CONTEXT_DEPENDENCY_LIMIT,
    SCOPED_CONTEXT_RANKED_PATH_LIMIT,
    SCOPED_CONTEXT_SELECTED_PATH_LIMIT,
    SCOPED_CONTEXT_SYMBOL_LIMIT,
    TOOL_SCHEMA_EXAMPLES,
)


def read_worker_system_prompt(config: Config) -> str:
    prompt_path = config.prompts_dir / "general_software_engineer.md"
    if not prompt_path.exists():
        raise ValueError(f"worker prompt not found: {prompt_path}")
    return prompt_path.read_text(encoding="utf-8")


def build_worker_execution_prompt(
    *,
    task: dict[str, Any],
    context_bundle: dict[str, Any],
    plan: str | dict[str, Any] | list[Any] | None,
    enforce_tool_loop: bool,
    repo_regression_benchmarks: dict[str, Any],
    path_expansion_state: dict[str, Any],
    tool_traces: list[ToolTrace] | None = None,
    tool_round: int | None = None,
    max_tool_rounds: int | None = None,
    edit_attempts_used: int = 0,
    read_file_requests_used: int = 0,
    max_read_file_requests: int = MAX_WORKER_READ_FILE_REQUESTS,
    model_timeout_seconds: float | None = None,
) -> str:
    instruction = (
        "Plan the task and return supervised tool requests only. Do not edit files directly. "
        "Use write_file/edit_file/test_command requests for implementation and validation. "
        "The supervisor will execute approved requests and call you again with tool_traces until no more "
        "tool requests are needed or the edit-attempt budget is exhausted. Read-only discovery requests do not "
        "consume the edit-attempt budget."
    )
    if not enforce_tool_loop:
        instruction = (
            "Execute the task by editing only the owned paths. Use the context bundle before opening "
            "additional files. Keep changes bounded to the acceptance criteria. Do not perform merge, "
            "review, approval, or post-merge validation work."
        )
    prompt_task, parent_task = team_task_prompt_scope(task, plan)
    read_budget_remaining = max(max_read_file_requests - read_file_requests_used, 0)
    timeout = model_timeout_seconds if model_timeout_seconds is not None else 300.0
    return json.dumps(
        {
            "instruction": instruction,
            "task": prompt_task,
            "parent_task": parent_task,
            "plan": plan,
            "context_bundle": context_bundle,
            "discovery_contract": {
                "initial_context": "scoped",
                "full_context_available_via": "code_intelligence_query",
                "file_location_policy": {
                    "source": "context_bundle.starting_points",
                    "rule": (
                        "Likely file and symbol locations are provided before worker execution. Do not treat "
                        "locating files as a standalone deliverable; use starting_points first, then "
                        "code_intelligence_query only for omitted structured context needed to implement, "
                        "verify, or report a concrete blocker."
                    ),
                },
                "read_file_budget": {
                    "max_requests": max_read_file_requests,
                    "used": read_file_requests_used,
                    "remaining": read_budget_remaining,
                    "status": _read_file_budget_status(read_budget_remaining),
                    "rules": [
                        "A raw read_file is policy-blocked until a successful code_intelligence_query has been used in this worker run.",
                        "Use read_file only for files you truly need to inspect or edit.",
                        "Prefer start_line/end_line for focused reads.",
                        "When task metadata read_policy.mode is focused, use the smallest start_line/end_line range needed.",
                        "Read-only analysis slices may use the larger focused-read budget, but must still keep each read focused.",
                        "code_intelligence_query calls are unlimited because they return structured context, not file contents.",
                    ],
                },
            },
            "tool_loop": {
                "round": tool_round,
                "max_rounds": max_tool_rounds,
                "max_edits": max_tool_rounds,
                "edit_attempts_used": edit_attempts_used,
                "tool_traces": [trace.to_prompt_payload() for trace in tool_traces or []],
                "completion_signal": (
                    "Return an empty tool_execution_requests list when implementation and validation are complete."
                ),
            },
            "execution_budget": {
                "model_timeout_seconds": timeout,
                "model_elapsed_seconds": 0,
                "model_remaining_seconds": timeout,
                "instruction": (
                    "Complete only work that can be properly verified within this model-call budget. "
                    "Do not begin broad exploration or changes that cannot be finished and tested. "
                    "If the budget is insufficient, return a precise blocker and evidence."
                ),
            },
            "test_command_policy": {
                "allowed_purpose": (
                    "Only exact recognized repo lifecycle operations: run tests for known files/packages, run a "
                    "configured build/check/lint command, or start the developed program through a known project entrypoint."
                ),
                "forbidden": [
                    "arbitrary shell execution",
                    "interpreter eval such as python -c, node -e, ruby -e, perl -e, or php -r",
                    "generic utilities such as printf, sleep, find, sed, cat, grep, or ad hoc scripts",
                    "command strings that inspect or edit files instead of using supervised file tools",
                ],
                "use_tools_instead": {
                    "read": "read_file, list_files, code_intelligence_query",
                    "edit": "edit_file, write_file",
                    "status": "git_status",
                    "metadata_json_validation": "python -m json.tool <relative .asec/*.json> or prose/report evidence",
                },
            },
            "tool_request_contract": {
                "enabled": enforce_tool_loop,
                "shape": [
                    {
                        "tool_name": (
                            "write_file | edit_file | test_command | read_file | list_files | git_status | "
                            "code_intelligence_query"
                        ),
                        "arguments": {},
                        "working_directory": ".",
                    }
                ],
                "field_name": "tool_execution_requests",
                "schemas": TOOL_SCHEMA_EXAMPLES,
                "invalid_tool_request_policy": (
                    "If a prior tool_trace has error_class tool_contract_error, correct the request using the "
                    "matching schema. Invalid requests do not count as progress."
                ),
            },
            "repo_regression_benchmarks": repo_regression_benchmarks,
            "deliverable_contract": {
                "field_name": "worker_result.deliverables",
                "statuses": ["satisfied", "unsatisfied", "blocked", "not_applicable"],
                "types": [
                    "code_change",
                    "test_change",
                    "docs_change",
                    "tooling_change",
                    "prose_answer",
                    "analysis_report",
                    "no_change_decision",
                    "blocker_report",
                ],
                "evidence_types": [
                    "changed_file",
                    "test_result",
                    "tool_result",
                    "prose_artifact",
                    "report",
                    "final_answer",
                    "blocker",
                ],
                "shape": [
                    {
                        "id": "D1",
                        "type": "code_change",
                        "description": "Concrete deliverable being claimed.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [
                            {
                                "type": "changed_file",
                                "ref": "path/or/command/or/artifact",
                                "status": "passed",
                            }
                        ],
                    }
                ],
                "rules": [
                    "Do not mark a required deliverable satisfied unless evidence proves it.",
                    "If any relevant test command failed or was not run, mark test-dependent deliverables unsatisfied or blocked.",
                    "If no code changed, use no_change_decision rather than code_change.",
                    "If a tool failed, reconcile it in deliverables before submitting the final worker_result.",
                ],
            },
            "path_expansion_contract": {
                "field_name": "worker_result.path_expansion_requests",
                "current": path_expansion_state,
                "shape": [
                    {
                        "requested_paths": ["path/inside/repo.py"],
                        "reason": "Concrete argument tied to the assigned deliverable and evidence.",
                        "deliverable_ids": ["D1"],
                        "evidence": ["tool trace or inspected file showing why the path is required"],
                    }
                ],
                "rules": [
                    "Request path expansion instead of editing outside current owned_paths.",
                    "A team lead reviews in-repo non-conflicting path requests and records whether your argument is sufficient.",
                    "Include why the path is necessary and what deliverable it unblocks.",
                    "Do not request paths outside the active repository.",
                ],
            },
            "result_expectation": (
                "When done, summarize changed files, structured deliverables with evidence, acceptance coverage, "
                "tests you ran, and unresolved risks. "
                "If you changed Python code and repo_regression_benchmarks.coverage.command is available, include "
                "that benchmark in tests_run. If the benchmark command is unavailable, use task test_expectations "
                "or discovered repo-native verification commands. If no reliable repo-native command exists, "
                "implement a scoped verification or coverage command when that fits the task boundary, then "
                "request allowlist approval before running it. Escalate only when the required command, "
                "dependency, or scope needs operator approval. For metadata-only validation under .asec, prefer "
                "existing safe commands such as python -m json.tool <relative .asec/*.json> and prose evidence "
                "from inspected facts; do not request bespoke python -c, shell, or inline assertion scripts just to validate "
                "generated metadata. For validation-only work with no changed files, use analysis_report or "
                "no_change_decision deliverables with concrete report/prose evidence instead of code_change, "
                "test_change, docs_change, or tooling_change. "
                "The supervisor will independently record changed files and review evidence."
            ),
        },
        indent=2,
        sort_keys=True,
    )


def _read_file_budget_status(remaining: int) -> str:
    if remaining <= 0:
        return "exhausted: do not request read_file; use code_intelligence_query or report that decomposition is too broad"
    if remaining <= 1:
        return "critical: avoid additional read_file unless it targets the exact file and lines to edit"
    return "available"


def scope_worker_context_bundle(
    context_bundle: dict[str, Any],
    *,
    task: dict[str, Any],
    plan: str | dict[str, Any] | list[Any] | None,
) -> dict[str, Any]:
    prompt_task, _ = team_task_prompt_scope(task, plan)
    owned_paths = prompt_task.get("owned_paths", task.get("owned_paths", []))
    if not isinstance(owned_paths, list):
        owned_paths = task.get("owned_paths", [])
    scoped_ranked_paths = _limit_context_items(
        context_bundle.get("ranked_paths", []),
        owned_paths=owned_paths,
        limit=SCOPED_CONTEXT_RANKED_PATH_LIMIT,
    )
    scoped_selected_paths = _limit_context_items(
        context_bundle.get("selected_paths", []),
        owned_paths=owned_paths,
        limit=SCOPED_CONTEXT_SELECTED_PATH_LIMIT,
    )
    scoped_path_values = {
        item if isinstance(item, str) else item.get("path")
        for item in scoped_selected_paths
        if isinstance(item, str) or isinstance(item, dict)
    }
    scoped_ranked_symbols = _limit_context_items(
        context_bundle.get("ranked_symbols", []),
        owned_paths=owned_paths,
        limit=SCOPED_CONTEXT_SYMBOL_LIMIT,
    )
    scoped_selected_symbols = _limit_context_items(
        context_bundle.get("selected_symbols", []),
        owned_paths=owned_paths,
        limit=SCOPED_CONTEXT_SYMBOL_LIMIT,
    )
    scoped_dependency_edges = [
        edge
        for edge in context_bundle.get("dependency_edges", [])
        if isinstance(edge, dict)
        and (edge.get("source_path") in scoped_path_values or _context_item_in_owned_paths(edge, owned_paths))
    ][:SCOPED_CONTEXT_DEPENDENCY_LIMIT]
    scoped_starting_points = _scoped_starting_points(
        context_bundle.get("starting_points", {}),
        owned_paths=owned_paths,
    )
    return {
        "scope": "scoped_for_worker_prompt",
        "full_context_available_via": "code_intelligence_query",
        "task_id": context_bundle.get("task_id"),
        "project_id": context_bundle.get("project_id"),
        "assembled_at": context_bundle.get("assembled_at"),
        "code_intelligence": context_bundle.get("code_intelligence", {}),
        "owned_paths": owned_paths,
        "ownership_hints": _limit_context_items(
            context_bundle.get("ownership_hints", []),
            owned_paths=owned_paths,
            limit=12,
        ),
        "ranked_paths": scoped_ranked_paths,
        "starting_points": scoped_starting_points,
        "selected_paths": scoped_selected_paths,
        "ranked_symbols": scoped_ranked_symbols,
        "selected_symbols": scoped_selected_symbols,
        "dependency_edges": scoped_dependency_edges,
        "unsupported_paths": _limit_context_items(
            context_bundle.get("unsupported_paths", []),
            owned_paths=owned_paths,
            limit=24,
        ),
        "omitted_context": {
            "selected_paths": max(len(context_bundle.get("selected_paths", [])) - len(scoped_selected_paths), 0),
            "selected_symbols": max(len(context_bundle.get("selected_symbols", [])) - len(scoped_selected_symbols), 0),
            "dependency_edges": max(len(context_bundle.get("dependency_edges", [])) - len(scoped_dependency_edges), 0),
            "navigation": "Use code_intelligence_query for omitted structured context before raw read_file.",
        },
    }


def team_task_prompt_scope(
    task: dict[str, Any],
    plan: str | dict[str, Any] | list[Any] | None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    if not isinstance(plan, dict) or plan.get("mode") != "worker_team_internal_task":
        return task, None
    team_task = plan.get("team_task")
    if not isinstance(team_task, dict):
        return task, None
    scoped_task = dict(task)
    for key in ["title", "goal", "owned_paths", "acceptance_criteria", "test_expectations", "metadata"]:
        if key in team_task:
            scoped_task[key] = team_task[key]
    scoped_task["parent_task_id"] = task.get("id")
    scoped_task["worker_team_task_id"] = team_task.get("id")
    return scoped_task, task


def _limit_context_items(items: Any, *, owned_paths: list[Any], limit: int) -> list[Any]:
    if not isinstance(items, list):
        return []
    scoped = [item for item in items if _context_item_in_owned_paths(item, owned_paths)]
    if not scoped:
        scoped = items
    return scoped[:limit]


def _scoped_starting_points(value: Any, *, owned_paths: list[Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {
            "purpose": "No precomputed starting points were available; use ranked_paths before any raw reads.",
            "primary_paths": [],
            "primary_symbols": [],
        }
    return {
        "purpose": value.get(
            "purpose",
            "Precomputed likely files and symbols for worker execution.",
        ),
        "primary_paths": _limit_context_items(
            value.get("primary_paths", []),
            owned_paths=owned_paths,
            limit=SCOPED_CONTEXT_RANKED_PATH_LIMIT,
        ),
        "primary_symbols": _limit_context_items(
            value.get("primary_symbols", []),
            owned_paths=owned_paths,
            limit=SCOPED_CONTEXT_SYMBOL_LIMIT,
        ),
    }


def _context_item_in_owned_paths(item: Any, owned_paths: list[Any]) -> bool:
    paths = [str(path).strip("/") for path in owned_paths if isinstance(path, str)]
    if not paths:
        return True
    item_paths: list[str] = []
    if isinstance(item, str):
        item_paths.append(item.strip("/"))
    elif isinstance(item, dict):
        for key in ["path", "source_path", "target_path"]:
            value = item.get(key)
            if isinstance(value, str):
                item_paths.append(value.strip("/"))
    return any(
        item_path == owned_path or item_path.startswith(f"{owned_path}/")
        for item_path in item_paths
        for owned_path in paths
    )
