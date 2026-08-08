import json
from pathlib import Path

from tests.prompt_contracts.checks import (
    evaluate_engineering_lead_prompt_file,
    validate_engineering_lead_follow_up_output,
)


def test_engineering_lead_prompt_includes_follow_up_contract():
    result = evaluate_engineering_lead_prompt_file("prompts/engineering_lead.md")

    assert result.passed, result.missing


def test_engineering_lead_prompt_includes_task_packaging_review_guidance():
    prompt = Path("prompts/engineering_lead.md").read_text(encoding="utf-8")

    assert "Task Packaging Review Bar" in prompt
    assert "Prefer coherent work packages over chains of tiny serial proposals" in prompt
    assert "Recommend consolidating related draft candidates" in prompt
    assert "When recommending a split, state the split rationale" in prompt
    assert "Do not consolidate tasks that would make parallel dispatch unsafe" in prompt


def test_engineering_lead_follow_up_output_accepts_valid_payload():
    payload = {
        "follow_up_task_proposals": [
            {
                "source_type": "code_audit",
                "source_id": "audit-1",
                "project_id": "project-1",
                "sprint_plan_id": "plan-1",
                "title": "Review worker result validation split",
                "goal": "Keep worker validation maintainable",
                "owner_role": "platform",
                "owned_paths": ["asec/workers.py", "tests/test_workers.py"],
                "acceptance_criteria": ["validation behavior remains covered"],
                "test_expectations": ["pytest tests/test_workers.py"],
                "dependencies": [],
                "required_capabilities": ["pytest"],
                "risk_notes": ["avoid broad refactor"],
                "operator_rationale": "The code audit found maintainability risk backed by code intelligence evidence.",
            }
        ],
        "proposal_review": {
            "ready_for_operator": True,
            "missing_information": [],
            "risks": ["operator should keep this as a draft candidate"],
        },
        "next_action": "operator_review_follow_up_proposals",
    }

    result = validate_engineering_lead_follow_up_output(json.dumps(payload))

    assert result.passed, result.missing


def test_engineering_lead_follow_up_output_rejects_unbounded_proposal():
    result = validate_engineering_lead_follow_up_output(
        {
            "follow_up_task_proposals": [
                {
                    "source_type": "worker_review",
                    "source_id": "review-1",
                    "project_id": "project-1",
                    "sprint_plan_id": "plan-1",
                    "title": "Fix review",
                    "goal": "Address review",
                    "owner_role": "platform",
                    "owned_paths": [],
                    "acceptance_criteria": [],
                    "test_expectations": [],
                }
            ],
            "proposal_review": {
                "ready_for_operator": False,
                "missing_information": ["owned paths", "tests"],
                "risks": [],
            },
            "next_action": "operator_review_follow_up_proposals",
        }
    )

    assert not result.passed
    assert "follow_up_task_proposals[0].owned_paths must not be empty" in result.missing
    assert "follow_up_task_proposals[0].acceptance_criteria must not be empty" in result.missing
    assert "follow_up_task_proposals[0].operator_rationale" in result.missing


def test_engineering_lead_follow_up_output_requires_tests_when_ready():
    result = validate_engineering_lead_follow_up_output(
        {
            "follow_up_task_proposals": [
                {
                    "source_type": "code_audit",
                    "source_id": "audit-1",
                    "project_id": "project-1",
                    "sprint_plan_id": "plan-1",
                    "title": "Review worker result validation split",
                    "goal": "Keep worker validation maintainable",
                    "owner_role": "platform",
                    "owned_paths": ["asec/workers.py"],
                    "acceptance_criteria": ["validation behavior remains covered"],
                    "test_expectations": [],
                    "dependencies": [],
                    "required_capabilities": [],
                    "risk_notes": [],
                    "operator_rationale": "The proposal is ready only if tests are specified.",
                }
            ],
            "proposal_review": {
                "ready_for_operator": True,
                "missing_information": [],
                "risks": [],
            },
            "next_action": "operator_review_follow_up_proposals",
        }
    )

    assert not result.passed
    assert "follow_up_task_proposals[0].test_expectations must not be empty" in result.missing
