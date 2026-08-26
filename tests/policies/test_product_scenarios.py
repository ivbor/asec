from asec.policies import evaluate_product_scenario, product_mvp_scenarios, run_product_scenarios, scenario_task


def test_product_mvp_scenarios_are_implementation_or_test_work():
    scenarios = product_mvp_scenarios()

    assert [scenario.id for scenario in scenarios] == [
        "refactor_large_module",
        "add_regression_coverage",
        "fix_failing_test",
        "small_feature_slice",
        "bounded_error_handling",
    ]
    assert all(scenario.requires_changed_files for scenario in scenarios)
    assert all(scenario.requires_tests for scenario in scenarios)


def test_scenario_task_carries_structured_product_intent():
    scenario = product_mvp_scenarios()[0]
    task = scenario_task(scenario)

    assert task["metadata"]["product_scenario_id"] == "refactor_large_module"
    assert task["metadata"]["task_intent"]["requires_code_change"] is True
    assert task["metadata"]["task_intent"]["requires_implementation"] is True


def test_product_scenario_requires_observable_code_and_test_evidence():
    scenario = product_mvp_scenarios()[0]

    result = evaluate_product_scenario(
        scenario,
        result={
            "changed_files": [],
            "failures": [],
            "test_status": "passed",
            "tests_run": ["pytest tests/example.py"],
            "acceptance_criteria_coverage": ["claimed covered"],
        },
        node_status="accepted",
    )

    assert result.satisfied is False
    assert result.acceptance.status == "false_success"
    assert result.missing_observables == ["changed_files"]


def test_product_scenario_succeeds_with_changed_files_tests_and_acceptance_evidence():
    scenario = product_mvp_scenarios()[0]

    result = evaluate_product_scenario(
        scenario,
        result={
            "changed_files": ["asec/example.py", "tests/test_example.py"],
            "failures": [],
            "test_status": "passed",
            "tests_run": ["pytest tests/test_example.py"],
            "acceptance_criteria_coverage": ["behavior preserved"],
        },
        node_status="accepted",
    )

    assert result.satisfied is True
    assert result.acceptance.status == "completed"
    assert result.missing_observables == []


def test_product_scenario_runner_reports_catalog_statuses():
    records = {
        scenario.id: {
            "changed_files": [f"pkg/{scenario.id}.py"],
            "failures": [],
            "test_status": "passed",
            "tests_run": [f"pytest tests/{scenario.id}.py"],
            "acceptance_criteria_coverage": ["observable behavior covered"],
        }
        for scenario in product_mvp_scenarios()
    }

    run = run_product_scenarios(records, node_status="accepted")

    assert run.satisfied is True
    assert [result.scenario_id for result in run.results] == [scenario.id for scenario in product_mvp_scenarios()]
    assert all(result.satisfied for result in run.results)


def test_product_scenario_runner_fails_when_one_scenario_lacks_real_changes():
    scenarios = product_mvp_scenarios()
    records = {
        scenario.id: {
            "changed_files": [f"pkg/{scenario.id}.py"],
            "failures": [],
            "test_status": "passed",
            "tests_run": [f"pytest tests/{scenario.id}.py"],
            "acceptance_criteria_coverage": ["observable behavior covered"],
        }
        for scenario in scenarios
    }
    records["small_feature_slice"] = {
        "changed_files": [],
        "failures": [],
        "test_status": "passed",
        "tests_run": ["pytest tests/small_feature_slice.py"],
        "acceptance_criteria_coverage": ["claimed done"],
    }

    run = run_product_scenarios(records, node_status="accepted")

    assert run.satisfied is False
    failed = next(result for result in run.results if result.scenario_id == "small_feature_slice")
    assert failed.acceptance.status == "false_success"
    assert failed.missing_observables == ["changed_files"]
