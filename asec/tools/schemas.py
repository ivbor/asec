from __future__ import annotations

from typing import Any


def validate_tool_arguments(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise ValueError("tool arguments must be an object")
    if tool_name == "dry_run":
        return arguments
    if tool_name == "read_file":
        _require_exact_keys(tool_name, arguments, {"path"})
        _require_text(arguments, "path", allow_empty=False)
        return arguments
    if tool_name == "list_files":
        _require_allowed_keys(tool_name, arguments, {"path"})
        if "path" in arguments:
            _require_text(arguments, "path", allow_empty=False)
        return arguments
    if tool_name == "git_status":
        _require_exact_keys(tool_name, arguments, set())
        return arguments
    if tool_name == "test_command":
        _require_exact_keys(tool_name, arguments, {"command"})
        command = arguments["command"]
        if not isinstance(command, list) or not command:
            raise ValueError("test_command.command must be a non-empty list")
        if not all(isinstance(part, str) and part.strip() for part in command):
            raise ValueError("test_command.command entries must be non-empty strings")
        return arguments
    if tool_name == "write_file":
        _require_exact_keys(tool_name, arguments, {"path", "content"})
        _require_text(arguments, "path", allow_empty=False)
        if not isinstance(arguments["content"], str):
            raise ValueError("write_file.content must be a string")
        return arguments
    if tool_name == "edit_file":
        _require_exact_keys(tool_name, arguments, {"path", "old", "new"})
        _require_text(arguments, "path", allow_empty=False)
        _require_text(arguments, "old", allow_empty=False)
        if not isinstance(arguments["new"], str):
            raise ValueError("edit_file.new must be a string")
        return arguments
    raise ValueError(f"unsupported tool: {tool_name}")


def _require_exact_keys(tool_name: str, arguments: dict[str, Any], expected: set[str]) -> None:
    _require_allowed_keys(tool_name, arguments, expected)
    missing = sorted(expected - set(arguments))
    if missing:
        raise ValueError(f"{tool_name} missing required argument(s): {', '.join(missing)}")


def _require_allowed_keys(tool_name: str, arguments: dict[str, Any], allowed: set[str]) -> None:
    unexpected = sorted(set(arguments) - allowed)
    if unexpected:
        raise ValueError(f"{tool_name} has unsupported argument(s): {', '.join(unexpected)}")


def _require_text(arguments: dict[str, Any], key: str, *, allow_empty: bool) -> str:
    value = arguments.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    if not allow_empty and not value.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return value
