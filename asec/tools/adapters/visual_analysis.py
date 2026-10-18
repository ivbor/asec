"""Deterministic visual-analysis contract adapter.

This adapter interprets visual artifact references and browser observations into
repair-oriented findings. Live vision/model analysis can later produce the same
result shape without changing the supervised tool contract.
"""

from __future__ import annotations

import json
from typing import Any

from asec.tools.results import ToolExecutionResult


TARGET_IMAGE_KINDS = ("reference_image",)
CURRENT_IMAGE_KINDS = ("browser_screenshot",)
DIAGNOSTIC_IMAGE_KINDS = ("diff_image", "heatmap_image", "overlay_image")


def execute(args: dict[str, Any]) -> ToolExecutionResult:
    images = _images(args.get("images", []))
    observations = _observations_by_viewport(args.get("observations", []))
    viewports = _viewports(args, images, observations)
    inventory = [_inventory_for_viewport(viewport, images) for viewport in viewports]
    missing_evidence = {
        str(item["viewport"]): item["missing_evidence"]
        for item in inventory
        if item["missing_evidence"]
    }
    findings = _findings(viewports, observations, inventory)
    status = "ready" if findings and not missing_evidence else "needs_evidence"
    payload = {
        "route": args.get("route"),
        "status": status,
        "focus": args.get("focus"),
        "viewports": viewports,
        "image_inventory": inventory,
        "missing_evidence": missing_evidence,
        "findings": findings,
        "repair_hints": _repair_hints(findings),
        "next_tools": ["read_file", "edit_file", "browser_automation"],
    }
    summary = f"visual analysis {status}: findings={len(findings)}"
    return ToolExecutionResult(0 if status == "ready" else 1, json.dumps(payload, sort_keys=True), "", summary, None, 0)


def _images(raw: Any) -> list[dict[str, Any]]:
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _observations_by_viewport(raw: Any) -> dict[int, dict[str, Any]]:
    if not isinstance(raw, list):
        return {}
    observations: dict[int, dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        viewport = item.get("viewport")
        if isinstance(viewport, int) and not isinstance(viewport, bool):
            observations[viewport] = item
    return observations


def _viewports(
    args: dict[str, Any],
    images: list[dict[str, Any]],
    observations: dict[int, dict[str, Any]],
) -> list[int]:
    explicit = args.get("viewports")
    if isinstance(explicit, list) and explicit:
        return [int(item) for item in explicit]
    discovered = {
        item["viewport"]
        for item in images
        if isinstance(item.get("viewport"), int) and not isinstance(item.get("viewport"), bool)
    }
    discovered.update(observations)
    return sorted(discovered) or [0]


def _inventory_for_viewport(viewport: int, images: list[dict[str, Any]]) -> dict[str, Any]:
    matching = [
        item
        for item in images
        if item.get("viewport") in {viewport, None} or (viewport == 0 and "viewport" not in item)
    ]
    kinds = sorted({str(item.get("kind")) for item in matching if isinstance(item.get("kind"), str)})
    missing = []
    if not any(kind in kinds for kind in TARGET_IMAGE_KINDS):
        missing.append("reference_image")
    if not any(kind in kinds for kind in CURRENT_IMAGE_KINDS):
        missing.append("browser_screenshot")
    if not any(kind in kinds for kind in DIAGNOSTIC_IMAGE_KINDS):
        missing.append("diff_image_or_heatmap_image_or_overlay_image")
    return {
        "viewport": viewport,
        "kinds": kinds,
        "image_count": len(matching),
        "missing_evidence": missing,
    }


def _findings(
    viewports: list[int],
    observations: dict[int, dict[str, Any]],
    inventory: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    inventory_by_viewport = {int(item["viewport"]): item for item in inventory}
    findings: list[dict[str, Any]] = []
    for viewport in viewports:
        observation = observations.get(viewport, {})
        top_diffs = _top_diffs(observation.get("top_diffs"))
        for diff in top_diffs[:5]:
            findings.append(_finding_from_diff(viewport, diff, inventory_by_viewport.get(viewport, {})))
        if not top_diffs and not inventory_by_viewport.get(viewport, {}).get("missing_evidence"):
            findings.append(
                {
                    "viewport": viewport,
                    "label": "visual_comparison",
                    "severity": 0,
                    "region": None,
                    "diagnosis": "visual evidence is present but no hot diff regions were reported",
                    "suggested_action": "inspect screenshot, overlay, and heatmap before editing",
                    "evidence": inventory_by_viewport.get(viewport, {}).get("kinds", []),
                }
            )
    return sorted(findings, key=lambda item: item["severity"], reverse=True)


def _top_diffs(raw: Any) -> list[dict[str, Any]]:
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _finding_from_diff(viewport: int, diff: dict[str, Any], inventory: dict[str, Any]) -> dict[str, Any]:
    label = str(diff.get("label") or "unnamed_region")
    severity = _number(diff.get("severity"))
    return {
        "viewport": viewport,
        "label": label,
        "severity": severity,
        "region": diff.get("box") if isinstance(diff.get("box"), dict) else None,
        "diagnosis": f"{label} differs from the reference in a high-priority visual region",
        "suggested_action": "map this region to the owning component and adjust layout, spacing, color, or typography",
        "evidence": inventory.get("kinds", []),
        "metrics": {
            "mean_delta": _number(diff.get("mean_delta")),
            "max_delta": _number(diff.get("max_delta")),
            "area_ratio": _number(diff.get("area_ratio")),
        },
    }


def _repair_hints(findings: list[dict[str, Any]]) -> list[str]:
    if not findings:
        return []
    labels = [str(item["label"]) for item in findings[:3]]
    return [
        "start with the highest severity finding before broad visual cleanup",
        "use region boxes to identify the likely component boundary",
        f"prioritize: {', '.join(labels)}",
    ]


def _number(value: Any) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return 0.0
