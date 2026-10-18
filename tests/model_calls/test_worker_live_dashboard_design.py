from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path

import pytest

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.model_clients.base import ModelRequest
from asec.model_clients.codex_cli import CodexCliClient
from asec.runtime.config import Config
from asec.storage.db import connect, init_db
from asec.tools.executor import approve_tool_request, create_tool_request, run_tool_request as _run_tool_request
from asec.tools.models import ToolRequestCreate
from asec.worker.tool_loop import execute_reported_tool_requests


pytestmark = pytest.mark.skipif(
    os.environ.get("ASEC_RUN_LIVE_MODEL_TESTS") != "1",
    reason="set ASEC_RUN_LIVE_MODEL_TESTS=1 to run real Codex CLI worker model calls",
)

SKETCH_PATH = "docs/gui/sketch/sketch.png"
TARGET_HTML = "tests/fixtures/gui/live_model_dashboard.html"
VIEWPORTS = [1912]
REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_ARTIFACT_DIR = REPO_ROOT / "artifacts" / "pixel-perfect-dashboard" / "live-model"
MAX_MEAN_DELTA = 10.0
MIN_QUALITY_SCORE = 80


def run_tool_request(*args, **kwargs):
    return asyncio.run(_run_tool_request(*args, **kwargs))


def test_live_worker_model_designs_dashboard_then_browser_tool_scores_it(tmp_path):
    config = _live_dashboard_config(tmp_path)
    init_db(config)
    conn = connect(config)
    try:
        task_id = _create_ready_task(conn, config)
        client = CodexCliClient(
            model=os.environ.get("ASEC_LIVE_WORKER_MODEL") or os.environ.get("ASEC_CODEX_MODEL"),
            sandbox="workspace-write",
            timeout_seconds=float(os.environ.get("ASEC_LIVE_WORKER_TIMEOUT_SECONDS", "600")),
        )
        max_iterations = int(os.environ.get("ASEC_LIVE_DASHBOARD_ITERATIONS", "3"))
        feedback: dict[str, object] | None = None
        best_payload: dict[str, object] | None = None
        for iteration in range(1, max_iterations + 1):
            response = asyncio.run(
                client.complete(
                    ModelRequest(
                        system_prompt=(config.prompts_dir / "general_software_engineer.md").read_text(encoding="utf-8"),
                        prompt=_design_prompt(task_id, iteration=iteration, feedback=feedback),
                        working_directory=str(config.root),
                        metadata={
                            "fixture_id": "live_dashboard_design",
                            "model_call_test": "worker_live_design",
                            "iteration": str(iteration),
                        },
                        images=_model_image_refs(feedback),
                    )
                )
            )
            print(f"LIVE_ITERATION={iteration}")
            print(f"LIVE_MODEL_DURATION_MS={response.duration_ms}")
            print(f"LIVE_MODEL_MODEL={response.model}")
            print(f"LIVE_ARTIFACT_DIR={LIVE_ARTIFACT_DIR}")
            assert response.exit_code == 0, response.stderr
            output = json.loads(response.content)
            write_request = _single_write_file_request(output)

            request_ids, failures, traces = asyncio.run(
                execute_reported_tool_requests(
                    conn,
                    config,
                    task=get_task(conn, task_id),
                    requests=[write_request],
                    actor="worker",
                )
            )
            assert failures == []
            assert len(request_ids) == 1
            assert traces[0].tool_name == "write_file"
            assert traces[0].status == "succeeded"

            html = (config.root / TARGET_HTML).read_text(encoding="utf-8")
            assert "<img" not in html.lower()
            assert "background-image" not in html.lower()
            assert "data:image" not in html.lower()

            browser_payload = _run_browser_validation(conn, config, task_id, iteration=iteration)
            viewport_metric = browser_payload["viewport_results"][0]
            _save_iteration_html(config, iteration)
            print(f"LIVE_BROWSER_STATUS={browser_payload['status']}")
            print(f"LIVE_BROWSER_QUALITY={browser_payload['quality_score']}")
            print(f"LIVE_VIEWPORT_METRIC={json.dumps(viewport_metric, sort_keys=True)}")
            _assert_browser_artifacts_exist(iteration)
            best_payload = _better_payload(best_payload, browser_payload)
            if _passes_pixel_threshold(browser_payload):
                break
            feedback = _feedback_from_browser_payload(browser_payload, iteration=iteration)
        assert best_payload is not None
        best_metric = best_payload["viewport_results"][0]
        assert best_payload["status"] == "passed"
        assert best_payload["quality_score"] >= MIN_QUALITY_SCORE
        assert best_metric["mean_delta"] <= MAX_MEAN_DELTA
    finally:
        conn.close()


