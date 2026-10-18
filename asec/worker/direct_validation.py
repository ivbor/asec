"""Deterministic execution for validation-only worker-team tasks."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import shlex
import json
from pathlib import Path
from typing import Any

from asec.control.tasks import get_task
from asec.runtime.config import Config
from asec.storage.db import transaction
from asec.tools.models import ToolRequestCreate
from asec.tools.tool_requests import create_tool_request
from asec.tools.tool_runner import run_tool_request
from asec.worker.execution_results import WorkerExecutionResult
from asec.worker.models import WorkerRunCreate
from asec.worker.subloop_attempts import list_worker_attempts, record_worker_attempt
from asec.worker.subloop_lifecycle import complete_worker_subloop, create_worker_subloop
from asec.worker.subloop_local_review import review_worker_subloop_attempt
from asec.worker.subloop_results import WorkerSubloopAttemptExecutionResult, WorkerSubloopRunResult
from asec.worker.subloop_reviews import attempt_status_from_execution
from asec.worker.worker_execution_storage import submit_execution_result
from asec.worker.workers import create_worker_run
from asec.worker.validation_obligations import evaluate_validation_obligations, task_validation_obligations


def can_execute_direct_parent_validation(team_task: dict[str, Any]) -> bool:
    metadata = team_task.get("metadata")
    return (
        isinstance(metadata, dict)
        and metadata.get("validation_scope") == "parent"
        and metadata.get("verification_only") is True
        and int(metadata.get("estimated_writes") or 0) == 0
        and bool(_test_commands(team_task))
    )


async def run_direct_parent_validation_subloop(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    team_task: dict[str, Any],
    plan: str | dict[str, object] | list[object] | None,
    sprint_plan_id: str | None,
    actor: str,
    started_by: str,
    review_actor: str,
) -> WorkerSubloopRunResult:
    metadata = team_task.get("metadata") if isinstance(team_task.get("metadata"), dict) else {}
    with transaction(conn):
        worker_subloop_id = create_worker_subloop(
            conn,
            config,
            task_id=task_id,
            max_attempts=1,
            started_by=started_by,
            metadata={"mode": "direct_parent_validation", **metadata},
            actor=started_by,
        )
        worker_run_id = create_worker_run(
            conn,
            config,
            WorkerRunCreate(
                task_id=task_id,
                plan=plan,
                started_by=started_by,
                metadata={
                    "mode": "direct_parent_validation",
                    "worker_subloop_id": worker_subloop_id,
                    "worker_team_id": team_task.get("worker_team_id"),
                    "worker_team_task_id": team_task.get("id"),
                    "worker_team_task_metadata": metadata,
                    "validation_scope": "parent",
                },
            ),
            actor=actor,
        )

    tool_request_ids: list[str] = []
    failures: list[str] = []
    failure_records: list[dict[str, Any]] = []
    working_directory = _project_repo_path(conn, task_id=task_id) or str(config.root)
    workspace_config = _workspace_config_for_validation(config, working_directory)
    commands = _direct_parent_validation_commands(conn, task_id=task_id, team_task=team_task)
    for command in commands:
        with transaction(conn):
            request_id = create_tool_request(
                conn,
                config,
                ToolRequestCreate(
                    requesting_agent=f"worker_run:{worker_run_id}",
                    tool_name="test_command",
                    arguments={"command": command},
                    working_directory=working_directory,
                    task_id=task_id,
                ),
                workspace_config=workspace_config,
                actor=actor,
            )
        tool_request_ids.append(request_id)
        result = await run_tool_request(conn, config, request_id, timeout=120)
        if result.exit_code != 0:
            failures.append(_failure_message(request_id, result))
            failure_records.append(
                {
                    "error_class": result.error_class,
                    "source": "test_command",
                    "retryable": True,
                    "operator_action": "request_changes",
                    "tool_request_id": request_id,
                    "exit_code": result.exit_code,
                    "summary": result.summary,
                }
            )

    test_status = "passed" if not failures else "failed"
    tests_run = [_command_text(command) for command in commands]
    obligation_task = {
        "acceptance_criteria": [str(item) for item in team_task.get("acceptance_criteria", [])],
        "test_expectations": tests_run,
    }
    validation_obligations, obligation_failures = evaluate_validation_obligations(
        obligations=task_validation_obligations(obligation_task),
        reported_obligations=[],
        acceptance_coverage=[str(item) for item in team_task.get("acceptance_criteria", [])],
        tests_run=tests_run,
        test_status=test_status,
    )
    failures.extend(obligation_failures)
    with transaction(conn):
        result_ref = submit_execution_result(
            conn,
            config,
            worker_run_id=worker_run_id,
            changed_files=[],
            diff=None,
            tool_request_ids=tool_request_ids,
            tests_run=tests_run,
            test_status=test_status,
            failures=failures,
            failure_records=failure_records,
            acceptance_criteria_coverage=[str(item) for item in team_task.get("acceptance_criteria", [])],
            validation_obligations=validation_obligations,
            deliverables=[
                {
                    "id": "direct-parent-validation",
                    "type": "no_change_decision",
                    "status": "satisfied",
                    "summary": "Executed parent validation without code changes.",
                    "evidence": [
                        {
                            "kind": "test_command",
                            "status": test_status,
                            "commands": tests_run,
                        }
                    ],
                }
            ],
            path_expansion_requests=[],
            notes="Executed validation-only parent checks directly without a worker model call.",
            blocker_report=None,
            structured_report={
                "execution_mode": "direct_parent_validation",
                "commands": tests_run,
            },
            actor=actor,
        )
        execution = WorkerExecutionResult(
            worker_run_id=worker_run_id,
            result_ref=result_ref,
            model_invocation_ids=[],
            changed_files=[],
            out_of_scope_changes=[],
            failures=failures,
            exit_code=0,
            model=None,
        )
        attempt_id = record_worker_attempt(
            conn,
            config,
            worker_subloop_id=worker_subloop_id,
            worker_run_id=worker_run_id,
            status=attempt_status_from_execution(execution),
            metadata={
                **metadata,
                "mode": "direct_parent_validation",
                "result_ref": result_ref,
                "changed_files": [],
                "failure_count": len(failures),
                "failures": failures,
                "model_invocation_ids": [],
                "exit_code": 0,
            },
            actor=started_by,
        )

    review_ids: list[str] = []
    latest_status = attempt_status_from_execution(execution)
    if latest_status in {"submitted", "failed", "blocked"}:
        review_ids.append(
            await review_worker_subloop_attempt(
                conn,
                config,
                attempt_id=attempt_id,
                sprint_plan_id=sprint_plan_id,
                actor=review_actor,
            )
        )
    latest_attempts = list_worker_attempts(conn, worker_subloop_id)
    terminal_status = "blocked"
    if latest_attempts:
        reviewed_status = latest_attempts[-1]["status"]
        if reviewed_status == "succeeded":
            terminal_status = "succeeded"
        elif reviewed_status == "retry_requested":
            terminal_status = "failed"
        elif reviewed_status == "blocked":
            terminal_status = "blocked"
    with transaction(conn):
        complete_worker_subloop(conn, config, worker_subloop_id=worker_subloop_id, status=terminal_status, actor=started_by)
    return WorkerSubloopRunResult(
        worker_subloop_id=worker_subloop_id,
        status=terminal_status,
        attempt_results=[
            WorkerSubloopAttemptExecutionResult(
                worker_subloop_id=worker_subloop_id,
                worker_attempt_id=attempt_id,
                worker_execution=execution,
                attempt_status=latest_status,
            )
        ],
        review_ids=review_ids,
    )


def _direct_parent_validation_commands(
    conn: DatabaseConnection,
    *,
    task_id: str,
    team_task: dict[str, Any],
) -> list[list[str]]:
    task = get_task(conn, task_id)
    parent_commands = _test_commands(task) if task is not None else []
    return parent_commands or _test_commands(team_task)


def _test_commands(subject: Any) -> list[list[str]]:
    expectations = _subject_value(subject, "test_expectations")
    if isinstance(expectations, str):
        try:
            expectations = json.loads(expectations)
        except json.JSONDecodeError:
            expectations = []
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


def _subject_value(subject: Any, key: str) -> Any:
    if isinstance(subject, dict):
        return subject.get(key)
    try:
        return subject[key]
    except (KeyError, TypeError, IndexError):
        return None


def _command_text(command: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)


def _failure_message(request_id: str, result: Any) -> str:
    parts = [
        f"tool request {request_id} failed",
        f"({result.error_class or 'tool_failed'})",
        f"{result.summary}; exit_code={result.exit_code}",
    ]
    stdout = _compact_output(str(result.stdout or ""))
    stderr = _compact_output(str(result.stderr or ""))
    if stdout:
        parts.append(f"stdout={stdout}")
    if stderr:
        parts.append(f"stderr={stderr}")
    return ": ".join(parts[:3]) + ("; " + "; ".join(parts[3:]) if len(parts) > 3 else "")


def _compact_output(value: str, limit: int = 1800) -> str:
    if not value:
        return ""
    if len(value) <= limit:
        return value
    important = [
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
            or "Traceback" in line
        )
    ][:20]
    if important:
        prefix = "\n".join(important)
        tail = value[-max(300, limit - len(prefix) - 80) :]
        return f"{prefix}\n\n[... compacted ...]\n{tail}"
    head = value[: max(200, limit // 3)]
    tail = value[-max(200, limit - len(head) - 40) :]
    return f"{head}\n[... compacted ...]\n{tail}"


def _project_repo_path(conn: DatabaseConnection, *, task_id: str) -> str | None:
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
    try:
        value = row["repo_path"]
    except (KeyError, TypeError, IndexError):
        value = row[0]
    if not isinstance(value, str) or not value.strip():
        return None
    return value


def _workspace_config_for_validation(config: Config, working_directory: str) -> Config | None:
    path = Path(working_directory)
    root = path if path.is_absolute() else config.root / path
    try:
        if root.resolve() == config.root.resolve():
            return None
    except OSError:
        return None
    return Config.from_root(root)
