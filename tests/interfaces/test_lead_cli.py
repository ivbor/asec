import json

from asec.cli import build_parser
from asec.interfaces.cli.lead import cmd_lead_worker_triage
from asec.worker.models import WorkerResultCreate, WorkerRunCreate
from asec.worker.workers import create_worker_run, submit_worker_result
from tests.review.test_engineering_lead_nodes import blocker_report
from tests.review.test_reconciliation import sprint_plan_for_project
from tests.worker.test_workers import create_ready_task_with_context


def test_lead_worker_triage_cli_is_registered():
    parser = build_parser()
    args = parser.parse_args(
        [
            "debug",
            "lead",
            "worker",
            "triage",
            "--worker-run-id",
            "run-1",
            "--sprint-plan-id",
            "plan-1",
        ]
    )

    assert args.func.__name__ == "cmd_lead_worker_triage"
    assert args.worker_run_id == "run-1"
    assert args.sprint_plan_id == "plan-1"


def test_lead_worker_triage_cli_outputs_recommendation(conn, config, capsys):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            blocker_report=blocker_report(task_id),
        ),
    )
    conn.commit()
    parser = build_parser()
    args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "lead",
            "worker",
            "triage",
            "--worker-run-id",
            run_id,
            "--sprint-plan-id",
            sprint_plan_id,
        ]
    )

    cmd_lead_worker_triage(args)

    output = json.loads(capsys.readouterr().out)
    assert output["worker_run_id"] == run_id
    assert output["recommended_action"] == "create_follow_up_candidate"
    assert output["recommended_operator_decision"] == "request_changes"
    assert output["related_work_packet"]["subject"]["id"] == run_id
