import json

from tests.prompt_contracts.checks import (
    evaluate_engineering_lead_prompt_file,
    validate_engineering_lead_code_audit_output,
)


def test_engineering_lead_prompt_includes_code_audit_contract():
    result = evaluate_engineering_lead_prompt_file("prompts/engineering_lead.md")

    assert result.passed, result.missing


def test_engineering_lead_code_audit_output_accepts_valid_payload():
    payload = {
        "code_audit": {
            "reviewer_role": "engineering_lead",
            "project_id": "project-1",
            "trigger_id": "trigger-1",
            "verdict": "follow_up_recommended",
            "summary": "A small cleanup task should be proposed before phase close.",
            "findings": [
                {
                    "severity": "medium",
                    "category": "maintainability",
                    "path": "asec/workers.py",
                    "summary": "Worker result validation is growing around one function.",
                    "evidence": ["accepted worker run worker-run-1 changed asec/workers.py"],
                    "recommendation": "Create a focused follow-up task for extraction.",
                }
            ],
            "recommendations": ["Create a focused cleanup task before the next phase closes."],
            "follow_up_proposals": [
                {
                    "title": "Review worker result validation split",
                    "goal": "Keep worker validation maintainable",
                    "owned_paths": ["asec/workers.py", "tests/test_workers.py"],
                    "acceptance_criteria": ["validation behavior remains covered"],
                    "test_expectations": ["pytest tests/test_workers.py"],
                }
            ],
        },
        "audit_scope": {
            "changed_files_reviewed": ["asec/workers.py"],
            "worker_run_ids_reviewed": ["worker-run-1"],
            "code_intelligence_refs": ["codebase-map-1:symbol:submit_worker_result"],
            "excluded_paths": [],
        },
        "risk_review": {
            "blocks_new_worker_runs": False,
            "block_reason": "",
            "operator_attention_required": [],
        },
        "next_action": "record_code_audit",
    }

    result = validate_engineering_lead_code_audit_output(json.dumps(payload))

    assert result.passed, result.missing


def test_engineering_lead_code_audit_output_rejects_missing_finding_evidence():
    result = validate_engineering_lead_code_audit_output(
        {
            "code_audit": {
                "reviewer_role": "engineering_lead",
                "project_id": "project-1",
                "trigger_id": "trigger-1",
                "verdict": "findings",
                "summary": "Audit found an issue.",
                "findings": [{"severity": "medium", "summary": "Needs cleanup"}],
                "recommendations": [],
                "follow_up_proposals": [],
            },
            "audit_scope": {
                "changed_files_reviewed": ["asec/workers.py"],
                "worker_run_ids_reviewed": ["worker-run-1"],
            },
            "risk_review": {"blocks_new_worker_runs": False},
            "next_action": "record_code_audit",
        }
    )

    assert not result.passed
    assert "code_audit.findings[0].category" in result.missing
    assert "code_audit.findings[0].evidence" in result.missing
    assert "audit_scope.code_intelligence_refs" in result.missing
    assert "risk_review.operator_attention_required" in result.missing
