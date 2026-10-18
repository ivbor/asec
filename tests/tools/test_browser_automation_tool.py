from __future__ import annotations

import asyncio
import json
import struct
import zlib

import pytest

from asec.tools.executor import approve_tool_request, create_tool_request, run_tool_request as _run_tool_request
from asec.tools.models import ToolRequestCreate


def run_tool_request(*args, **kwargs):
    return asyncio.run(_run_tool_request(*args, **kwargs))


def test_browser_automation_request_is_available_but_requires_approval(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "browser_automation",
            {"route": "/", "viewports": [375, 1200]},
            ".",
        ),
    )

    row = conn.execute(
        "SELECT status, approval_status, permission_class, tool_name FROM tool_requests WHERE id = ?",
        (request_id,),
    ).fetchone()

    assert dict(row) == {
        "status": "waiting_for_approval",
        "approval_status": "required",
        "permission_class": "browser_automation",
        "tool_name": "browser_automation",
    }
    with pytest.raises(ValueError, match="requires approval before execution"):
        run_tool_request(conn, config, request_id)


def test_browser_automation_scores_good_observations_after_approval(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "browser_automation",
            {
                "route": "/",
                "viewports": [375, 1200],
                "observations": [
                    _observation(375, mean_delta=1.0),
                    _observation(1200, mean_delta=0.8),
                ],
            },
            ".",
        ),
    )
    approve_tool_request(conn, config, request_id, actor="operator")

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)

    assert result.exit_code == 0
    assert result.summary == "browser automation validation passed: quality_score=98"
    assert payload["status"] == "passed"
    assert payload["quality_score"] == 98
    assert payload["dependencies"][0]["name"] == "local_server"
    assert payload["dependencies"][0]["status"] == "inferred"
    assert [item["status"] for item in payload["viewport_results"]] == ["passed", "passed"]


def test_browser_automation_accepts_top_level_image_artifacts(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "browser_automation",
            {
                "route": "/",
                "viewports": [375],
                "observations": [
                    {
                        "viewport": 375,
                        "nonblank": True,
                        "mean_delta": 1.0,
                        "overlap_count": 0,
                        "top_diffs": [],
                        "artifacts": ["metrics_json"],
                    }
                ],
                "images": [
                    {"kind": "browser_screenshot", "viewport": 375, "path": "browser.png"},
                    {"kind": "diff_image", "viewport": 375, "path": "diff.png"},
                    {"kind": "heatmap_image", "viewport": 375, "path": "heatmap.png"},
                    {"kind": "overlay_image", "viewport": 375, "path": "overlay.png"},
                ],
            },
            ".",
        ),
    )
    approve_tool_request(conn, config, request_id, actor="operator")

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)

    assert result.exit_code == 0
    assert payload["images"][2]["kind"] == "heatmap_image"
    assert payload["viewport_results"][0]["missing_artifacts"] == []
    assert payload["viewport_results"][0]["status"] == "passed"


def test_browser_automation_computes_mean_delta_from_png_pairs(conn, config):
    artifact_dir = config.root / "artifacts"
    artifact_dir.mkdir()
    _write_png_rgba(artifact_dir / "reference.png", [(0, 0, 0, 255)])
    _write_png_rgba(artifact_dir / "browser.png", [(255, 255, 255, 255)])

    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "browser_automation",
            {
                "route": "/",
                "viewports": [1],
                "dependencies": [
                    {"name": "local_server", "status": "available", "provider": "fixture"},
                    {"name": "browser_automation_runtime", "status": "available", "provider": "fixture"},
                ],
                "images": [
                    {"kind": "reference_image", "viewport": 1, "path": "artifacts/reference.png"},
                    {"kind": "browser_screenshot", "viewport": 1, "path": "artifacts/browser.png"},
                    {"kind": "diff_image", "viewport": 1, "path": "artifacts/diff.png"},
                    {"kind": "heatmap_image", "viewport": 1, "path": "artifacts/heatmap.png"},
                    {"kind": "overlay_image", "viewport": 1, "path": "artifacts/overlay.png"},
                    {"kind": "metrics_json", "viewport": 1, "path": "artifacts/metrics.json"},
                ],
            },
            ".",
        ),
    )
    approve_tool_request(conn, config, request_id, actor="operator")

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)
    viewport = payload["viewport_results"][0]

    assert result.exit_code == 1
    assert payload["status"] == "failed"
    assert viewport["computed_diff"]["status"] == "computed"
    assert viewport["computed_diff"]["mean_delta"] == 191.25
    assert viewport["computed_diff"]["top_diffs"] == [
        {
            "area_ratio": 1.0,
            "box": {"height": 1, "width": 1, "x": 0, "y": 0},
            "label": "tile_r1_c1",
            "max_delta": None,
            "mean_delta": 191.25,
            "severity": 100.0,
        }
    ]
    assert viewport["mean_delta"] == 191.25
    assert viewport["quality_score"] == 50
    assert viewport["computed_diff"]["artifacts"] == {
        "diff_image": "artifacts/diff.png",
        "heatmap_image": "artifacts/heatmap.png",
        "metrics_json": "artifacts/metrics.json",
        "overlay_image": "artifacts/overlay.png",
    }
    assert _read_png_dimensions(artifact_dir / "diff.png") == (1, 1)
    assert _read_png_dimensions(artifact_dir / "heatmap.png") == (1, 1)
    assert _read_png_dimensions(artifact_dir / "overlay.png") == (1, 1)
    assert json.loads((artifact_dir / "metrics.json").read_text(encoding="utf-8")) == {
        "browser_screenshot": "artifacts/browser.png",
        "height": 1,
        "mean_delta": 191.25,
        "reference_image": "artifacts/reference.png",
        "status": "computed",
        "top_diffs": [
            {
                "area_ratio": 1.0,
                "box": {"height": 1, "width": 1, "x": 0, "y": 0},
                "label": "tile_r1_c1",
                "max_delta": None,
                "mean_delta": 191.25,
                "severity": 100.0,
            }
        ],
        "width": 1,
    }


