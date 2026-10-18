from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path

import pytest

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.tools.executor import approve_tool_request, create_tool_request, run_tool_request as _run_tool_request
from asec.tools.models import ToolRequestCreate
from asec.worker.tool_loop import execute_reported_tool_requests


VIEWPORTS = [375, 768, 1200, 1920]
SKETCH_PATH = "docs/gui/sketch/sketch.png"
DASHBOARD_ARTIFACT_PATH = "tests/fixtures/gui/pixel_perfect_dashboard.html"
DASHBOARD_TEMPLATE_PATH = "tests/fixtures/gui/pixel_perfect_dashboard.template.html"
REPO_ROOT = Path(__file__).resolve().parents[2]


def run_tool_request(*args, **kwargs):
    return asyncio.run(_run_tool_request(*args, **kwargs))


def test_pixel_perfect_dashboard_tooling_validates_dashboard_against_sketch(conn, config):
    sketch = REPO_ROOT / SKETCH_PATH
    assert sketch.is_file()
    task_id = _create_ready_dashboard_task(conn, config)
    _prepare_reference_image(config.root, sketch)
    generated_path = _generate_dashboard_with_tool(conn, config, task_id)
    dashboard_html = generated_path.read_text(encoding="utf-8")
    assert "Pixel Perfect Dashboard Fixture" in dashboard_html
    assert "<img" not in dashboard_html
    assert "background-image" not in dashboard_html

    route = "/dashboard"
    images = _pixel_artifacts(SKETCH_PATH)
    dashboard_artifact_ref = {
        "kind": "prepared_dashboard",
        "path": DASHBOARD_ARTIFACT_PATH,
    }
    baseline_metrics = {
        "reference": SKETCH_PATH,
        "implementation_artifact": DASHBOARD_ARTIFACT_PATH,
        "target": "pixel-perfect dashboard",
        "max_mean_delta": 10.0,
        "max_overlap_count": 0,
        "required_viewports": VIEWPORTS,
    }

    plan_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "frontend-worker",
            "frontend_plan",
            {
                "plan_name": "pixel-perfect-workflow",
                "route": route,
                "viewports": VIEWPORTS,
                "figma_refs": ["docs/gui/sketch/sketch.png"],
                "artifacts": [
                    dashboard_artifact_ref,
                    *[
                        artifact
                        for artifact in images
                        if artifact["kind"] in {"browser_screenshot", "diff_image", "heatmap_image", "overlay_image", "metrics_json"}
                    ],
                ],
                "images": images,
            },
            ".",
        ),
    )
    plan_result = run_tool_request(conn, config, plan_id)
    plan_payload = json.loads(plan_result.stdout)

    browser_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "frontend-worker",
            "browser_automation",
            {
                "route": route,
                "viewports": VIEWPORTS,
                "dependencies": [
                    {
                        "name": "local_server",
                        "status": "available",
                        "provider": "dashboard_fixture",
                        "details": f"{DASHBOARD_ARTIFACT_PATH} represents the implemented dashboard route",
                    },
                    {
                        "name": "browser_automation_runtime",
                        "status": "available",
                        "provider": "browser_fixture",
                    },
                ],
                "images": images,
            },
            ".",
        ),
    )
    approve_tool_request(conn, config, browser_id, actor="operator")
    browser_result = run_tool_request(conn, config, browser_id)
    browser_payload = json.loads(browser_result.stdout)
    render_failures = [
        result for result in browser_payload["render_results"].values()
        if result.get("status") != "rendered"
    ]
    if render_failures:
        pytest.skip(f"browser renderer unavailable for html-to-screenshot diff: {render_failures[0]}")
    computed_observations = [
        _visual_observation_from_browser_result(item)
        for item in browser_payload["viewport_results"]
    ]

    validation_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "frontend-worker",
            "frontend_plan",
            {
                "plan_name": "pixel-perfect-validation",
                "route": route,
                "viewports": VIEWPORTS,
                "baseline_metrics": baseline_metrics,
                "artifacts": [
                    dashboard_artifact_ref,
                    *[
                        artifact
                        for artifact in images
                        if artifact["kind"] in {"browser_screenshot", "diff_image", "heatmap_image", "overlay_image", "metrics_json"}
                    ],
                ],
                "images": images,
            },
            ".",
        ),
    )
    validation_result = run_tool_request(conn, config, validation_id)
    validation_payload = json.loads(validation_result.stdout)

    analysis_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "frontend-worker",
            "visual_analysis",
            {
                "route": route,
                "viewports": VIEWPORTS,
                "images": images,
                "observations": computed_observations,
                "baseline_metrics": baseline_metrics,
                "focus": "Confirm the implemented dashboard is pixel-aligned with the supplied sketch.",
                "component_hints": ["dashboard shell", "work queue", "status rail", "validation panel"],
            },
            ".",
        ),
    )
    analysis_result = run_tool_request(conn, config, analysis_id)
    analysis_payload = json.loads(analysis_result.stdout)

    rows = conn.execute(
        "SELECT tool_name, status, approval_status FROM tool_requests ORDER BY created_at, id"
    ).fetchall()

    assert plan_result.exit_code == 0
    assert plan_payload["status"] == "ready"
    assert plan_payload["source"] == "plans/pixel_perfect_workflow.md"
    assert plan_payload["missing_viewports"] == []
    assert plan_payload["route"] == route
    assert "browser_automation" in plan_payload["next_tools"]

    assert browser_result.exit_code == 0
    assert browser_payload["status"] == "passed"
    assert browser_payload["dependencies"][0]["details"] == (
        f"{DASHBOARD_ARTIFACT_PATH} represents the implemented dashboard route"
    )
    assert browser_payload["quality_score"] >= 80
    assert all(item["computed_diff"]["status"] == "computed" for item in browser_payload["viewport_results"])
    assert all(item["computed_diff"]["render_result"]["status"] == "rendered" for item in browser_payload["viewport_results"])
    assert all(0.0 < item["computed_diff"]["mean_delta"] <= baseline_metrics["max_mean_delta"] for item in browser_payload["viewport_results"])
    assert all(0.0 < item["mean_delta"] <= baseline_metrics["max_mean_delta"] for item in browser_payload["viewport_results"])
    assert all(item["overlap_count"] == 0 for item in browser_payload["viewport_results"])
    assert all(not item["missing_artifacts"] for item in browser_payload["viewport_results"])
    for artifact in images:
        if artifact["kind"] in {"browser_screenshot", "diff_image", "heatmap_image", "overlay_image", "metrics_json"}:
            assert (config.root / str(artifact["path"])).is_file()

    assert validation_result.exit_code == 0
    assert validation_payload["status"] == "ready"
    assert validation_payload["source"] == "plans/pixel-perfect-validation.plan.md"
    assert validation_payload["route"] == route

    assert analysis_result.exit_code == 0
    assert analysis_payload["status"] == "ready"
    assert analysis_payload["missing_evidence"] == {}
    assert {item["label"] for item in analysis_payload["findings"]} == {"visual_comparison"}

    assert [row["tool_name"] for row in rows] == [
        "write_file",
        "frontend_plan",
        "browser_automation",
        "frontend_plan",
        "visual_analysis",
    ]
    assert rows[2]["approval_status"] == "approved"
    assert all(row["status"] == "succeeded" for row in rows)


