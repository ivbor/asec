from __future__ import annotations

from typing import Any


def validate_tool_arguments(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise ValueError("tool arguments must be an object")
    if tool_name == "dry_run":
        return arguments
    if tool_name == "read_file":
        _require_allowed_keys(tool_name, arguments, {"path", "start_line", "end_line"})
        missing = {"path"} - set(arguments)
        if missing:
            raise ValueError(f"read_file missing required argument(s): {', '.join(sorted(missing))}")
        _require_text(arguments, "path", allow_empty=False)
        _require_optional_positive_int(arguments, "start_line")
        _require_optional_positive_int(arguments, "end_line")
        start_line = arguments.get("start_line")
        end_line = arguments.get("end_line")
        if isinstance(start_line, int) and isinstance(end_line, int) and start_line > end_line:
            raise ValueError("read_file.start_line must be less than or equal to end_line")
        return arguments
    if tool_name == "list_files":
        _require_allowed_keys(tool_name, arguments, {"path"})
        if "path" in arguments:
            _require_text(arguments, "path", allow_empty=False)
        return arguments
    if tool_name == "code_intelligence_query":
        _require_allowed_keys(tool_name, arguments, {"kind", "path", "query", "limit"})
        _require_text(arguments, "kind", allow_empty=False)
        kind = arguments["kind"]
        if kind not in {
            "summary",
            "ranked_paths",
            "selected_paths",
            "ranked_symbols",
            "selected_symbols",
            "dependency_edges",
            "unsupported_paths",
        }:
            raise ValueError("code_intelligence_query.kind is unsupported")
        if "path" in arguments:
            _require_text(arguments, "path", allow_empty=False)
        if "query" in arguments:
            _require_text(arguments, "query", allow_empty=False)
        _require_optional_positive_int(arguments, "limit")
        return arguments
    if tool_name == "git_status":
        _require_exact_keys(tool_name, arguments, set())
        return arguments
    if tool_name == "test_command":
        _require_allowed_keys(tool_name, arguments, {"command", "timeout_seconds"})
        missing = {"command"} - set(arguments)
        if missing:
            raise ValueError(f"test_command missing required argument(s): {', '.join(sorted(missing))}")
        command = arguments["command"]
        if not isinstance(command, list) or not command:
            raise ValueError("test_command.command must be a non-empty list")
        if not all(isinstance(part, str) and part.strip() for part in command):
            raise ValueError("test_command.command entries must be non-empty strings")
        _require_optional_positive_int(arguments, "timeout_seconds")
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


def _require_optional_positive_int(arguments: dict[str, Any], key: str) -> None:
    if key not in arguments:
        return
    value = arguments[key]
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{key} must be a positive integer")
