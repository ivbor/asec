from __future__ import annotations

import asyncio
import json

import pytest

from asec.tools.executor import create_tool_request, run_tool_request as _run_tool_request
from asec.tools.models import ToolRequestCreate


def run_tool_request(*args, **kwargs):
    return asyncio.run(_run_tool_request(*args, **kwargs))


def test_visual_analysis_returns_repair_findings(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "visual_analysis",
            {
                "route": "/pipeline",
                "viewports": [375],
                "images": [
                    {"kind": "reference_image", "viewport": 375, "path": "reference.png"},
                    {"kind": "browser_screenshot", "viewport": 375, "path": "browser.png"},
                    {"kind": "heatmap_image", "viewport": 375, "path": "heatmap.png"},
                ],
                "observations": [
                    {
                        "viewport": 375,
                        "nonblank": True,
                        "mean_delta": 2.0,
                        "overlap_count": 0,
                        "top_diffs": [
                            {
                                "label": "pipeline stage row",
                                "box": {"x": 0, "y": 120, "width": 375, "height": 90},
                                "mean_delta": 4.0,
                                "max_delta": 24.0,
                                "area_ratio": 0.08,
                                "severity": 35.0,
                            }
                        ],
                        "artifacts": ["browser_screenshot", "heatmap_image", "metrics_json"],
                    }
                ],
            },
            ".",
        ),
    )

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)

    assert result.exit_code == 0
    assert result.summary == "visual analysis ready: findings=1"
    assert payload["status"] == "ready"
    assert payload["findings"][0]["label"] == "pipeline stage row"
    assert payload["findings"][0]["region"]["y"] == 120
    assert "heatmap_image" in payload["findings"][0]["evidence"]
    assert payload["next_tools"] == ["read_file", "edit_file", "browser_automation"]


def test_visual_analysis_reports_missing_evidence(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "visual_analysis",
            {
                "viewports": [375],
                "images": [{"kind": "reference_image", "viewport": 375, "path": "reference.png"}],
            },
            ".",
        ),
    )

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)

    assert result.exit_code == 1
    assert payload["status"] == "needs_evidence"
    assert payload["missing_evidence"]["375"] == [
        "browser_screenshot",
        "diff_image_or_heatmap_image_or_overlay_image",
    ]


def test_visual_analysis_rejects_missing_images_before_persistence(conn, config):
    with pytest.raises(ValueError, match="visual_analysis.images must be a non-empty list"):
        create_tool_request(
            conn,
            config,
            ToolRequestCreate("tester", "visual_analysis", {"viewports": [375]}, "."),
        )

    assert conn.execute("SELECT COUNT(*) AS count FROM tool_requests").fetchone()["count"] == 0