def test_browser_automation_blocks_when_required_dependency_is_unavailable(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "browser_automation",
            {
                "route": "/",
                "viewports": [375],
                "dependencies": [
                    {
                        "name": "local_server",
                        "status": "unavailable",
                        "details": "server process is not running",
                    },
                    {
                        "name": "browser_automation_runtime",
                        "status": "available",
                        "provider": "playwright",
                    },
                ],
                "observations": [_observation(375, mean_delta=1.0)],
            },
            ".",
        ),
    )
    approve_tool_request(conn, config, request_id, actor="operator")

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)

    assert result.exit_code == 1
    assert payload["status"] == "blocked_dependencies"
    assert payload["dependencies"][0]["name"] == "local_server"
    assert payload["dependencies"][0]["status"] == "unavailable"


def test_browser_automation_accepts_container_runtime_as_local_server_provider(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "browser_automation",
            {
                "route": "/",
                "viewports": [375],
                "dependencies": [
                    {
                        "name": "local_server",
                        "status": "available",
                        "provider": "container_runtime",
                        "details": "docker compose gui profile is serving the route",
                    },
                    {
                        "name": "browser_automation_runtime",
                        "status": "available",
                        "provider": "playwright",
                    },
                    {
                        "name": "container_runtime",
                        "status": "available",
                        "provider": "docker",
                    },
                ],
                "observations": [_observation(375, mean_delta=1.0)],
            },
            ".",
        ),
    )
    approve_tool_request(conn, config, request_id, actor="operator")

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)

    assert result.exit_code == 0
    assert payload["status"] == "passed"
    assert payload["dependencies"][0]["provider"] == "container_runtime"
    assert payload["dependencies"][2]["name"] == "container_runtime"
    assert payload["dependencies"][2]["status"] == "available"


def test_browser_automation_scores_poor_observations_as_failed(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "browser_automation",
            {
                "route": "/",
                "viewports": [375, 1200],
                "observations": [
                    _observation(
                        375,
                        mean_delta=12.0,
                        overlap_count=2,
                        top_diffs=[
                            {
                                "label": "pipeline header",
                                "box": {"x": 12, "y": 20, "width": 300, "height": 80},
                                "mean_delta": 18.0,
                                "max_delta": 72.0,
                                "area_ratio": 0.12,
                                "severity": 88.0,
                            }
                        ],
                    ),
                    {
                        "viewport": 1200,
                        "nonblank": False,
                        "mean_delta": 4.0,
                        "overlap_count": 1,
                        "artifacts": ["browser_screenshot"],
                    },
                ],
            },
            ".",
        ),
    )
    approve_tool_request(conn, config, request_id, actor="operator")

    result = run_tool_request(conn, config, request_id)
    payload = json.loads(result.stdout)

    assert result.exit_code == 1
    assert payload["status"] == "failed"
    assert payload["quality_score"] < 80
    assert payload["viewport_results"][0]["overlap_count"] == 2
    assert payload["viewport_results"][0]["heatmap_score"] == 88
    assert payload["viewport_results"][0]["top_diffs"][0]["label"] == "pipeline header"
    assert payload["viewport_results"][1]["nonblank"] is False
    assert payload["viewport_results"][1]["missing_artifacts"] == [
        "diff_image",
        "heatmap_image",
        "overlay_image",
        "metrics_json",
    ]


def test_browser_automation_rejects_malformed_request_before_persistence(conn, config):
    with pytest.raises(ValueError, match="viewports must be a non-empty list"):
        create_tool_request(
            conn,
            config,
            ToolRequestCreate("tester", "browser_automation", {"route": "/", "viewports": []}, "."),
        )

    assert conn.execute("SELECT COUNT(*) AS count FROM tool_requests").fetchone()["count"] == 0


def test_browser_automation_rejects_image_refs_without_path_or_ref(conn, config):
    with pytest.raises(ValueError, match="must include path or ref"):
        create_tool_request(
            conn,
            config,
            ToolRequestCreate(
                "tester",
                "browser_automation",
                {"route": "/", "viewports": [375], "images": [{"kind": "heatmap_image"}]},
                ".",
            ),
        )

    assert conn.execute("SELECT COUNT(*) AS count FROM tool_requests").fetchone()["count"] == 0


def _observation(
    viewport: int,
    *,
    mean_delta: float,
    overlap_count: int = 0,
    top_diffs: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "viewport": viewport,
        "nonblank": True,
        "mean_delta": mean_delta,
        "overlap_count": overlap_count,
        "top_diffs": top_diffs or [],
        "artifacts": ["browser_screenshot", "diff_image", "heatmap_image", "overlay_image", "metrics_json"],
    }


def _write_png_rgba(path, pixels):
    width = len(pixels)
    height = 1
    raw = bytearray([0])
    for red, green, blue, alpha in pixels:
        raw.extend([red, green, blue, alpha])
    payload = _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    payload += _png_chunk(b"IDAT", zlib.compress(bytes(raw)))
    payload += _png_chunk(b"IEND", b"")
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + payload)


def _read_png_dimensions(path):
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    return struct.unpack(">II", data[16:24])


def _png_chunk(kind, data):
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
