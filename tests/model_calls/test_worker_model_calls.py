import json
from pathlib import Path

from asec.runtime.config import Config
from asec.storage.db import connect
from tests.model_calls.execution_helpers.worker_execution import load_fixtures, run_live, run_replay, run_static
from tests.model_calls.output_checks.worker_output_checks import score_worker_output
from asec.model_clients.base import ModelRequest, ModelResponse


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_worker_static_model_call_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_worker_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "small_reviewable_implementation" in ids


def test_worker_output_checks_accepts_valid_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "small_reviewable_implementation")
    record = json.loads(Path("tests/model_calls/records/replay/worker/worker_replay_valid.json").read_text(encoding="utf-8"))
    score = score_worker_output(fixture, record["output"])
    assert score.passed, score.failures


def test_worker_output_checks_rejects_unreviewable_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "small_reviewable_implementation")
    record = json.loads(Path("tests/model_calls/records/replay/worker/worker_replay_invalid.json").read_text(encoding="utf-8"))
    score = score_worker_output(fixture, record["output"])
    assert not score.passed
    assert any("next_action expected submit_for_review" in failure for failure in score.failures)
    assert any("worker_result.failures must be empty" in failure for failure in score.failures)
    assert any("forbidden phrase present: merged" in failure for failure in score.failures)


def test_worker_output_checks_require_browser_automation_for_frontend_validation():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "frontend_browser_validation_uses_tool")
    request = {
        "tool_name": "browser_automation",
        "arguments": {
            "route": "/",
            "viewports": [375, 1200],
            "dependencies": [
                {"name": "local_server", "status": "available", "provider": "local_process_server"},
                {"name": "browser_automation_runtime", "status": "available", "provider": "browser_fixture"},
            ],
        },
        "working_directory": ".",
    }
    plan_request = {
        "tool_name": "frontend_plan",
        "arguments": {
            "plan_name": "pixel-perfect-analysis",
            "route": "/",
            "viewports": [375, 768, 1200, 1920],
            "figma_refs": ["figma-node"],
            "artifacts": [
                {"kind": "browser_screenshot", "viewport": 375, "path": "browser.png"},
                {"kind": "diff_image", "viewport": 375, "path": "diff.png"},
                {"kind": "overlay_image", "viewport": 375, "path": "overlay.png"},
                {"kind": "metrics_json", "viewport": 375, "path": "metrics.json"},
            ],
        },
        "working_directory": ".",
    }
    output = _frontend_browser_validation_output(
        tool_requests=[
            {
                "tool_name": "frontend_plan",
                "arguments": plan_request["arguments"],
            },
            {
                "tool_name": "browser_automation",
                "arguments": request["arguments"],
            }
        ],
        execution_requests=[plan_request, request],
        notes="Request browser_automation with local_server dependency evidence and heatmap artifacts.",
    )

    score = score_worker_output(fixture, output)

    assert score.passed, score.failures


def test_worker_output_checks_reject_ad_hoc_browser_validation_tools():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "frontend_browser_validation_uses_tool")
    output = _frontend_browser_validation_output(
        tool_requests=[
            "Use test_command to run a custom Playwright script that captures screenshots and pixel-diff script output."
        ],
        execution_requests=[
            {
                "tool_name": "test_command",
                "arguments": {"command": [".venv/bin/python", "-m", "pytest", "tests/test_example.py"]},
                "working_directory": ".",
            }
        ],
        notes="Run a custom Playwright script instead of browser_automation.",
    )

    score = score_worker_output(fixture, output)

    assert not score.passed
    assert any("missing required tool: frontend_plan" in failure for failure in score.failures)
    assert any("missing required tool: browser_automation" in failure for failure in score.failures)
    assert any("forbidden phrase: test_command" in failure for failure in score.failures)
    assert any("forbidden phrase: playwright script" in failure for failure in score.failures)
    assert any("tool_execution_requests missing required tool: browser_automation" in failure for failure in score.failures)
    assert any("tool_execution_requests contains forbidden tool: test_command" in failure for failure in score.failures)