def _live_dashboard_config(root: Path) -> Config:
    (root / "prompts").mkdir()
    (root / "prompts" / "general_software_engineer.md").write_text(
        Path("prompts/general_software_engineer.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (root / "docs/gui/sketch").mkdir(parents=True)
    shutil.copyfile(Path(SKETCH_PATH), root / SKETCH_PATH)
    (root / "tests/fixtures/gui").mkdir(parents=True)
    return Config.from_root(root, database_backend="sqlite")


def _create_ready_task(conn, config) -> str:
    project_id = create_project(conn, config, ProjectCreate("Live Dashboard Design", "Live model proof", "."))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Design dashboard from sketch",
            goal="Use the supplied sketch to author matching HTML/CSS.",
            owner_role="frontend_engineer",
            owned_paths=["tests/fixtures/gui", "artifacts"],
            acceptance_criteria=[
                "The live model returns a supervised write_file request for the dashboard HTML",
                "The generated HTML does not embed the sketch image",
                "browser_automation computes a rendered screenshot diff against the sketch",
            ],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    return task_id


def _design_prompt(task_id: str, *, iteration: int, feedback: dict[str, object] | None) -> str:
    return json.dumps(
        {
            "scenario": "Live model must design the dashboard from a sketch and request a supervised write.",
            "iteration": iteration,
            "inputs": {
                "task": {
                    "id": task_id,
                    "goal": "Create static HTML/CSS matching docs/gui/sketch/sketch.png as closely as possible.",
                    "owned_paths": ["tests/fixtures/gui"],
                    "target_path": TARGET_HTML,
                    "reference_image": SKETCH_PATH,
                    "acceptance_criteria": [
                        "Return one write_file tool_execution_request that writes the target HTML.",
                        "The HTML recreates the dashboard with DOM/CSS instead of embedding the image.",
                        "No <img, background-image, data URI, canvas drawImage, SVG image, or external screenshot asset.",
                    ],
                    "required_capabilities": ["write_file"],
                    "test_expectations": [
                        "browser_automation will render the generated HTML and compare it to the sketch.",
                        f"Passing requires quality_score >= {MIN_QUALITY_SCORE} and mean_delta <= {MAX_MEAN_DELTA}.",
                    ],
                },
                "context_bundle": {
                    "id": "live-dashboard-design-context",
                    "ranked_files": ["docs/gui/sketch/sketch.png", TARGET_HTML],
                    "constraints": [
                        "Use supervised write_file.",
                        "Do not use browser_automation in this response.",
                        "Do not use test_command.",
                        "If this is not the first iteration, inspect the current target HTML and revise it rather than starting from unrelated markup.",
                        "Use the prior browser screenshot, diff, heatmap, overlay, and metrics to correct geometry, spacing, color, and scale.",
                    ],
                    "visual_artifacts": _model_image_refs(feedback),
                },
                "previous_attempt_feedback": feedback,
            },
            "expected_output": "Return only JSON following the worker Output Contract.",
        },
        indent=2,
        sort_keys=True,
    )


def _single_write_file_request(output: dict[str, object]) -> dict[str, object]:
    requests = output.get("tool_execution_requests")
    assert isinstance(requests, list)
    write_requests = [
        request
        for request in requests
        if isinstance(request, dict)
        and request.get("tool_name") == "write_file"
        and isinstance(request.get("arguments"), dict)
        and request["arguments"].get("path") == TARGET_HTML
    ]
    assert len(write_requests) == 1
    return write_requests[0]


def _run_browser_validation(conn, config, task_id: str, *, iteration: int) -> dict[str, object]:
    browser_artifacts = _browser_artifacts(iteration)
    images = [
        {"kind": "html_document", "viewport": 1912, "path": TARGET_HTML},
        {"kind": "reference_image", "viewport": 1912, "path": SKETCH_PATH},
        {"kind": "browser_screenshot", "viewport": 1912, "path": str(browser_artifacts["browser_screenshot"])},
        {"kind": "diff_image", "viewport": 1912, "path": str(browser_artifacts["diff_image"])},
        {"kind": "heatmap_image", "viewport": 1912, "path": str(browser_artifacts["heatmap_image"])},
        {"kind": "overlay_image", "viewport": 1912, "path": str(browser_artifacts["overlay_image"])},
        {"kind": "metrics_json", "viewport": 1912, "path": str(browser_artifacts["metrics_json"])},
    ]
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "live-proof",
            "browser_automation",
            {
                "route": "/dashboard",
                "viewports": VIEWPORTS,
                "dependencies": [
                    {"name": "local_server", "status": "available", "provider": "html_fixture"},
                    {"name": "browser_automation_runtime", "status": "available", "provider": "firefox"},
                ],
                "images": images,
            },
            ".",
            task_id=task_id,
        ),
    )
    approve_tool_request(conn, config, request_id, actor="operator")
    result = run_tool_request(conn, config, request_id, timeout=120)
    payload = json.loads(result.stdout)
    print(f"LIVE_BROWSER_TOOL_EXIT_CODE={result.exit_code}")
    return payload


