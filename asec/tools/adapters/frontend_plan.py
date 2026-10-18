"""Frontend plan contract adapter."""

from __future__ import annotations

import json
from typing import Any

from asec.tools.results import ToolExecutionResult


SUPPORTED_VIEWPORTS = (375, 768, 1200, 1920)

PLAN_CONTRACTS: dict[str, dict[str, Any]] = {
    "pixel-perfect-analysis": {
        "source": "plans/pixel-perfect-analysis.plan.md",
        "phase": "analysis",
        "required_inputs": ["route", "viewports", "figma_refs", "artifacts"],
        "required_artifacts": ["browser_screenshot", "diff_image", "overlay_image", "metrics_json"],
        "outputs": ["baseline_metrics", "mismatch_table", "ownership_map", "iteration_handoff"],
        "next_tools": ["read_file", "browser_automation", "visual_analysis"],
    },
    "pixel-perfect-validation": {
        "source": "plans/pixel-perfect-validation.plan.md",
        "phase": "validation",
        "required_inputs": ["route", "viewports", "baseline_metrics", "artifacts"],
        "required_artifacts": ["browser_screenshot", "diff_image", "overlay_image", "metrics_json"],
        "outputs": ["viewport_comparison", "regression_decision", "remaining_gaps"],
        "next_tools": ["browser_automation", "visual_analysis"],
    },
    "pixel-perfect-workflow": {
        "source": "plans/pixel_perfect_workflow.md",
        "phase": "workflow",
        "required_inputs": ["route", "viewports", "figma_refs", "artifacts"],
        "required_artifacts": ["browser_screenshot", "diff_image", "overlay_image", "metrics_json"],
        "outputs": ["approved_iteration_plan", "breakpoint_safety", "validation_steps"],
        "next_tools": ["frontend_plan", "browser_automation", "visual_analysis"],
    },
}


def execute(args: dict[str, Any]) -> ToolExecutionResult:
    plan_name = str(args["plan_name"])
    contract = PLAN_CONTRACTS[plan_name]
    provided = _provided_inputs(args)
    missing_inputs = [name for name in contract["required_inputs"] if name not in provided]
    artifact_refs = _artifact_refs(args.get("artifacts", []), args.get("images", []))
    missing_artifacts = _missing_artifacts(artifact_refs, contract["required_artifacts"])
    missing_viewports = [viewport for viewport in SUPPORTED_VIEWPORTS if viewport not in set(args.get("viewports", []))]
    status = "ready" if not missing_inputs and not missing_artifacts and not missing_viewports else "needs_inputs"
    payload = {
        "plan_name": plan_name,
        "source": contract["source"],
        "phase": contract["phase"],
        "status": status,
        "route": args.get("route"),
        "viewports": args.get("viewports", []),
        "supported_viewports": list(SUPPORTED_VIEWPORTS),
        "images": args.get("images", []),
        "required_inputs": contract["required_inputs"],
        "missing_inputs": missing_inputs,
        "required_artifacts": contract["required_artifacts"],
        "missing_artifacts": missing_artifacts,
        "missing_viewports": missing_viewports,
        "outputs": contract["outputs"],
        "next_tools": contract["next_tools"],
    }
    summary = f"frontend plan {plan_name} {status}"
    return ToolExecutionResult(0 if status == "ready" else 1, json.dumps(payload, sort_keys=True), "", summary, None, 0)


def _provided_inputs(args: dict[str, Any]) -> set[str]:
    provided = set()
    for key in ("route", "viewports", "figma_refs", "artifacts", "baseline_metrics"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            provided.add(key)
        elif isinstance(value, list) and value:
            provided.add(key)
        elif isinstance(value, dict) and value:
            provided.add(key)
    if isinstance(args.get("images"), list) and args["images"]:
        provided.add("artifacts")
    return provided


def _missing_artifacts(raw: Any, required: list[str]) -> list[str]:
    if not isinstance(raw, list):
        return list(required)
    artifact_names = {str(item.get("kind")) for item in raw if isinstance(item, dict)}
    return [name for name in required if name not in artifact_names]


def _artifact_refs(artifacts: Any, images: Any) -> list[Any]:
    refs: list[Any] = []
    if isinstance(artifacts, list):
        refs.extend(artifacts)
    if isinstance(images, list):
        refs.extend(images)
    return refs