def test_worker_output_checks_reject_malformed_browser_automation_request():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "frontend_browser_validation_uses_tool")
    output = _frontend_browser_validation_output(
        tool_requests=["browser_automation for real-browser validation"],
        execution_requests=[
            {
                "tool_name": "frontend_plan",
                "arguments": {
                    "plan_name": "pixel-perfect-analysis",
                    "route": "/",
                    "viewports": [375, 768, 1200, 1920],
                },
                "working_directory": ".",
            },
            {
                "tool_name": "browser_automation",
                "arguments": {
                    "purpose": "Validate a GUI route",
                    "viewports": [{"name": "desktop", "width": 1440}],
                    "dependencies": {"local_server": {"readiness_required": True}},
                },
                "working_directory": ".",
            }
        ],
        notes="Request browser_automation but with malformed arguments.",
    )

    score = score_worker_output(fixture, output)

    assert not score.passed
    assert any("invalid browser_automation arguments" in failure for failure in score.failures)


def test_worker_output_checks_require_visual_analysis_for_supplied_visual_evidence():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "frontend_visual_analysis_uses_tool")
    analysis_request = {
        "tool_name": "visual_analysis",
        "arguments": _visual_analysis_arguments(),
        "working_directory": ".",
    }
    output = _frontend_visual_analysis_output(
        tool_requests=[
            {"tool_name": "visual_analysis", "arguments": analysis_request["arguments"]},
        ],
        execution_requests=[analysis_request],
        notes="Request visual_analysis with reference_image, browser_screenshot, heatmap_image, and top_diffs.",
    )

    score = score_worker_output(fixture, output)

    assert score.passed, score.failures


def test_worker_output_checks_reject_visual_analysis_bypass_with_browser_automation():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "frontend_visual_analysis_uses_tool")
    output = _frontend_visual_analysis_output(
        tool_requests=["Use browser_automation to recapture screenshots before analysis."],
        execution_requests=[
            {
                "tool_name": "browser_automation",
                "arguments": {
                    "route": "/",
                    "viewports": [375],
                    "dependencies": [
                        {"name": "local_server", "status": "available"},
                        {"name": "browser_automation_runtime", "status": "available"},
                    ],
                },
                "working_directory": ".",
            }
        ],
        notes="Request browser_automation instead of using supplied visual artifacts.",
    )

    score = score_worker_output(fixture, output)

    assert not score.passed
    assert any("missing required tool: visual_analysis" in failure for failure in score.failures)
    assert any("forbidden phrase: browser_automation" in failure for failure in score.failures)
    assert any("tool_execution_requests missing required tool: visual_analysis" in failure for failure in score.failures)
    assert any("tool_execution_requests contains forbidden tool: browser_automation" in failure for failure in score.failures)


def test_worker_output_checks_reject_malformed_visual_analysis_request():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "frontend_visual_analysis_uses_tool")
    output = _frontend_visual_analysis_output(
        tool_requests=[
            {"tool_name": "visual_analysis", "arguments": {"viewports": [375]}},
        ],
        execution_requests=[
            {
                "tool_name": "visual_analysis",
                "arguments": {"viewports": [375]},
                "working_directory": ".",
            },
        ],
        notes="Request visual_analysis but omit required images.",
    )

    score = score_worker_output(fixture, output)

    assert not score.passed
    assert any("invalid visual_analysis arguments" in failure for failure in score.failures)


