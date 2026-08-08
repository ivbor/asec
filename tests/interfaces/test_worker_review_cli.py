import json

from asec.cli import build_parser
from asec.interfaces.cli.worker_reviews import cmd_worker_review_create, cmd_worker_review_list
from asec.worker.models import WorkerResultCreate, WorkerRunCreate
from asec.worker.workers import create_worker_run, get_worker_run, submit_worker_result
from tests.worker.test_workers import create_ready_task_with_context


def test_worker_review_cli_create_and_list_outputs_review(conn, config, capsys):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(worker_run_id=run_id, test_status="passed"),
    )
    conn.commit()
    run = get_worker_run(conn, run_id)
    assert run["status"] == "submitted_for_review"
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "worker",
            "review",
            "create",
            "--worker-run-id",
            run_id,
            "--verdict",
            "request_changes",
            "--finding",
            "needs focused CLI coverage",
            "--required-change",
            "add worker review regression test",
            "--test-reviewed",
            "pytest tests/interfaces/test_worker_review_cli.py",
            "--architecture-alignment",
            "aligned",
            "--reviewer-role",
            "engineering_lead",
            "--actor",
            "lead",
        ]
    )

    cmd_worker_review_create(create_args)

    review_id = capsys.readouterr().out.strip()
    assert review_id
    list_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "worker",
            "review",
            "list",
            "--worker-run-id",
            run_id,
            "--task-id",
            task_id,
        ]
    )

    cmd_worker_review_list(list_args)

    output = json.loads(capsys.readouterr().out)
    assert [item["review_id"] for item in output] == [review_id]
    assert output[0]["worker_run_id"] == run_id
    assert output[0]["verdict"] == "request_changes"
    assert output[0]["findings"] == ["needs focused CLI coverage"]
    assert output[0]["required_changes"] == ["add worker review regression test"]
    assert output[0]["tests_reviewed"] == ["pytest tests/interfaces/test_worker_review_cli.py"]
    assert output[0]["architecture_alignment"] == "aligned"
    assert output[0]["reviewer_role"] == "engineering_lead"
