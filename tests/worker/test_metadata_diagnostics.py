from asec.worker.metadata_diagnostics import diagnose_worker_metadata_gaps
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_teams import create_worker_team, create_worker_team_tasks
from tests.worker.dispatcher_helpers import create_ready_dispatch_task


def test_diagnose_worker_metadata_gaps_reports_legacy_missing_contract(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Legacy task", acceptance_criteria=["done"])
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Legacy slice",
                goal="Do work.",
                owned_paths=["pkg"],
                acceptance_criteria=["done"],
            )
        ],
    )

    report = diagnose_worker_metadata_gaps(conn)

    assert report["status"] == "needs_repair"
    assert report["missing_validation_contract_count"] == 1
    assert report["missing_validation_contract"][0]["worker_team_task_id"] == task_ids[0]
    assert report["repair_path"]
