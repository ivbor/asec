from __future__ import annotations

import json
import shlex
import sqlite3
from pathlib import Path
from typing import Any

from asec.storage.types import DatabaseConnection

from asec.control.tasks import get_task
from asec.runtime.config import Config
from asec.tools.models import ToolRequestCreate
from asec.tools.tool_requests import create_tool_request
from asec.tools.tool_runner import run_tool_request


async def try_reconcile_parent_validation(
    conn: DatabaseConnection,
    config: Config,
    *,
    review: dict[str, Any],
    actor: str,
) -> dict[str, Any]:
    task_id = str(review["task_id"])
    task = get_task(conn, task_id)
    if task is None:
        return {
            "attempted": False,
            "passed": False,
            "summary": f"parent task not found: {task_id}",
            "commands": [],
            "tool_request_ids": [],
            "failures": [f"parent task not found: {task_id}"],
            "failure_records": [],
        }
    if str(task["status"]) not in {"ready", "running", "needs_review"}:
        return {
            "attempted": False,
            "passed": False,
            "summary": f"parent task status {task['status']} is not active for validation reconciliation",
            "commands": [],
            "tool_request_ids": [],
            "failures": [],
            "failure_records": [],
        }
    commands = _task_test_commands(task)
    if not commands:
        return {
            "attempted": False,
            "passed": False,
            "summary": "parent task has no declared test expectations to reconcile",
            "commands": [],
            "tool_request_ids": [],
            "failures": [],
            "failure_records": [],
        }
    working_directory = _task_repo_path(conn, task_id=task_id) or str(config.root)
    workspace_config = _workspace_config_for_validation(config, working_directory)
    request_ids: list[str] = []
    failures: list[str] = []
    failure_records: list[dict[str, Any]] = []
    for command in commands:
        request_id = create_tool_request(
            conn,
            config,
            ToolRequestCreate(
                requesting_agent=f"parent_validation:{task_id}",
                tool_name="test_command",
                arguments={"command": command},
                working_directory=working_directory,
                task_id=task_id,
            ),
            workspace_config=workspace_config,
            actor=actor,
        )
        request_ids.append(request_id)
        result = await run_tool_request(conn, config, request_id, timeout=120, workspace_config=workspace_config)
        if result.exit_code != 0:
            failures.append(f"{_command_text(command)} failed: {result.summary}")
            failure_records.append(
                {
                    "command": _command_text(command),
                    "tool_request_id": request_id,
                    "exit_code": result.exit_code,
                    "error_class": result.error_class,
                    "summary": result.summary,
                }
            )
            break
    passed = not failures
    if passed and not retry_review_can_be_superseded_by_parent_validation(review):
        failures.append("parent validation passed, but retry blockers are not stale validation-only blockers")
        failure_records.append(
            {
                "command": None,
                "tool_request_id": None,
                "exit_code": None,
                "error_class": "non_validation_retry_blocker",
                "summary": "parent validation cannot supersede worker result-contract or implementation blockers",
            }
        )
        passed = False
    return {
        "attempted": True,
        "passed": passed,
        "summary": (
            "parent task declared validation passed; retry recommendation is stale"
            if passed
            else "parent task declared validation still fails; retry recommendation remains active"
        ),
        "commands": [_command_text(command) for command in commands],
        "tool_request_ids": request_ids,
        "failures": failures,
        "failure_records": failure_records,
    }


def retry_review_can_be_superseded_by_parent_validation(review: dict[str, Any]) -> bool:
    retry_ids = {str(task_id) for task_id in review.get("retry_internal_task_ids", [])}
    if not retry_ids:
        return False
    retry_policies = review.get("retry_policies")
    if isinstance(retry_policies, dict):
        for task_id in retry_ids:
            policy = retry_policies.get(task_id)
            if not isinstance(policy, dict):
                continue
            policy_markers = {
                str(policy.get("blocker_type") or "").strip(),
                str(policy.get("mode") or "").strip(),
                str(policy.get("owner") or "").strip(),
            }
            if policy_markers & {
                "implementation_repair",
                "result_contract",
                "tool_policy",
                "tool_contract",
            }:
                return False
    retry_tasks = [
        task
        for task in review.get("internal_tasks", [])
        if isinstance(task, dict) and str(task.get("id")) in retry_ids
    ]
    if not retry_tasks:
        return False
    return all(_retry_task_blocker_is_validation_only(task) for task in retry_tasks)


def _retry_task_blocker_is_validation_only(task: dict[str, Any]) -> bool:
    blocker = " ".join(str(task.get("blocker") or "").lower().split())
    if not blocker:
        return False
    hard_blocker_markers = [
        "result_contract_error",
        "missing_tool",
        "implementation",
        "deliverable",
        "max_tool_rounds",
        "tool loop",
        "tool round",
        "tool execution is unavailable",
        "could not start",
        "contract",
    ]
    if any(marker in blocker for marker in hard_blocker_markers):
        return False
    validation_markers = ["validation", "test", "gate", "check"]
    return any(marker in blocker for marker in validation_markers)


def _task_test_commands(task: Any) -> list[list[str]]:
    try:
        expectations = json.loads(task["test_expectations"] or "[]")
    except (KeyError, TypeError, json.JSONDecodeError):
        return []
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


def _command_text(command: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)


def _task_repo_path(conn: DatabaseConnection, *, task_id: str) -> str | None:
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
    value = row["repo_path"] if isinstance(row, sqlite3.Row) else row[0]
    if not isinstance(value, str) or not value.strip():
        return None
    return str(Path(value))


def _workspace_config_for_validation(config: Config, working_directory: str) -> Config | None:
    path = Path(working_directory)
    root = path if path.is_absolute() else config.root / path
    try:
        if root.resolve() == config.root.resolve():
            return None
    except OSError:
        return None
    return Config.from_root(root)
