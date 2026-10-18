from __future__ import annotations

import asyncio
import json

import pytest

from asec.tools.executor import create_tool_request, run_tool_request as _run_tool_request
from asec.tools.models import ToolRequestCreate


def run_tool_request(*args, **kwargs):
    return asyncio.run(_run_tool_request(*args, **kwargs))


def test_frontend_plan_returns_ready_contract_for_pixel_analysis(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "frontend_plan",
            {
                "plan_name": "pixel-perfect-analysis",
                "route": "/pipeline",
                "viewports": [375, 768, 1200, 1920],
                "figma_refs": ["figma-node-1"],
                "artifacts": [
                    {"kind": "browser_screenshot", "viewport": 375, "path": "browser.png"},
                    {"kind": "diff_image", "viewport": 375, "path": "diff.png"},
                    {"kind": "overlay_image", "viewport": 375, "path": "overlay.png"},
                    {"kind": "metrics_json", "viewport": 375, "path": "metrics.json"},
                ],
            },
            ".",
        ),
    )

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)

    assert result.exit_code == 0
    assert payload["plan_name"] == "pixel-perfect-analysis"
    assert payload["source"] == "plans/pixel-perfect-analysis.plan.md"
    assert payload["status"] == "ready"
    assert payload["missing_inputs"] == []
    assert payload["missing_artifacts"] == []
    assert payload["missing_viewports"] == []
    assert "browser_automation" in payload["next_tools"]


def test_frontend_plan_reports_missing_inputs(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "frontend_plan",
            {"plan_name": "pixel-perfect-validation", "route": "/pipeline", "viewports": [375]},
            ".",
        ),
    )

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)

    assert result.exit_code == 1
    assert payload["status"] == "needs_inputs"
    assert payload["missing_inputs"] == ["baseline_metrics", "artifacts"]
    assert payload["missing_artifacts"] == ["browser_screenshot", "diff_image", "overlay_image", "metrics_json"]
    assert payload["missing_viewports"] == [768, 1200, 1920]


def test_frontend_plan_accepts_image_artifact_refs(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "frontend_plan",
            {
                "plan_name": "pixel-perfect-analysis",
                "route": "/pipeline",
                "viewports": [375, 768, 1200, 1920],
                "figma_refs": ["figma-node-1"],
                "artifacts": [{"kind": "metrics_json", "viewport": 375, "path": "metrics.json"}],
                "images": [
                    {"kind": "browser_screenshot", "viewport": 375, "path": "browser.png"},
                    {"kind": "diff_image", "viewport": 375, "path": "diff.png"},
                    {"kind": "overlay_image", "viewport": 375, "path": "overlay.png"},
                ],
            },
            ".",
        ),
    )

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)

    assert result.exit_code == 0
    assert payload["status"] == "ready"
    assert payload["images"][1]["kind"] == "diff_image"
    assert payload["missing_artifacts"] == []


def test_frontend_plan_rejects_unknown_plan_before_persistence(conn, config):
    with pytest.raises(ValueError, match="plan_name is unsupported"):
        create_tool_request(
            conn,
            config,
            ToolRequestCreate("tester", "frontend_plan", {"plan_name": "invented-plan"}, "."),
        )

    assert conn.execute("SELECT COUNT(*) AS count FROM tool_requests").fetchone()["count"] == 0


def test_frontend_plan_rejects_image_refs_without_path_or_ref(conn, config):
    with pytest.raises(ValueError, match="must include path or ref"):
        create_tool_request(
            conn,
            config,
            ToolRequestCreate(
                "tester",
                "frontend_plan",
                {
                    "plan_name": "pixel-perfect-analysis",
                    "images": [{"kind": "reference_image", "viewport": 375}],
                },
                ".",
            ),
        )

    assert conn.execute("SELECT COUNT(*) AS count FROM tool_requests").fetchone()["count"] == 0
