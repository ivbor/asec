from tests.prompt_contracts.checks import evaluate_pm_prompt_file, validate_pm_output


def test_project_manager_prompt_contract_is_complete():
    result = evaluate_pm_prompt_file("prompts/project_manager.md")
    assert result.passed, result.missing


def test_project_manager_output_schema_accepts_valid_payload():
    payload = {
        "mode": "client_interview",
        "client_response": "I need two clarifications before architecture.",
        "requirements_update": {
            "target_users": ["technical founder"],
            "core_workflows": ["requirements clarification"],
            "data_model_expectations": ["projects", "requirements"],
            "integrations": ["codex cli"],
            "confirmed_requirements": ["supervised approval"],
            "out_of_scope": ["deployment"],
        },
        "questions": ["Who approves requirements?"],
        "assumptions": ["single active project"],
        "open_questions": ["deployment target"],
        "acceptance_criteria": ["requirements gate blocks incomplete specs"],
        "non_functional_requirements": ["auditable"],
        "completeness": {
            "complete": False,
            "missing_fields": ["assumptions"],
            "reason": "Assumptions need explicit approval.",
        },
        "risks": ["architecture may start too early"],
        "next_action": "ask_client",
    }
    result = validate_pm_output(payload)
    assert result.passed, result.missing


def test_project_manager_output_schema_rejects_missing_fields():
    result = validate_pm_output({"mode": "client_interview", "requirements_update": {}})
    assert not result.passed
    assert "client_response" in result.missing
    assert "requirements_update.target_users" in result.missing
    assert "completeness" in result.missing or "completeness must be object" in result.missing

