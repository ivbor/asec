"""Operator-reviewed extensions for supervised test-command execution."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from asec.control.approvals import create_approval
from asec.control.models import ApprovalCreate
from asec.control.storage.repositories.projects import get_project
from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.policies import command_allowlist_policy_outcome
from asec.runtime.config import Config
from asec.tools.storage.repositories import allowlist as allowlist_repo


def command_key(command: list[str]) -> str:
    return json.dumps([str(part) for part in command], separators=(",", ":"))


def normalize_command_paths(
    command: list[str],
    *,
    repo_root: Path,
    working_directory: Path,
) -> list[str]:
    """Canonicalize executable-owned repository paths without widening commands."""
    normalized = [str(part) for part in command]
    if not normalized:
        return normalized
    executable = Path(normalized[0]).name
    path_indexes: list[int] = []
    if executable.startswith("python") and len(normalized) > 1 and not normalized[1].startswith("-"):
        path_indexes.append(1)
    if executable == "npm":
        for index, part in enumerate(normalized[:-1]):
            if part == "--prefix":
                path_indexes.append(index + 1)
    repo_root = repo_root.resolve()
    working_directory = working_directory.resolve()
    for index in path_indexes:
        candidate = Path(normalized[index])
        absolute = candidate if candidate.is_absolute() else working_directory / candidate
        try:
            normalized[index] = absolute.resolve().relative_to(repo_root).as_posix()
        except ValueError:
            continue
    return normalized


def is_test_command_allowed(
    conn: DatabaseConnection,
    *,
    command: list[str],
    project_id: str | None,
    task_id: str | None,
    working_directory: Path | None = None,
) -> bool:
    if test_command_policy_denial_reason(command) is not None:
        return False
    if _is_builtin_test_command(command):
        return True
    canonical_command = _canonical_command(
        conn,
        command,
        project_id=project_id,
        working_directory=working_directory,
    )
    return allowlist_repo.get_approved_test_command_allowlist_entry(
        conn,
        command_key=command_key(canonical_command),
        project_id=project_id,
        task_id=task_id,
    ) is not None


def _canonical_command(
    conn: DatabaseConnection,
    command: list[str],
    *,
    project_id: str | None,
    working_directory: Path | None,
) -> list[str]:
    if project_id is None or working_directory is None:
        return [str(part) for part in command]
    project = get_project(conn, project_id)
    if project is None:
        return [str(part) for part in command]
    return normalize_command_paths(
        command,
        repo_root=Path(project["repo_path"]),
        working_directory=working_directory,
    )


def is_test_command_permanently_denied(command: list[str]) -> bool:
    return test_command_policy_denial_reason(command) is not None


def test_command_permanent_denial_reason(command: list[str]) -> str | None:
    return test_command_policy_denial_reason(command)


def test_command_policy_denial_reason(command: list[str]) -> str | None:
    if _is_interpreter_eval_command(command):
        return "arbitrary interpreter evaluation commands are forbidden and cannot be allowlisted"
    if _is_shell_eval_command(command):
        return "arbitrary shell evaluation commands are forbidden and cannot be allowlisted"
    if not _is_builtin_test_command(command) and not _is_allowlistable_exact_command(command):
        return "test_command must be an exact recognized test, build, check, or program-start command"
    return None


def ensure_test_command_allowlist_request(
    conn: DatabaseConnection,
    config: Config,
    *,
    command: list[str],
    project_id: str | None,
    task_id: str | None,
    tool_request_id: str | None,
    requested_by: str,
    reason: str,
    working_directory: Path | None = None,
) -> str:
    denial_reason = test_command_policy_denial_reason(command)
    if denial_reason is not None:
        raise ValueError(denial_reason)
    canonical_command = _canonical_command(
        conn,
        command,
        project_id=project_id,
        working_directory=working_directory,
    )
    key = command_key(canonical_command)
    existing = allowlist_repo.get_open_test_command_allowlist_request(
        conn,
        command_key=key,
        project_id=project_id,
        task_id=task_id,
    )
    if existing is not None:
        return str(existing["id"])
    request_id = str(uuid.uuid4())
    allowlist_repo.insert_test_command_allowlist_request(
        conn,
        request_id=request_id,
        project_id=project_id,
        task_id=task_id,
        tool_request_id=tool_request_id,
        command_json=json.dumps(canonical_command),
        command_key=key,
        status="requested",
        reason=reason,
        requested_by=requested_by,
        requested_at=now(),
        metadata_json=json.dumps({"source": "tool_policy_blocker"}, sort_keys=True),
    )
    policy_outcome = command_allowlist_policy_outcome(status="requested", reason=reason)
    record_event(
        conn,
        config,
        actor=requested_by,
        event_type="test_command_allowlist.requested",
        target_type="test_command_allowlist_request",
        target_id=request_id,
        metadata={
            "project_id": project_id,
            "task_id": task_id,
            "tool_request_id": tool_request_id,
            "command": canonical_command,
            "reason": reason,
            "policy_outcome": policy_outcome.to_dict(),
        },
    )
    return request_id


def approve_test_command_allowlist_request(
    conn: DatabaseConnection,
    config: Config,
    request_id: str,
    *,
    actor: str = "operator",
) -> str:
    row = _request(conn, request_id)
    command = json.loads(row["command"])
    denial_reason = test_command_policy_denial_reason(command)
    if denial_reason is not None:
        raise ValueError(denial_reason)
    approval_id = create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="test_command_allowlist_request",
            target_id=request_id,
            project_id=row["project_id"],
            task_id=row["task_id"],
            decision="approved",
            actor=actor,
            reason=f"approved test_command allowlist extension for {row['command']}",
            metadata={"command": command, "command_key": row["command_key"]},
        ),
    )
    allowlist_repo.review_test_command_allowlist_request(
        conn,
        request_id=request_id,
        status="approved",
        reviewed_by=actor,
        reviewed_at=now(),
        approval_id=approval_id,
    )
    policy_outcome = command_allowlist_policy_outcome(
        status="approved",
        reason=f"approved test_command allowlist extension for {row['command']}",
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="test_command_allowlist.approved",
        target_type="test_command_allowlist_request",
        target_id=request_id,
        metadata={"approval_id": approval_id, "command": command, "policy_outcome": policy_outcome.to_dict()},
    )
    return approval_id


def reject_test_command_allowlist_request(
    conn: DatabaseConnection,
    config: Config,
    request_id: str,
    *,
    actor: str = "operator",
) -> None:
    row = _request(conn, request_id)
    allowlist_repo.review_test_command_allowlist_request(
        conn,
        request_id=request_id,
        status="rejected",
        reviewed_by=actor,
        reviewed_at=now(),
        approval_id=None,
    )
    policy_outcome = command_allowlist_policy_outcome(
        status="rejected",
        reason=f"rejected test_command allowlist extension for {row['command']}",
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="test_command_allowlist.rejected",
        target_type="test_command_allowlist_request",
        target_id=request_id,
        metadata={"command": json.loads(row["command"]), "policy_outcome": policy_outcome.to_dict()},
    )


def list_test_command_allowlist_requests(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [("project_id", project_id), ("task_id", task_id), ("status", status)]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    return [_request_dict(row) for row in allowlist_repo.list_test_command_allowlist_requests(conn, clauses=clauses, params=params)]


def _request(conn: DatabaseConnection, request_id: str) -> sqlite3.Row:
    row = allowlist_repo.get_test_command_allowlist_request(conn, request_id)
    if row is None:
        raise ValueError(f"test command allowlist request not found: {request_id}")
    if row["status"] != "requested":
        raise ValueError(f"test command allowlist request is already {row['status']}")
    return row


def _request_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        key: json.loads(row[key]) if key in {"command", "metadata"} else row[key]
        for key in row.keys()
    }


def _is_builtin_test_command(command: list[str]) -> bool:
    if not command:
        return False
    executable = Path(command[0]).name
    if executable in {"npm", "pnpm", "yarn"}:
        return _is_builtin_node_project_validation_command(command)
    if executable == "node":
        return _is_node_test_command(command)
    if executable == "pytest":
        return True
    if executable.startswith("python"):
        return (len(command) >= 3 and command[1:3] == ["-m", "pytest"]) or _is_json_validation_command(command)
    return False


def _is_interpreter_eval_command(command: list[str]) -> bool:
    if len(command) < 2:
        return False
    executable = Path(command[0]).name
    eval_flags_by_executable = {
        "node": {"-e", "--eval"},
        "perl": {"-e"},
        "php": {"-r"},
        "ruby": {"-e"},
    }
    if executable.startswith("python") and command[1] == "-c":
        return True
    return command[1] in eval_flags_by_executable.get(executable, set())


def _is_shell_eval_command(command: list[str]) -> bool:
    if len(command) < 2:
        return False
    executable = Path(command[0]).name
    return executable in {"bash", "sh", "zsh", "fish", "dash"} and command[1] in {"-c", "-lc"}


def _is_allowlistable_exact_command(command: list[str]) -> bool:
    if not command:
        return False
    executable = Path(command[0]).name
    if executable in {"npm", "pnpm", "yarn"}:
        return _is_node_project_lifecycle_command(command)
    if executable == "node":
        return _is_node_test_command(command)
    if executable.startswith("python"):
        return _is_python_project_command(command)
    if executable in {"go", "cargo", "mvn", "gradle", "gradlew"}:
        return _is_compiled_project_command(command)
    return False


def _is_node_project_lifecycle_command(command: list[str]) -> bool:
    if len(command) < 2:
        return False
    if len(command) >= 4 and command[1] == "--prefix":
        prefix = command[2]
        if not _is_safe_relative_directory(prefix):
            return False
        return _is_node_project_lifecycle_command([command[0], *command[3:]])
    if command[1] in {"test", "start"}:
        return _has_only_safe_extra_args(command[2:])
    if len(command) >= 3 and command[1] == "run" and command[2] in {"test", "build", "check", "lint", "start", "dev"}:
        return _has_only_safe_extra_args(command[3:])
    return False


def _is_builtin_node_project_validation_command(command: list[str]) -> bool:
    if len(command) < 2:
        return False
    if len(command) >= 4 and command[1] == "--prefix":
        prefix = command[2]
        if not _is_safe_relative_directory(prefix):
            return False
        return _is_builtin_node_project_validation_command([command[0], *command[3:]])
    if command[1] == "test":
        return _has_only_safe_extra_args(command[2:])
    if len(command) >= 3 and command[1] == "run" and (
        command[2] in {"test", "build", "check", "lint"} or command[2].startswith("gate:")
    ):
        return _has_only_safe_extra_args(command[3:])
    return False


def _is_node_test_command(command: list[str]) -> bool:
    if len(command) < 2:
        return False
    if command[1] != "--test":
        return False
    return _has_only_safe_extra_args(command[2:])


def _is_python_project_command(command: list[str]) -> bool:
    if len(command) >= 3 and command[1:3] in (["-m", "pytest"], ["-m", "unittest"], ["-m", "compileall"]):
        return _has_only_safe_extra_args(command[3:])
    if len(command) >= 3 and _is_safe_relative_path(command[1], suffix=".py"):
        script_name = Path(command[1]).name
        if script_name in {"manage.py", "app.py", "main.py"} and command[2] in {"check", "test", "runserver"}:
            return _has_only_safe_extra_args(command[3:])
    return False


def _is_compiled_project_command(command: list[str]) -> bool:
    if len(command) < 2:
        return False
    executable = Path(command[0]).name
    allowed_subcommands = {
        "go": {"test", "build"},
        "cargo": {"test", "build", "check", "run"},
        "mvn": {"test", "verify"},
        "gradle": {"test", "check", "build", "bootRun"},
        "gradlew": {"test", "check", "build", "bootRun"},
    }
    return command[1] in allowed_subcommands.get(executable, set()) and _has_only_safe_extra_args(command[2:])


def _has_only_safe_extra_args(args: list[str]) -> bool:
    forbidden = {";", "&&", "||", "|", "`", "$(", ">", "<"}
    return all(not any(fragment in arg for fragment in forbidden) for arg in args)


def _is_json_validation_command(command: list[str]) -> bool:
    if len(command) != 4 or command[1:3] != ["-m", "json.tool"]:
        return False
    return _is_safe_relative_path(command[3], suffix=".json")


def _is_safe_relative_path(path: str, *, suffix: str) -> bool:
    candidate = Path(path)
    return not candidate.is_absolute() and ".." not in candidate.parts and path.endswith(suffix)


def _is_safe_relative_directory(path: str) -> bool:
    candidate = Path(path)
    return bool(path) and not candidate.is_absolute() and ".." not in candidate.parts
