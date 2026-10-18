import json
from pathlib import Path

from tests.prompt_contracts.checks import evaluate_worker_prompt_file, validate_worker_output


def test_worker_prompt_static_contract_passes():
    result = evaluate_worker_prompt_file(Path("prompts/general_software_engineer.md"))

    assert result.passed, result.missing


def test_worker_prompt_requires_maintainability_and_readability_review():
    text = Path("prompts/general_software_engineer.md").read_text(encoding="utf-8")

    assert "Maintainability and readability check" in text
    assert "file_placement_rationale" in text
    assert "single_use_helpers_reviewed" in text
    assert "traceability_notes" in text
    assert "Prefer direct, cohesive code over decorative abstractions" in text


def test_worker_prompt_requires_browser_automation_instead_of_ad_hoc_gui_tools():
    text = Path("prompts/general_software_engineer.md").read_text(encoding="utf-8")

    assert "request the supervised `frontend_plan` tool before implementation or browser validation" in text
    assert "`frontend_plan.arguments` must use only this executable schema" in text
    assert '"frontend_plan": {' in text
    assert "request the supervised `browser_automation` tool" in text
    assert "request the supervised `visual_analysis` tool" in text
    assert "request `frontend_plan` first and `visual_analysis` second" in text
    assert "Do not build ad hoc Playwright, Puppeteer, Selenium, screenshot, or pixel-diff scripts" in text
    assert "browser_automation.dependencies" in text
    assert "approved browser automation execution or supplied fixture observations" in text
    assert "`browser_automation.arguments` must use only this executable schema" in text
    assert "`visual_analysis.arguments` must use only this executable schema" in text
    assert "`images`: optional list of visual reference objects" in text
    assert "Do not use `unknown`; when readiness has not been proven, use `not_reported`" in text
    assert "Do not add `purpose`, `goal`, `target`, `checks`, `forbidden_actions`" in text
    assert '"browser_automation": {' in text
    assert '"visual_analysis": {' in text
    assert '"heatmap_image"' in text
    assert '"viewports": [375, 1200]' in text


def test_worker_output_contract_accepts_valid_payload():
    payload = {
        "task_understanding": {
            "goal": "Update worker lifecycle CLI",
            "constraints": ["use supervised tool requests"],
            "expected_result": "reviewable implementation",
            "implicit_requirements": ["preserve audit evidence"],
            "non_goals": ["merge without review"],
            "ambiguities": [],
        },
        "facts_unknowns_assumptions": {
            "facts": ["task has context bundle"],
            "unknowns": [],
            "assumptions": ["existing helpers should be reused"],
        },
        "worker_plan": {
            "summary": "Add bounded CLI wiring",
            "affected_files": ["asec/cli.py"],
            "tool_requests": [{"tool_name": "edit_file"}],
            "risks": ["argument drift"],
            "deferred": ["model-assisted review"],
            "validation_method": ["pytest tests/interfaces/test_worker_cli.py"],
        },
        "execution_notes": ["followed existing parser conventions"],
        "worker_result": {
            "changed_files": ["asec/cli.py"],
            "tool_request_ids": [],
            "tests_run": ["pytest tests/interfaces/test_worker_cli.py"],
            "test_status": "passed",
            "failures": [],
            "acceptance_criteria_coverage": ["commands parse"],
            "notes": "ready for review",
            "unresolved_questions": [],
        },
        "validation": {
            "proven": ["parser accepts command"],
            "tested": ["pytest tests/interfaces/test_worker_cli.py"],
            "uncertain": [],
            "readiness": "partial",
        },
        "what_could_make_this_look_done_while_still_wrong": ["handler not covered by integration tests"],
        "next_action": "submit_for_review",
    }

    result = validate_worker_output(json.dumps(payload))

    assert result.passed, result.missing


def test_worker_output_contract_rejects_missing_reviewable_result_fields():
    result = validate_worker_output(
        {
            "task_understanding": {},
            "facts_unknowns_assumptions": {},
            "worker_plan": {},
            "execution_notes": [],
            "worker_result": {},
            "validation": {},
            "what_could_make_this_look_done_while_still_wrong": [],
            "next_action": "submit_for_review",
        }
    )

    assert not result.passed
    assert "worker_result.changed_files" in result.missing
    assert "worker_result.tool_request_ids" in result.missing
    assert "worker_plan.tool_requests" in result.missing