def _create_ready_dashboard_task(conn, config) -> str:
    project_id = create_project(
        conn,
        config,
        ProjectCreate("Pixel Dashboard", "Generate and validate a pixel dashboard fixture", "."),
    )
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Generate pixel-perfect dashboard",
            goal="Generate the dashboard HTML and validate it against the supplied sketch.",
            owner_role="frontend_engineer",
            owned_paths=["tests/fixtures/gui", "artifacts"],
            acceptance_criteria=[
                "The dashboard HTML is generated through the supervised write_file tool",
                "browser_automation renders the generated HTML and computes pixel diff against the sketch",
            ],
            required_capabilities=[],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    return task_id


def _generate_dashboard_with_tool(conn, config, task_id: str) -> Path:
    task = get_task(conn, task_id)
    request_ids, failures, traces = asyncio.run(
        execute_reported_tool_requests(
            conn,
            config,
            task=task,
            requests=[
                {
                    "tool_name": "write_file",
                    "arguments": {
                        "path": DASHBOARD_ARTIFACT_PATH,
                        "content": (REPO_ROOT / DASHBOARD_TEMPLATE_PATH).read_text(encoding="utf-8"),
                    },
                    "working_directory": ".",
                }
            ],
            actor="worker",
        )
    )
    assert failures == []
    assert len(request_ids) == 1
    assert traces[0].tool_name == "write_file"
    assert traces[0].status == "succeeded"
    row = conn.execute(
        "SELECT tool_name, status FROM tool_requests WHERE id = ?",
        (request_ids[0],),
    ).fetchone()
    assert dict(row) == {"tool_name": "write_file", "status": "succeeded"}
    generated_path = config.root / DASHBOARD_ARTIFACT_PATH
    assert generated_path.is_file()
    return generated_path


def _prepare_reference_image(root: Path, source_sketch: Path) -> None:
    reference = root / SKETCH_PATH
    reference.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_sketch, reference)


def _pixel_artifacts(reference_path: str) -> list[dict[str, object]]:
    artifacts: list[dict[str, object]] = []
    for viewport in VIEWPORTS:
        artifacts.extend(
            [
                {
                    "kind": "html_document",
                    "viewport": viewport,
                    "path": DASHBOARD_ARTIFACT_PATH,
                    "description": "prepared dashboard HTML rendered by browser_automation",
                },
                {
                    "kind": "reference_image",
                    "viewport": viewport,
                    "path": reference_path,
                    "description": "dashboard sketch reference",
                },
                {
                    "kind": "browser_screenshot",
                    "viewport": viewport,
                    "path": f"artifacts/dashboard-{viewport}-browser.png",
                },
                {
                    "kind": "diff_image",
                    "viewport": viewport,
                    "path": f"artifacts/dashboard-{viewport}-diff.png",
                },
                {
                    "kind": "heatmap_image",
                    "viewport": viewport,
                    "path": f"artifacts/dashboard-{viewport}-heatmap.png",
                },
                {
                    "kind": "overlay_image",
                    "viewport": viewport,
                    "path": f"artifacts/dashboard-{viewport}-overlay.png",
                },
                {
                    "kind": "metrics_json",
                    "viewport": viewport,
                    "path": f"artifacts/dashboard-{viewport}-metrics.json",
                },
            ]
        )
    return artifacts


def _visual_observation_from_browser_result(result: dict[str, object]) -> dict[str, object]:
    return {
        "viewport": result["viewport"],
        "nonblank": True,
        "mean_delta": result["mean_delta"],
        "overlap_count": 0,
        "top_diffs": [],
        "artifacts": ["browser_screenshot", "diff_image", "heatmap_image", "overlay_image", "metrics_json"],
    }
