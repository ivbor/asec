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
from .validation_obligations import task_validation_obligations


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
    small_task_mode: bool = False,
    inline_file_context: list[dict[str, Any]] | None = None,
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
    if enforce_tool_loop and small_task_mode and (tool_round is None or tool_round == 1):
        return json.dumps(
            _small_task_initial_prompt_payload(
                task=prompt_task,
                parent_task=parent_task,
                context_bundle=context_bundle,
                inline_file_context=inline_file_context or [],
                tool_round=tool_round,
                max_tool_rounds=max_tool_rounds,
                model_timeout_seconds=timeout,
            ),
            indent=2,
            sort_keys=True,
        )
    if enforce_tool_loop and tool_round is not None and tool_round > 1:
        return json.dumps(
            _worker_followup_prompt_payload(
                task=prompt_task,
                parent_task=parent_task,
                read_budget_remaining=read_budget_remaining,
                tool_traces=tool_traces or [],
                tool_round=tool_round,
                max_tool_rounds=max_tool_rounds,
                edit_attempts_used=edit_attempts_used,
                read_file_requests_used=read_file_requests_used,
                max_read_file_requests=max_read_file_requests,
                model_timeout_seconds=timeout,
                small_task_mode=small_task_mode,
            ),
            indent=2,
            sort_keys=True,
        )
    return json.dumps(
        {
            "prompt_mode": "initial",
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
                "tool_traces": [_compact_tool_trace_payload(trace) for trace in tool_traces or []],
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
            "frontend_tool_dependency_policy": {
                "frontend_plan_tool": "frontend_plan",
                "gui_browser_validation_tool": "browser_automation",
                "visual_analysis_tool": "visual_analysis",
                "rules": [
                    (
                        "For frontend pixel-perfect analysis, workflow, or validation planning, request "
                        "frontend_plan before implementation or browser validation."
                    ),
                    (
                        "Use frontend_plan for plans/pixel-perfect-analysis.plan.md, "
                        "plans/pixel-perfect-validation.plan.md, and plans/pixel_perfect_workflow.md."
                    ),
                    (
                        "For frontend GUI or browser validation, request browser_automation after "
                        "frontend_plan instead of inventing Playwright, Puppeteer, Selenium, screenshot, "
                        "or pixel-diff scripts."
                    ),
                    (
                        "For frontend repair from screenshots, heatmaps, overlays, or reference images, "
                        "request visual_analysis after browser_automation or supplied fixtures and before edit_file."
                    ),
                    (
                        "For picture-to-frontend implementation with reference images and no changed implementation, "
                        "request frontend_plan first and visual_analysis second; defer browser_automation and edits."
                    ),
                    (
                        "Use dependencies to report local_server, browser_automation_runtime, container_runtime, "
                        "or local_process_server evidence gathered through supervised tools or approved fixtures."
                    ),
                    (
                        "Do not claim browser/runtime readiness, screenshots, heatmaps, overlays, or pixel-diff "
                        "metrics unless they came from approved browser_automation execution or supplied fixture "
                        "observations."
                    ),
                ],
            },
            "tool_request_contract": {
                "enabled": enforce_tool_loop,
                "shape": [
                    {
                        "tool_name": (
                            "write_file | edit_file | test_command | read_file | list_files | git_status | "
                            "code_intelligence_query | frontend_plan | browser_automation | visual_analysis"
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
            "validation_obligation_contract": {
                "field_name": "worker_result.validation_obligations",
                "obligations": prompt_task.get("validation_obligations", []),
                "rules": [
                    "Each obligation is a proof obligation for one acceptance criterion.",
                    "Do not mark an obligation satisfied unless a listed verifier command passed.",
                    "For each satisfied obligation, include evidence with type test_result or tool_result, status passed, and ref matching the verifier command.",
                    "If a verifier cannot be run, leave the obligation unsatisfied and report a blocker or failure instead of claiming completion.",
                ],
                "shape": [
                    {
                        "id": "VO1",
                        "status": "satisfied",
                        "evidence": [
                            {
                                "type": "test_result",
                                "ref": "pytest tests/example.py",
                                "status": "passed",
                            }
                        ],
                    }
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


def _worker_followup_prompt_payload(
    *,
    task: dict[str, Any],
    parent_task: dict[str, Any] | None,
    read_budget_remaining: int,
    tool_traces: list[ToolTrace],
    tool_round: int,
    max_tool_rounds: int | None,
    edit_attempts_used: int,
    read_file_requests_used: int,
    max_read_file_requests: int,
    model_timeout_seconds: float,
    small_task_mode: bool = False,
) -> dict[str, Any]:
    result_expectation = (
        "Return only tool_execution_requests until a validation command passes. After passing validation, "
        "the supervisor may synthesize the final worker_result from changed files and tool evidence."
        if small_task_mode
        else (
            "When done, return worker_result with tests_run, test_status, failures, acceptance coverage, "
            "deliverables with evidence, notes, and unresolved risks. Do not repeat tool schemas or prior context."
        )
    )
    return {
        "prompt_mode": "tool_loop_followup_delta",
        "instruction": (
            "Continue the same supervised worker task using the prior stable context and contracts. "
            "Use the new tool_traces to either request the next necessary supervised tools or return final worker_result. "
            "When a failing test trace names an exact specs/ or tests/ file and the expected API, CLI output, "
            "or assertion value is unclear, read that exact test file before guessing another implementation edit. "
            "Do not rerun the same failing validation without first using new evidence from a focused read or making "
            "an implementation edit, unless the trace shows a concrete transient failure."
        ),
        "task": task,
        "parent_task": parent_task,
        "stable_context_refs": {
            "context_bundle": "provided in round 1; request code_intelligence_query for omitted structured context",
            "tool_request_contract": "provided in round 1; valid tool names and argument schemas are unchanged",
            "test_command_policy": "provided in round 1; command allowlist restrictions are unchanged",
            "public_spec_compatibility_contract": (
                "provided in round 1; exact spec-visible APIs, return shapes, CLI options, and flags remain mandatory"
            ),
            "deliverable_contract": "provided in round 1; final worker_result.deliverables still required",
            "path_expansion_contract": "provided in round 1; path expansion shape and rules are unchanged",
            "validation_obligation_contract": "provided in round 1; final worker_result.validation_obligations still required when obligations are listed",
        },
        "discovery_contract": {
            "read_file_budget": {
                "max_requests": max_read_file_requests,
                "used": read_file_requests_used,
                "remaining": read_budget_remaining,
                "status": _read_file_budget_status(read_budget_remaining),
            },
        },
        "tool_loop": {
            "round": tool_round,
            "max_rounds": max_tool_rounds,
            "max_edits": max_tool_rounds,
            "edit_attempts_used": edit_attempts_used,
            "tool_traces": [_compact_tool_trace_payload(trace) for trace in tool_traces],
            "completion_signal": "Return an empty tool_execution_requests list when implementation and validation are complete.",
        },
        "execution_budget": {
            "model_timeout_seconds": model_timeout_seconds,
            "instruction": "Finish from the observed traces. Avoid re-planning unless a trace shows a concrete blocker.",
        },
        "result_expectation": result_expectation,
    }


def _small_task_initial_prompt_payload(
    *,
    task: dict[str, Any],
    parent_task: dict[str, Any] | None,
    context_bundle: dict[str, Any],
    inline_file_context: list[dict[str, Any]],
    tool_round: int | None,
    max_tool_rounds: int | None,
    model_timeout_seconds: float,
) -> dict[str, Any]:
    payload = {
        "prompt_mode": "small_task_initial",
        "instruction": (
            "Execute this compact task through supervised tool requests. Use inline_file_context first. "
            "If the fix is clear, request the edit and validation test in the same response."
        ),
        "task": task,
        "parent_task": parent_task,
        "context_bundle": _compact_small_task_context(context_bundle),
        "inline_file_context": inline_file_context,
        "tool_loop": {
            "round": tool_round,
            "max_rounds": max_tool_rounds,
            "max_edits": max_tool_rounds,
            "edit_attempts_used": 0,
            "tool_traces": [],
            "completion_signal": (
                "After a supervised edit and passing validation, the supervisor can synthesize worker_result; "
                "do not spend a model round only to summarize."
            ),
        },
        "tool_request_contract": {
            "enabled": True,
            "field_name": "tool_execution_requests",
            "allowed_tools": [
                "edit_file",
                "write_file",
                "test_command",
                "read_file",
                "list_files",
                "git_status",
                "code_intelligence_query",
            ],
            "required_shapes": {
                "edit_file": {"path": "relative/path.py", "old": "exact current text", "new": "replacement text"},
                "write_file": {"path": "relative/path.py", "content": "full file content"},
                "test_command": {"command": ["python", "-m", "pytest", "specs"]},
            },
        },
        "test_command_policy": {
            "allowed": "repo-native tests/build/check commands only; no shell or interpreter eval",
            "preferred": task.get("test_expectations", []),
        },
        "validation_obligation_contract": {
            "field_name": "worker_result.validation_obligations",
            "obligations": task.get("validation_obligations", []),
            "rules": [
                "A listed validation obligation is satisfied only by passed verifier evidence.",
                "If validation has not passed, request the verifier command instead of claiming completion.",
            ],
        },
        "public_spec_compatibility_contract": {
            "source": "task acceptance criteria, test expectations, inline file context, and failing test traces",
            "rules": [
                "Treat public names used by specs as mandatory: imported classes/functions, called methods, return shapes, and exception behavior must match exactly.",
                "Treat CLI examples and failing subprocess argv as mandatory command contracts: preserve option names, positional argument order, and output shape exactly.",
                "Do not substitute plausible aliases for spec-visible APIs or flags; add compatibility wrappers if internal names differ.",
                "When a test trace names a missing method, class, module entrypoint, option, or flag, fix that exact public surface before broader refactoring.",
                "When a test trace names an exact specs/ or tests/ file and the expected value is still ambiguous, read that exact test file instead of guessing formatting or aliases.",
            ],
        },
        "result_expectation": (
            "Prefer tool requests over prose. If validation has not passed yet, return tool_execution_requests. "
            "Do not include blocker_report unless the task is actually blocked."
        ),
        "execution_budget": {"model_timeout_seconds": model_timeout_seconds},
    }
    package_layout = _python_package_layout_contract(task)
    if package_layout is not None:
        payload["python_package_layout_contract"] = package_layout
    return payload


def _read_file_budget_status(remaining: int) -> str:
    if remaining <= 0:
        return "exhausted: do not request read_file; use code_intelligence_query or report that decomposition is too broad"
    if remaining <= 1:
        return "critical: avoid additional read_file unless it targets the exact file and lines to edit"
    return "available"


def _compact_tool_trace_payload(trace: ToolTrace) -> dict[str, Any]:
    payload = trace.to_prompt_payload()
    stdout = str(payload.get("stdout") or "")
    stderr = str(payload.get("stderr") or "")
    payload["stdout"] = _compact_stream(stdout, tool_name=trace.tool_name)
    payload["stderr"] = _compact_stream(stderr, tool_name=trace.tool_name)
    if stdout != payload["stdout"] or stderr != payload["stderr"]:
        payload["output_compacted"] = True
        payload["full_output_ref"] = trace.request_id
    return payload


def _compact_stream(value: str, *, tool_name: str) -> str:
    if not value:
        return ""
    if tool_name == "read_file":
        limit = 8000
    elif tool_name == "test_command":
        limit = 2200
    else:
        limit = 1200
    if len(value) <= limit:
        return value
    if tool_name == "test_command":
        failing_lines = [
            line
            for line in value.splitlines()
            if (
                line.startswith("FAILED ")
                or line.startswith("ERROR ")
                or line.startswith("E   ")
                or "AssertionError" in line
                or "AttributeError" in line
                or "TypeError" in line
                or "KeyError" in line
                or "SyntaxError" in line
                or "Failed: DID NOT RAISE" in line
                or "Traceback" in line
            )
        ][:20]
        if failing_lines:
            prefix = "\n".join(failing_lines)
            remaining = max(400, limit - len(prefix) - 80)
            return f"{prefix}\n\n[... compacted ...]\n{value[-remaining:]}"
    head = value[: max(200, limit // 3)]
    tail = value[-max(200, limit - len(head) - 40) :]
    return f"{head}\n[... compacted ...]\n{tail}"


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


def _compact_small_task_context(context_bundle: dict[str, Any]) -> dict[str, Any]:
    return {
        "scope": "small_task_compact",
        "full_context_available_via": "code_intelligence_query",
        "task_id": context_bundle.get("task_id"),
        "project_id": context_bundle.get("project_id"),
        "owned_paths": context_bundle.get("owned_paths", []),
        "starting_points": {
            "primary_paths": _strip_context_reasons(
                context_bundle.get("starting_points", {}).get("primary_paths", [])
                if isinstance(context_bundle.get("starting_points"), dict)
                else []
            )[:4],
            "primary_symbols": _strip_context_reasons(
                context_bundle.get("starting_points", {}).get("primary_symbols", [])
                if isinstance(context_bundle.get("starting_points"), dict)
                else []
            )[:8],
        },
        "selected_paths": context_bundle.get("selected_paths", [])[:6],
        "selected_symbols": _compact_symbols(context_bundle.get("selected_symbols", []))[:10],
    }


def _python_package_layout_contract(task: dict[str, Any]) -> dict[str, Any] | None:
    owned_paths = task.get("owned_paths")
    if not isinstance(owned_paths, list):
        return None
    package_paths = [
        str(path).strip("/")
        for path in owned_paths
        if isinstance(path, str)
        and path.strip("/")
        and "/" not in path.strip("/")
        and not path.strip("/").endswith((".py", ".md", ".txt", ".json", ".toml", ".yaml", ".yml"))
    ]
    if not package_paths:
        return None
    return {
        "package_paths": package_paths,
        "rules": [
            "Put non-trivial domain logic in normal modules such as core.py.",
            "Put CLI entrypoint code for python -m PACKAGE in PACKAGE/__main__.py.",
            "Keep PACKAGE/__init__.py limited to public exports and lightweight metadata.",
        ],
    }


def _strip_context_reasons(items: Any) -> list[Any]:
    if not isinstance(items, list):
        return []
    stripped = []
    for item in items:
        if isinstance(item, dict):
            stripped.append({key: value for key, value in item.items() if key != "reasons"})
        else:
            stripped.append(item)
    return stripped


def _compact_symbols(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        return []
    compacted = []
    for item in items:
        if not isinstance(item, dict):
            continue
        compacted.append(
            {
                key: item.get(key)
                for key in ["path", "qualified_name", "signature", "line_start", "line_end"]
                if item.get(key) is not None
            }
        )
    return compacted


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
    scoped_task["validation_obligations"] = task_validation_obligations(scoped_task)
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
