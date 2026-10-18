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
    if tool_name == "browser_automation":
        _require_allowed_keys(tool_name, arguments, {"route", "viewports", "observations", "dependencies", "images"})
        _require_text(arguments, "route", allow_empty=False)
        _require_viewports(arguments)
        _require_optional_browser_observations(arguments, "browser_automation")
        _require_optional_browser_dependencies(arguments)
        _require_optional_image_refs(arguments, "browser_automation")
        return arguments
    if tool_name == "frontend_plan":
        _require_allowed_keys(
            tool_name,
            arguments,
            {"plan_name", "route", "viewports", "figma_refs", "artifacts", "images", "baseline_metrics"},
        )
        _require_text(arguments, "plan_name", allow_empty=False)
        if arguments["plan_name"] not in {
            "pixel-perfect-analysis",
            "pixel-perfect-validation",
            "pixel-perfect-workflow",
        }:
            raise ValueError("frontend_plan.plan_name is unsupported")
        if "route" in arguments:
            _require_text(arguments, "route", allow_empty=False)
        if "viewports" in arguments:
            _require_viewports_for_tool(tool_name, arguments)
        _require_optional_string_list(arguments, "figma_refs", "frontend_plan")
        _require_optional_frontend_artifacts(arguments)
        _require_optional_image_refs(arguments, "frontend_plan")
        if "baseline_metrics" in arguments and not isinstance(arguments["baseline_metrics"], dict):
            raise ValueError("frontend_plan.baseline_metrics must be an object")
        return arguments
    if tool_name == "visual_analysis":
        _require_allowed_keys(
            tool_name,
            arguments,
            {
                "route",
                "viewports",
                "images",
                "observations",
                "baseline_metrics",
                "focus",
                "component_hints",
            },
        )
        if "route" in arguments:
            _require_text(arguments, "route", allow_empty=False)
        if "viewports" in arguments:
            _require_viewports_for_tool(tool_name, arguments)
        if "images" not in arguments or not arguments["images"]:
            raise ValueError("visual_analysis.images must be a non-empty list")
        _require_optional_image_refs(arguments, "visual_analysis")
        _require_optional_browser_observations(arguments, "visual_analysis")
        if "baseline_metrics" in arguments and not isinstance(arguments["baseline_metrics"], dict):
            raise ValueError("visual_analysis.baseline_metrics must be an object")
        if "focus" in arguments:
            _require_text(arguments, "focus", allow_empty=False)
        _require_optional_string_list(arguments, "component_hints", "visual_analysis")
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


def _require_viewports(arguments: dict[str, Any]) -> None:
    value = arguments.get("viewports")
    if not isinstance(value, list) or not value:
        raise ValueError("browser_automation.viewports must be a non-empty list")
    if not all(isinstance(item, int) and not isinstance(item, bool) and item > 0 for item in value):
        raise ValueError("browser_automation.viewports entries must be positive integers")


def _require_viewports_for_tool(tool_name: str, arguments: dict[str, Any]) -> None:
    value = arguments.get("viewports")
    if not isinstance(value, list) or not value:
        raise ValueError(f"{tool_name}.viewports must be a non-empty list")
    if not all(isinstance(item, int) and not isinstance(item, bool) and item > 0 for item in value):
        raise ValueError(f"{tool_name}.viewports entries must be positive integers")


def _require_optional_string_list(arguments: dict[str, Any], key: str, prefix: str) -> None:
    if key not in arguments:
        return
    value = arguments[key]
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError(f"{prefix}.{key} must be non-empty strings")


def _require_optional_frontend_artifacts(arguments: dict[str, Any]) -> None:
    if "artifacts" not in arguments:
        return
    artifacts = arguments["artifacts"]
    if not isinstance(artifacts, list):
        raise ValueError("frontend_plan.artifacts must be a list")
    for index, item in enumerate(artifacts):
        prefix = f"frontend_plan.artifacts[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{prefix} must be an object")
        _require_allowed_keys("frontend_plan artifact", item, {"kind", "viewport", "path"})
        _require_text(item, "kind", allow_empty=False)
        if "viewport" in item:
            value = item["viewport"]
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{prefix}.viewport must be a positive integer")
        if "path" in item:
            _require_text(item, "path", allow_empty=False)


def _require_optional_image_refs(arguments: dict[str, Any], prefix: str) -> None:
    if "images" not in arguments:
        return
    images = arguments["images"]
    if not isinstance(images, list):
        raise ValueError(f"{prefix}.images must be a list")
    for index, item in enumerate(images):
        item_prefix = f"{prefix}.images[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{item_prefix} must be an object")
        _require_allowed_keys(f"{prefix} image", item, {"kind", "viewport", "path", "ref", "description"})
        _require_text(item, "kind", allow_empty=False)
        if "viewport" in item:
            value = item["viewport"]
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{item_prefix}.viewport must be a positive integer")
        if "path" in item:
            _require_text(item, "path", allow_empty=False)
        if "ref" in item:
            _require_text(item, "ref", allow_empty=False)
        if "description" in item:
            _require_text(item, "description", allow_empty=True)
        if "path" not in item and "ref" not in item:
            raise ValueError(f"{item_prefix} must include path or ref")


