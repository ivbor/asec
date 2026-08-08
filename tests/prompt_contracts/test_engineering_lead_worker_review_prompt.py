import json
from pathlib import Path

from tests.prompt_contracts.checks import (
    evaluate_engineering_lead_prompt_file,
    validate_engineering_lead_worker_review_output,
)


def test_engineering_lead_prompt_includes_worker_review_contract():
    result = evaluate_engineering_lead_prompt_file("prompts/engineering_lead.md")

    assert result.passed, result.missing


def test_engineering_lead_worker_review_includes_maintainability_bar():
    text = Path("prompts/engineering_lead.md").read_text(encoding="utf-8")

    assert "maintainability_readability_review" in text
    assert "file_placement_concerns" in text
    assert "single_use_helper_concerns" in text
    assert "traceability_concerns" in text
    assert "Check maintainability and readability before recommending acceptance" in text


def test_engineering_lead_worker_review_output_accepts_valid_payload():
    payload = {
        "worker_review": {
            "reviewer_role": "engineering_lead",
            "worker_run_id": "worker-run-1",
            "task_id": "task-1",
            "verdict": "request_changes",
            "findings": ["Missing regression evidence"],
            "required_changes": ["Run the task test expectation"],
            "risks": ["operator acceptance would be premature"],
            "follow_up_recommendations": [],
        },
        "implementation_evidence": {
            "changed_files_reviewed": ["asec/workers.py"],
            "tool_request_ids_reviewed": ["tool-request-1"],
            "tests_reviewed": [],
            "missing_evidence": ["pytest tests/test_workers.py"],
        },
        "acceptance_criteria_review": {
            "covered": [],
            "not_covered": ["worker result packages reject missing review evidence"],
            "concerns": ["No test evidence was provided"],
        },
        "maintainability_readability_review": {
            "file_placement_concerns": [],
            "cohesion_concerns": [],
            "abstraction_concerns": [],
            "single_use_helper_concerns": [],
            "traceability_concerns": [],
            "required_changes": [],
        },
        "boundary_review": {
            "owned_paths_respected": True,
            "concerns": [],
        },
        "operator_recommendation": {
            "decision": "request_changes",
            "reason": "The result is not reviewable without test evidence.",
        },
        "next_action": "operator_decision",
    }

    result = validate_engineering_lead_worker_review_output(json.dumps(payload))

    assert result.passed, result.missing


def test_engineering_lead_worker_review_output_rejects_missing_evidence_fields():
    result = validate_engineering_lead_worker_review_output(
        {
            "worker_review": {
                "reviewer_role": "engineering_lead",
                "worker_run_id": "worker-run-1",
                "task_id": "task-1",
                "verdict": "request_changes",
            },
            "implementation_evidence": {
                "changed_files_reviewed": ["asec/workers.py"],
            },
            "acceptance_criteria_review": {},
            "boundary_review": {"owned_paths_respected": True},
            "operator_recommendation": {"decision": "request_changes"},
            "next_action": "operator_decision",
        }
    )

    assert not result.passed
    assert "worker_review.findings" in result.missing
    assert "implementation_evidence.tests_reviewed" in result.missing
    assert "acceptance_criteria_review.not_covered" in result.missing
    assert "maintainability_readability_review" in result.missing
    assert "operator_recommendation.reason" in result.missing
