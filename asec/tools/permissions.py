from __future__ import annotations

import shlex
from dataclasses import dataclass
from typing import Any

from ..runtime.constants import APPROVAL_REQUIRED, DENIED_BY_DEFAULT


@dataclass(frozen=True)
class PermissionDecision:
    permission_class: str
    approval_required: bool
    denied: bool
    reason: str


DESTRUCTIVE_TOKENS = {
    "rm",
    "rmdir",
    "dd",
    "mkfs",
    "shutdown",
    "reboot",
    "drop",
    "truncate",
    "reset",
}

NETWORK_TOKENS = {"curl", "wget", "ssh", "scp", "rsync", "ping"}
DEPENDENCY_TOKENS = {"pip", "npm", "pnpm", "yarn", "uv", "poetry", "cargo", "go"}
TEST_TOKENS = {"pytest", "unittest", "ruff", "mypy", "npm test", "pnpm test", "yarn test"}


def classify_tool(tool_name: str, arguments: dict[str, Any] | None = None) -> PermissionDecision:
    args = arguments or {}
    command_value = args.get("command", "")
    command = " ".join(str(part) for part in command_value) if isinstance(command_value, list) else str(command_value)
    tokens = _tokens(command)
    permission = _classify(tool_name, command, tokens)
    return PermissionDecision(
        permission_class=permission,
        approval_required=permission in APPROVAL_REQUIRED,
        denied=permission in DENIED_BY_DEFAULT,
        reason=_reason(permission),
    )


def _tokens(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def _classify(tool_name: str, command: str, tokens: list[str]) -> str:
    lowered = [token.lower() for token in tokens]
    if any(token in DESTRUCTIVE_TOKENS for token in lowered):
        return "destructive"
    if lowered[:2] == ["git", "merge"]:
        return "git_merge"
    if lowered[:2] == ["git", "checkout"] and any(token in {"-b", "--branch"} for token in lowered):
        return "git_branching"
    if lowered and lowered[0] in NETWORK_TOKENS:
        return "network_access"
    if lowered and lowered[0] in DEPENDENCY_TOKENS:
        if any(token in {"install", "add", "sync"} for token in lowered[1:]):
            return "dependency_install"
    if "deploy" in lowered:
        return "deployment"
    if "secret" in command.lower() or "token" in command.lower():
        return "credential_access"
    if tool_name in {
        "read_file",
        "list_files",
        "git_status",
        "dry_run",
        "code_intelligence_query",
        "frontend_plan",
        "visual_analysis",
    }:
        return "read_only"
    if tool_name == "browser_automation":
        return "browser_automation"
    if tool_name == "test_command":
        return "test_execution"
    if tool_name in {"write_file", "edit_file"}:
        return "workspace_write"
    if command in TEST_TOKENS or any(command.startswith(prefix) for prefix in TEST_TOKENS):
        return "test_execution"
    return "read_only"


def _reason(permission: str) -> str:
    if permission == "destructive":
        return "destructive actions are denied by default"
    if permission in APPROVAL_REQUIRED:
        return f"{permission} requires approval"
    return f"{permission} is allowed if schema and ownership checks pass"