def _require_optional_browser_observations(arguments: dict[str, Any], prefix: str) -> None:
    if "observations" not in arguments:
        return
    observations = arguments["observations"]
    if not isinstance(observations, list):
        raise ValueError(f"{prefix}.observations must be a list")
    for index, item in enumerate(observations):
        if not isinstance(item, dict):
            raise ValueError(f"{prefix}.observations[{index}] must be an object")
        _require_allowed_keys(
            f"{prefix} observation",
            item,
            {"viewport", "nonblank", "mean_delta", "overlap_count", "artifacts", "top_diffs"},
        )
        viewport = item.get("viewport")
        if not isinstance(viewport, int) or isinstance(viewport, bool) or viewport < 1:
            raise ValueError(f"{prefix}.observations[{index}].viewport must be a positive integer")
        if "nonblank" in item and not isinstance(item["nonblank"], bool):
            raise ValueError(f"{prefix}.observations[{index}].nonblank must be boolean")
        mean_delta = item.get("mean_delta")
        if "mean_delta" in item and (
            not isinstance(mean_delta, (int, float)) or isinstance(mean_delta, bool) or mean_delta < 0
        ):
            raise ValueError(f"{prefix}.observations[{index}].mean_delta must be a non-negative number")
        _require_optional_positive_or_zero_int(item, "overlap_count", f"{prefix}.observations[{index}]")
        artifacts = item.get("artifacts")
        if "artifacts" in item and (
            not isinstance(artifacts, list) or not all(isinstance(artifact, str) and artifact.strip() for artifact in artifacts)
        ):
            raise ValueError(f"{prefix}.observations[{index}].artifacts must be non-empty strings")
        _require_optional_top_diffs(item, f"{prefix}.observations[{index}]")


def _require_optional_browser_dependencies(arguments: dict[str, Any]) -> None:
    if "dependencies" not in arguments:
        return
    dependencies = arguments["dependencies"]
    if not isinstance(dependencies, list):
        raise ValueError("browser_automation.dependencies must be a list")
    for index, item in enumerate(dependencies):
        prefix = f"browser_automation.dependencies[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{prefix} must be an object")
        _require_allowed_keys(
            "browser_automation dependency",
            item,
            {"name", "status", "provider", "details"},
        )
        _require_text(item, "name", allow_empty=False)
        _require_text(item, "status", allow_empty=False)
        if item["status"] not in {
            "available",
            "unavailable",
            "not_required",
            "inferred",
            "approval_required",
            "approved",
            "not_reported",
        }:
            raise ValueError(f"{prefix}.status is unsupported")
        if "provider" in item:
            _require_text(item, "provider", allow_empty=False)
        if "details" in item:
            _require_text(item, "details", allow_empty=True)


def _require_optional_positive_or_zero_int(arguments: dict[str, Any], key: str, prefix: str) -> None:
    if key not in arguments:
        return
    value = arguments[key]
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{prefix}.{key} must be a non-negative integer")


def _require_optional_top_diffs(arguments: dict[str, Any], prefix: str) -> None:
    if "top_diffs" not in arguments:
        return
    value = arguments["top_diffs"]
    if not isinstance(value, list):
        raise ValueError(f"{prefix}.top_diffs must be a list")
    for index, item in enumerate(value):
        item_prefix = f"{prefix}.top_diffs[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{item_prefix} must be an object")
        _require_allowed_keys(
            "browser_automation top_diff",
            item,
            {"label", "box", "mean_delta", "max_delta", "area_ratio", "severity"},
        )
        if "label" in item:
            _require_text(item, "label", allow_empty=False)
        box = item.get("box")
        if not isinstance(box, dict):
            raise ValueError(f"{item_prefix}.box must be an object")
        _require_allowed_keys("browser_automation top_diff box", box, {"x", "y", "width", "height"})
        _require_optional_positive_or_zero_int(box, "x", f"{item_prefix}.box")
        _require_optional_positive_or_zero_int(box, "y", f"{item_prefix}.box")
        _require_optional_positive_int(box, "width")
        _require_optional_positive_int(box, "height")
        for key in ("mean_delta", "max_delta", "severity"):
            _require_optional_non_negative_number(item, key, item_prefix)
        _require_optional_ratio(item, "area_ratio", item_prefix)


def _require_optional_non_negative_number(arguments: dict[str, Any], key: str, prefix: str) -> None:
    if key not in arguments:
        return
    value = arguments[key]
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{prefix}.{key} must be a non-negative number")


def _require_optional_ratio(arguments: dict[str, Any], key: str, prefix: str) -> None:
    if key not in arguments:
        return
    value = arguments[key]
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0 or value > 1:
        raise ValueError(f"{prefix}.{key} must be a number between 0 and 1")