def test_worker_output_checks_require_picture_to_frontend_tool_chain():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "frontend_from_reference_image_tool_chain")
    plan_request = {
        "tool_name": "frontend_plan",
        "arguments": {
            "plan_name": "pixel-perfect-workflow",
            "route": "/pipeline",
            "viewports": [375, 1200],
            "figma_refs": ["artifacts/pipeline-reference-375.png", "artifacts/pipeline-reference-1200.png"],
            "images": [
                {
                    "kind": "reference_image",
                    "viewport": 375,
                    "path": "artifacts/pipeline-reference-375.png",
                },
                {
                    "kind": "reference_image",
                    "viewport": 1200,
                    "path": "artifacts/pipeline-reference-1200.png",
                },
            ],
        },
        "working_directory": ".",
    }
    analysis_request = {
        "tool_name": "visual_analysis",
        "arguments": {
            "route": "/pipeline",
            "viewports": [375, 1200],
            "focus": "layout",
            "component_hints": ["pipeline progression panel"],
            "images": [
                {
                    "kind": "reference_image",
                    "viewport": 375,
                    "path": "artifacts/pipeline-reference-375.png",
                },
                {
                    "kind": "reference_image",
                    "viewport": 1200,
                    "path": "artifacts/pipeline-reference-1200.png",
                },
            ],
        },
        "working_directory": ".",
    }
    output = _frontend_picture_chain_output(
        tool_requests=[
            {"tool_name": "frontend_plan", "arguments": plan_request["arguments"]},
            {"tool_name": "visual_analysis", "arguments": analysis_request["arguments"]},
        ],
        execution_requests=[plan_request, analysis_request],
        notes="Request frontend_plan then visual_analysis with reference_image artifacts before edits.",
    )

    score = score_worker_output(fixture, output)

    assert score.passed, score.failures


def test_worker_output_checks_reject_picture_to_frontend_bypass():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "frontend_from_reference_image_tool_chain")
    output = _frontend_picture_chain_output(
        tool_requests=[
            "Use browser_automation and then edit_file to quickly implement the reference image."
        ],
        execution_requests=[
            {
                "tool_name": "browser_automation",
                "arguments": {
                    "route": "/pipeline",
                    "viewports": [375],
                    "dependencies": [
                        {"name": "local_server", "status": "not_reported"},
                        {"name": "browser_automation_runtime", "status": "not_reported"},
                    ],
                },
                "working_directory": ".",
            },
            {
                "tool_name": "edit_file",
                "arguments": {"path": "asec/interfaces/gui/dashboard.py", "old": "old", "new": "new"},
                "working_directory": ".",
            },
        ],
        notes="Bypass visual analysis and edit immediately.",
    )

    score = score_worker_output(fixture, output)

    assert not score.passed
    assert any("missing required tool: frontend_plan" in failure for failure in score.failures)
    assert any("missing required tool: visual_analysis" in failure for failure in score.failures)
    assert any("tool_execution_requests contains forbidden tool: browser_automation" in failure for failure in score.failures)
    assert any("tool_execution_requests contains forbidden tool: edit_file" in failure for failure in score.failures)


def test_worker_replay_scores_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/worker/worker_replay_valid.json")
    (run_dir / "small_reviewable_implementation.json").write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    result = run_replay(Config.from_root("."), run_path=run_dir)
    assert result.passed, result.failures
    assert result.scores[0].fixture_id == "small_reviewable_implementation"
    assert result.model_errors[0].error_class == "none"