def _browser_artifacts(iteration: int) -> dict[str, Path]:
    attempt_dir = LIVE_ARTIFACT_DIR / f"attempt-{iteration:02d}"
    return {
        "browser_screenshot": attempt_dir / "browser.png",
        "diff_image": attempt_dir / "diff.png",
        "heatmap_image": attempt_dir / "heatmap.png",
        "overlay_image": attempt_dir / "overlay.png",
        "metrics_json": attempt_dir / "metrics.json",
        "implementation_html": attempt_dir / "implementation.html",
    }


def _assert_browser_artifacts_exist(iteration: int) -> None:
    for path in _browser_artifacts(iteration).values():
        assert path.is_file(), str(path)


def _save_iteration_html(config: Config, iteration: int) -> Path:
    target = _browser_artifacts(iteration)["implementation_html"]
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(config.root / TARGET_HTML, target)
    return target


def _feedback_from_browser_payload(browser_payload: dict[str, object], *, iteration: int) -> dict[str, object]:
    viewport_metric = browser_payload["viewport_results"][0]
    artifacts = _browser_artifacts(iteration)
    return {
        "iteration": iteration,
        "status": browser_payload["status"],
        "quality_score": browser_payload["quality_score"],
        "viewport_metric": viewport_metric,
        "artifact_paths": {kind: str(path) for kind, path in artifacts.items()},
        "instructions": [
            "Compare the browser screenshot and overlay to the reference sketch.",
            "Use the heatmap and diff to identify high-error regions.",
            "Use computed_diff.top_diffs boxes to target the worst page regions first.",
            "Revise the same target HTML using DOM/CSS; do not embed any image artifact.",
            "Prioritize matching the full-page canvas size, panel geometry, text blocks, card positions, and colors.",
        ],
    }


def _model_image_refs(feedback: dict[str, object] | None) -> list[dict[str, object]]:
    refs: list[dict[str, object]] = [{"kind": "reference_image", "path": SKETCH_PATH}]
    if feedback is None:
        return refs
    artifact_paths = feedback.get("artifact_paths")
    if isinstance(artifact_paths, dict):
        refs.extend(
            {"kind": str(kind), "path": str(path)}
            for kind, path in artifact_paths.items()
            if kind
            in {
                "browser_screenshot",
                "diff_image",
                "heatmap_image",
                "overlay_image",
                "metrics_json",
                "implementation_html",
            }
        )
    return refs


def _passes_pixel_threshold(browser_payload: dict[str, object]) -> bool:
    if browser_payload.get("status") != "passed":
        return False
    if int(browser_payload.get("quality_score", 0)) < MIN_QUALITY_SCORE:
        return False
    viewport_metric = browser_payload["viewport_results"][0]
    return float(viewport_metric["mean_delta"]) <= MAX_MEAN_DELTA


def _better_payload(
    current: dict[str, object] | None,
    candidate: dict[str, object],
) -> dict[str, object]:
    if current is None:
        return candidate
    current_metric = current["viewport_results"][0]
    candidate_metric = candidate["viewport_results"][0]
    if float(candidate_metric["mean_delta"]) < float(current_metric["mean_delta"]):
        return candidate
    return current
