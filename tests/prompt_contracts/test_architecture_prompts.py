from tests.prompt_contracts.checks import (
    evaluate_architecture_reentry_gate_prompt_file,
    evaluate_architect_prompt_file,
    evaluate_engineering_lead_prompt_file,
    validate_architecture_reentry_gate_output,
    validate_architect_output,
    validate_engineering_lead_output,
)


def test_architect_prompt_contract_is_complete():
    result = evaluate_architect_prompt_file("prompts/software_architect.md")
    assert result.passed, result.missing


def test_engineering_lead_prompt_contract_is_complete():
    result = evaluate_engineering_lead_prompt_file("prompts/engineering_lead.md")
    assert result.passed, result.missing


def test_architecture_reentry_gate_prompt_contract_is_complete():
    result = evaluate_architecture_reentry_gate_prompt_file("prompts/architecture_reentry_gate.md")
    assert result.passed, result.missing


def test_architect_output_schema_accepts_valid_payload():
    payload = {
        "architecture_package": {
            "summary": "Local supervised control plane",
            "stack_direction": "Python CLI",
            "data_model_direction": "SQLite",
            "api_boundaries": ["CLI calls domain modules"],
            "testing_strategy": "pytest domain tests",
            "deployment_assumptions": ["local only"],
            "security_assumptions": ["no secrets in artifacts"],
            "observability_assumptions": ["audit events"],
            "integration_list": ["Codex CLI"],
        },
        "adrs": [
            {
                "title": "Use SQLite",
                "context": "Local state needs durable storage",
                "decision": "Use SQLite",
                "consequences": "Simple persistence with lightweight migrations",
                "alternatives_considered": ["JSON files", "Postgres"],
                "owner": "architect",
                "status": "proposed",
            }
        ],
        "team_boundaries": [
            {
                "name": "Platform",
                "responsibilities": ["Persistence"],
                "owned_paths": ["asec"],
                "interfaces": ["CLI"],
                "dependencies": [],
                "risks": [],
            }
        ],
        "risks": ["schema drift"],
        "approval_readiness": {
            "ready": False,
            "blockers": ["needs engineering lead review"],
            "required_reviews": ["engineering_lead"],
        },
        "next_action": "request_engineering_lead_review",
    }

    result = validate_architect_output(payload)

    assert result.passed, result.missing


def test_architect_output_schema_rejects_missing_adr_quality_fields():
    result = validate_architect_output(
        {
            "architecture_package": {
                "summary": "Local supervised control plane",
                "stack_direction": "Python CLI",
                "data_model_direction": "SQLite",
                "api_boundaries": [],
                "testing_strategy": "pytest",
                "security_assumptions": [],
            },
            "adrs": [{"title": "Use SQLite"}],
            "team_boundaries": [],
            "risks": [],
            "approval_readiness": {"ready": False, "blockers": []},
            "next_action": "request_engineering_lead_review",
        }
    )

    assert not result.passed
    assert "architecture_package.api_boundaries must not be empty" in result.missing
    assert "architecture_package.security_assumptions must not be empty" in result.missing
    assert "adrs[0].alternatives_considered" in result.missing
    assert "approval_readiness.required_reviews" in result.missing


def test_engineering_lead_output_schema_accepts_valid_payload():
    payload = {
        "review": {
            "reviewer_role": "engineering_lead",
            "verdict": "request_changes",
            "findings": ["Testing strategy is too vague"],
            "required_changes": ["Add integration test expectations"],
            "risks": ["weak verification"],
        },
        "architecture_alignment": {
            "aligned": False,
            "concerns": ["missing rollback expectation"],
        },
        "team_boundary_feedback": [
            {
                "name": "Platform",
                "concerns": [],
                "suggested_changes": [],
            }
        ],
        "sprint_planning_readiness": {
            "ready": False,
            "blockers": ["required changes unresolved"],
        },
        "questions_for_pm": ["Is deployment in scope?"],
        "next_action": "operator_architecture_approval",
    }

    result = validate_engineering_lead_output(payload)

    assert result.passed, result.missing


def test_engineering_lead_output_schema_rejects_missing_review_fields():
    result = validate_engineering_lead_output(
        {
            "review": {"reviewer_role": "engineering_lead"},
            "architecture_alignment": {"aligned": False},
            "team_boundary_feedback": [],
            "sprint_planning_readiness": {"ready": False},
            "questions_for_pm": [],
            "next_action": "operator_architecture_approval",
        }
    )

    assert not result.passed
    assert "review.verdict" in result.missing
    assert "review.findings" in result.missing
    assert "architecture_alignment.concerns" in result.missing
    assert "sprint_planning_readiness.blockers" in result.missing


def test_architecture_reentry_gate_output_schema_accepts_valid_decisions():
    for decision in ["rerun_architecture", "operator_decision", "no_rerun"]:
        result = validate_architecture_reentry_gate_output(
            {"decision": decision, "reason": "PM answer was reviewed.", "required_changes": []}
        )
        assert result.passed, result.missing