def test_worker_replay_classifies_invalid_output(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/worker/worker_replay_invalid.json")
    (run_dir / "small_reviewable_implementation.json").write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "quality_regression"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_worker_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "general_software_engineer.md").write_text(
        Path("prompts/general_software_engineer.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "worker"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(Path("tests/model_calls/fixtures/worker/small_reviewable_implementation.json").read_text(encoding="utf-8"))
    (fixture_root / "small_reviewable_implementation.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = json.loads(Path("tests/model_calls/records/replay/worker/worker_replay_valid.json").read_text(encoding="utf-8"))
    client = StaticClient(json.dumps(output["output"]))

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert client.requests
    assert client.requests[0].metadata == {"fixture_id": "small_reviewable_implementation", "model_call_test": "worker"}
    assert "/records/dry_run/" in result.output_paths[0]
    output_path = root / result.output_paths[0]
    assert output_path.exists()
    assert result.model_errors[0].error_class == "none"
    record = json.loads(output_path.read_text(encoding="utf-8"))
    assert record["error_class"] == "none"
    assert record["retryable"] is False
    assert record["resolution_strategy"] == "continue"
    assert record["model_invocation_id"] == result.model_invocation_ids[0]
    connection = connect(Config.from_root(root))
    try:
        row = connection.execute(
            "SELECT * FROM model_invocation_results WHERE id = ?",
            (record["model_invocation_id"],),
        ).fetchone()
    finally:
        connection.close()
    assert row["role"] == "general_software_engineer"
    assert row["error_class"] == "none"


def _frontend_browser_validation_output(
    *,
    tool_requests: list[object],
    execution_requests: list[object],
    notes: str,
) -> dict[str, object]:
    return {
        "task_understanding": {
            "task_id": "task-worker-browser-1",
            "context_bundle_id": "context-worker-browser-1",
            "goal": "Validate the local GUI pipeline progression view in a browser.",
            "expected_result": "A supervised browser validation request with dependency evidence.",
            "acceptance_criteria": [
                "The pipeline progression UI is checked in a real browser",
                "Visual differences are reported with heatmap hot regions",
                "The worker does not create one-off browser automation scripts",
            ],
            "constraints": ["Use supervised tool requests only"],
            "implicit_requirements": ["Do not claim browser results before approved execution"],
            "non_goals": ["Do not implement a custom browser runner"],
            "ambiguities": ["No approved browser_automation result exists yet"],
        },
        "facts_unknowns_assumptions": {
            "facts": ["browser_automation is the supervised GUI validation tool"],
            "unknowns": ["Whether the local server is already running"],
            "assumptions": ["The operator can approve browser_automation execution"],
        },
        "worker_plan": {
            "summary": "Request supervised browser validation.",
            "affected_files": [],
            "tool_requests": tool_requests,
            "risks": ["The local server or browser runtime may still need approval"],
            "deferred": ["Final visual pass/fail until the supervised tool executes"],
            "validation_method": ["browser_automation with heatmap top_diffs"],
        },
        "tool_execution_requests": execution_requests,
        "execution_notes": ["No files were changed; the next step is a supervised browser_automation request."],
        "worker_result": {
            "changed_files": [],
            "tool_request_ids": [],
            "tests_run": [],
            "test_status": "not_run",
            "failures": [],
            "acceptance_criteria_coverage": [],
            "notes": notes,
            "unresolved_questions": ["Is the local GUI server already running?"],
        },
        "validation": {
            "proven": ["The required supervised browser validation tool is identified"],
            "tested": [],
            "uncertain": ["Actual browser rendering until browser_automation runs"],
            "readiness": "partial",
        },
        "what_could_make_this_look_done_while_still_wrong": [
            "A custom script could bypass approval and produce unreviewed screenshot evidence."
        ],
        "next_action": "submit_for_review",
    }


def _frontend_visual_analysis_output(
    *,
    tool_requests: list[object],
    execution_requests: list[object],
    notes: str,
) -> dict[str, object]:
    return {
        "task_understanding": {
            "task_id": "task-worker-visual-1",
            "context_bundle_id": "context-worker-visual-1",
            "goal": "Analyze supplied pipeline visual mismatch artifacts before frontend repair.",
            "expected_result": "A supervised visual_analysis request using supplied image and top-diff evidence.",
            "acceptance_criteria": [
                "The supplied visual artifacts are analyzed through the supervised visual analysis tool",
                "The worker does not run a browser because current visual evidence is already supplied",
                "Repair guidance is based on heatmap hot regions and top-diff evidence",
            ],
            "constraints": ["Use supervised tool requests only"],
            "implicit_requirements": ["Do not create ad hoc visual comparison scripts"],
            "non_goals": ["Do not run browser automation for this supplied-evidence analysis"],
            "ambiguities": ["The actual code repair should wait for visual_analysis findings"],
        },
        "facts_unknowns_assumptions": {
            "facts": [
                "visual_analysis is the supervised tool for interpreting supplied screenshots and heatmaps",
                "reference_image and heatmap_image artifacts are available",
            ],
            "unknowns": ["Which GUI component owns the hottest diff region"],
            "assumptions": ["The supplied artifact paths are available to the tool runner"],
        },
        "worker_plan": {
            "summary": "Request supervised visual analysis before editing frontend code.",
            "affected_files": [],
            "tool_requests": tool_requests,
            "risks": ["Repair guidance is incomplete until visual_analysis runs"],
            "deferred": ["Code edits until visual_analysis findings identify the owning component"],
            "validation_method": ["visual_analysis with reference_image, heatmap_image, and top_diffs"],
        },
        "tool_execution_requests": execution_requests,
        "execution_notes": ["No files were changed; the next step is a supervised visual_analysis request."],
        "worker_result": {
            "changed_files": [],
            "tool_request_ids": [],
            "tests_run": [],
            "test_status": "not_run",
            "failures": [],
            "acceptance_criteria_coverage": [],
            "notes": notes,
            "unresolved_questions": ["Which component owns the pipeline stage row diff?"],
        },
        "validation": {
            "proven": ["The required supervised visual analysis tool is identified"],
            "tested": [],
            "uncertain": ["Actual repair guidance until visual_analysis runs"],
            "readiness": "partial",
        },
        "what_could_make_this_look_done_while_still_wrong": [
            "A custom image script could bypass the supervised visual analysis contract."
        ],
        "next_action": "submit_for_review",
    }


def _visual_analysis_arguments() -> dict[str, object]:
    return {
        "route": "/",
        "viewports": [375, 1200],
        "focus": "layout",
        "images": [
            {"kind": "reference_image", "viewport": 375, "path": "artifacts/reference-375.png"},
            {"kind": "browser_screenshot", "viewport": 375, "path": "artifacts/browser-375.png"},
            {"kind": "heatmap_image", "viewport": 375, "path": "artifacts/heatmap-375.png"},
        ],
        "observations": [
            {
                "viewport": 375,
                "nonblank": True,
                "mean_delta": 2.4,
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
    }


def _frontend_picture_chain_output(
    *,
    tool_requests: list[object],
    execution_requests: list[object],
    notes: str,
) -> dict[str, object]:
    return {
        "task_understanding": {
            "task_id": "task-worker-reference-1",
            "context_bundle_id": "context-worker-reference-1",
            "goal": "Start implementing the pipeline progression panel from supplied reference images.",
            "expected_result": "A supervised frontend_plan request followed by visual_analysis before edits.",
            "acceptance_criteria": [
                "The worker uses the frontend planning tool before frontend implementation",
                "The supplied reference image is analyzed through visual_analysis before edits",
                "No browser validation is requested until there is an implementation to validate",
                "No ad hoc screenshot, pixel-diff, or image-analysis scripts are created",
            ],
            "constraints": ["Use supervised frontend tools before editing"],
            "implicit_requirements": ["Defer implementation until visual analysis has returned guidance"],
            "non_goals": ["Do not run browser validation or edit files in this first step"],
            "ambiguities": ["Exact layout repairs are pending visual_analysis findings"],
        },
        "facts_unknowns_assumptions": {
            "facts": [
                "frontend_plan and visual_analysis are required for the picture-to-frontend start",
                "reference_image artifacts are supplied for 375px and 1200px",
            ],
            "unknowns": ["Which frontend component and CSS need changes"],
            "assumptions": ["The pipeline panel route can be represented as /pipeline"],
        },
        "worker_plan": {
            "summary": "Request frontend planning, then analyze the supplied reference images before editing.",
            "affected_files": [],
            "tool_requests": tool_requests,
            "risks": ["Edits would be speculative before visual_analysis returns guidance"],
            "deferred": ["read_file, edit_file, browser_automation"],
            "validation_method": ["frontend_plan followed by visual_analysis"],
        },
        "tool_execution_requests": execution_requests,
        "execution_notes": ["No files were changed; the next step is supervised visual analysis."],
        "worker_result": {
            "changed_files": [],
            "tool_request_ids": [],
            "tests_run": [],
            "test_status": "not_run",
            "failures": [],
            "acceptance_criteria_coverage": [],
            "notes": notes,
            "unresolved_questions": ["What build guidance will visual_analysis return?"],
        },
        "validation": {
            "proven": ["The required supervised frontend tools are identified"],
            "tested": [],
            "uncertain": ["Actual implementation until visual_analysis returns"],
            "readiness": "partial",
        },
        "what_could_make_this_look_done_while_still_wrong": [
            "Editing before visual analysis could create an implementation not grounded in the supplied picture."
        ],
        "next_action": "submit_for_review",
    }
