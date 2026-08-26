from asec.policies import product_mvp_scenarios, scenario_task
from asec.review.product_validation import collect_product_scenario_run
from asec.worker.models import WorkerResultCreate, WorkerRunCreate
from asec.worker.workers import create_worker_run, submit_worker_result
from tests.worker.test_workers import create_ready_task_with_context


def test_collect_product_scenario_run_reads_persisted_worker_results(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    scenario = product_mvp_scenarios()[0]
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata=scenario_task(scenario)["metadata"]),
        actor="worker",
    )
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            tests_run=["pytest tests/test_module.py"],
            test_status="passed",
            acceptance_criteria_coverage=["module behavior preserved"],
        ),
        actor="worker",
    )

    scenario_run = collect_product_scenario_run(conn, config, project_id=project_id)

    by_id = {result.scenario_id: result for result in scenario_run.results}
    assert scenario_run.satisfied is False
    assert by_id["refactor_large_module"].satisfied is True
    assert by_id["refactor_large_module"].acceptance.status == "completed"
    assert by_id["small_feature_slice"].satisfied is False
    assert by_id["small_feature_slice"].missing_observables == [
        "changed_files",
        "tests_run",
        "acceptance_criteria_coverage",
    ]


def test_collect_product_scenario_run_detects_persisted_false_success(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    scenario = product_mvp_scenarios()[3]
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata=scenario_task(scenario)["metadata"]),
        actor="worker",
    )
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=[],
            tests_run=["pytest tests/test_feature.py"],
            test_status="passed",
            acceptance_criteria_coverage=["claimed feature complete"],
        ),
        actor="worker",
    )
    conn.execute("UPDATE worker_runs SET status = 'accepted' WHERE id = ?", (run_id,))

    scenario_run = collect_product_scenario_run(conn, config, project_id=project_id)

    by_id = {result.scenario_id: result for result in scenario_run.results}
    assert scenario_run.satisfied is False
    assert by_id["small_feature_slice"].satisfied is False
    assert by_id["small_feature_slice"].acceptance.status == "false_success"
    assert by_id["small_feature_slice"].missing_observables == ["changed_files"]
