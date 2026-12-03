"""Adapter from one allowed serial choice to the existing supervised worker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from asec.model_clients.base import ModelClient
from asec.runtime.config import Config
from asec.storage.types import DatabaseConnection
from asec.worker.execution_results import WorkerExecutionResult
from asec.worker.worker_execution import execute_worker_task_async

from .catalogue import CaseSnapshot, Choice


SERIAL_WORKER_SYSTEM_PROMPT = """You execute exactly one bounded serial software-development choice.

Return JSON only. Request supervised tools through `tool_execution_requests`; use
only repository evidence and edit only the task's owned paths. Do not create
tasks, teams, retries, plans, reviews, continuations, or scope changes. Do not
claim verification: the serial runtime runs the declared checks after this
choice. Inspect has already assembled task context: you may directly read an
owned or context-supplied file, rather than rediscovering it. Every request
must use the existing exact envelope: `{"tool_name":"read_file","arguments":{"path":"pkg/file.py"},"working_directory":"."}`.
Never use shorthand fields such as `tool` or `path` at the request top level.
Allowed serial tools are `read_file` with `{path}`, `list_files` with `{path}`,
`edit_file` with `{path,old,new}`, and `write_file` with `{path,content}`.
`read_file` also accepts optional inclusive `start_line` and `end_line`; use
successive focused ranges when a large source or spec is truncated.
Request all required reads or edits in one response when their inputs are
available. Do not request `test_command`; the runtime owns declared checks.
With `verification_failure`, repair only its named test.
When no further tool is needed, return `worker_result` with changed
files, tests_run, test_status, failures, acceptance_criteria_coverage, notes,
and unresolved_questions. Report a concrete external blocker rather than
inventing a workaround."""


@dataclass(frozen=True)
class WorkerChoiceEvidence:
    snapshot: CaseSnapshot
    execution: WorkerExecutionResult


async def execute_worker_choice(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    client: ModelClient,
    choice: Choice,
    contract: dict[str, Any],
    max_tool_rounds: int,
) -> WorkerChoiceEvidence:
    """Run only an allowed implementation/repair choice without lifecycle writes."""
    if choice not in {Choice.IMPLEMENT, Choice.REPAIR}:
        raise ValueError("worker adapter only executes implement or repair choices")
    execution = await execute_worker_task_async(
        conn,
        config,
        task_id=task_id,
        client=client,
        plan=contract,
        actor="decision_graph_worker",
        started_by="decision_graph",
        metadata={"decision_graph": {"choice": choice.value}},
        concurrent_owned_paths=list(contract.get("owned_paths") or []),
        enforce_tool_loop=True,
        max_tool_rounds=max_tool_rounds,
        system_prompt_override=SERIAL_WORKER_SYSTEM_PROMPT,
    )
    return WorkerChoiceEvidence(
        snapshot=CaseSnapshot(
            has_context=True,
            has_writable_scope=bool(contract.get("owned_paths")),
            has_changed_files=bool(execution.changed_files),
        ),
        execution=execution,
    )
