import asyncio
import json

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.monitoring.artifacts import read_artifact
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_dispatcher import dispatch_parallel_workers_async
from asec.worker.worker_teams import create_worker_team, create_worker_team_tasks
from asec.worker.workers import get_worker_run
from tests.worker.dispatcher_fakes import NoCallTeamLeadClient, NoCallWorkerClient
from tests.worker.dispatcher_helpers import copy_worker_prompt


def dispatch_parallel_workers(*args, **kwargs):
    return asyncio.run(dispatch_parallel_workers_async(*args, **kwargs))


def test_dispatch_parallel_workers_runs_parent_validation_without_worker_model(conn, config):
    copy_worker_prompt(config)
    (config.root / "pkg").mkdir(parents=True, exist_ok=True)
    (config.root / "pkg" / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    specs = config.root / "specs"
    specs.mkdir(parents=True, exist_ok=True)
    (specs / "test_parent_validation.py").write_text(
        "from pkg.module import VALUE\n\n"
        "def test_value():\n"
        "    assert VALUE == 1\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Validation Project", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Validate parent behavior",
            goal="Run parent validation after implementation slices.",
            owner_role="platform",
            owned_paths=["pkg", "specs"],
            acceptance_criteria=["parent behavior works"],
            test_expectations=["python -m pytest specs"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    team_id = create_worker_team(conn, config, task_id=task_id)
    create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Parent validation",
                goal="Run the parent validation suite.",
                owned_paths=["pkg", "specs"],
                acceptance_criteria=["parent behavior works"],
                test_expectations=["python -m pytest specs"],
                metadata={"validation_scope": "parent", "verification_only": True, "estimated_writes": 0},
            )
        ],
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=NoCallWorkerClient,
        team_lead_client_factory=NoCallTeamLeadClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
    )

    assert result.task_results[0].error is None
    assert result.task_results[0].worker_subloop_status == "succeeded"
    assert result.task_results[0].model_invocation_ids == []
    run = get_worker_run(conn, result.task_results[0].worker_run_id)
    assert len(run["tool_request_ids"]) == 1
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (run["result_ref"],)).fetchone()
    assert artifact is not None
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "passed"
    assert payload["tests_run"] == ["python -m pytest specs"]
    assert payload["changed_files"] == []
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_direct_parent_validation_prefers_parent_task_tests_over_generated_slice_tests(conn, config):
    copy_worker_prompt(config)
    (config.root / "pkg").mkdir(parents=True, exist_ok=True)
    (config.root / "pkg" / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    specs = config.root / "specs"
    specs.mkdir(parents=True, exist_ok=True)
    (specs / "test_parent_validation.py").write_text(
        "from pkg.module import VALUE\n\n"
        "def test_value():\n"
        "    assert VALUE == 1\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Validation Project", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Validate parent behavior",
            goal="Run canonical parent validation even if generated slice tests drift.",
            owner_role="platform",
            owned_paths=["pkg", "specs"],
            acceptance_criteria=["parent behavior works"],
            test_expectations=["python -m pytest specs"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    team_id = create_worker_team(conn, config, task_id=task_id)
    create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Parent validation",
                goal="Run the parent validation suite.",
                owned_paths=["pkg", "specs"],
                acceptance_criteria=["parent behavior works"],
                test_expectations=["python -c 'print(1)'"],
                metadata={"validation_scope": "parent", "verification_only": True, "estimated_writes": 0},
            )
        ],
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=NoCallWorkerClient,
        team_lead_client_factory=NoCallTeamLeadClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
    )

    assert result.task_results[0].error is None
    assert result.task_results[0].worker_subloop_status == "succeeded"
    run = get_worker_run(conn, result.task_results[0].worker_run_id)
    assert run["tool_request_ids"]
    request_args = json.loads(
        conn.execute("SELECT arguments FROM tool_requests WHERE id = ?", (run["tool_request_ids"][0],)).fetchone()["arguments"]
    )
    assert request_args["command"] == ["python", "-m", "pytest", "specs"]
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (run["result_ref"],)).fetchone()
    assert artifact is not None
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "passed"
    assert payload["tests_run"] == ["python -m pytest specs"]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_direct_parent_validation_runs_in_project_repo_path(conn, config):
    copy_worker_prompt(config)
    repo = config.root / "nested_repo"
    (repo / "pkg").mkdir(parents=True, exist_ok=True)
    (repo / "pkg" / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    specs = repo / "specs"
    specs.mkdir(parents=True, exist_ok=True)
    (specs / "test_parent_validation.py").write_text(
        "from pkg.module import VALUE\n\n"
        "def test_value():\n"
        "    assert VALUE == 1\n",
        encoding="utf-8",
    )
    (repo / "pytest.ini").write_text("[pytest]\npythonpath = .\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Nested Validation Project", "Desc", str(repo)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Validate nested repo behavior",
            goal="Run parent validation inside the project repo path.",
            owner_role="platform",
            owned_paths=["pkg", "specs"],
            acceptance_criteria=["parent behavior works"],
            test_expectations=["python -m pytest specs"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    team_id = create_worker_team(conn, config, task_id=task_id)
    create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Parent validation",
                goal="Run the parent validation suite.",
                owned_paths=["pkg", "specs"],
                acceptance_criteria=["parent behavior works"],
                test_expectations=["python -m pytest specs"],
                metadata={"validation_scope": "parent", "verification_only": True, "estimated_writes": 0},
            )
        ],
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=NoCallWorkerClient,
        team_lead_client_factory=NoCallTeamLeadClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
    )

    assert result.task_results[0].error is None
    assert result.task_results[0].worker_subloop_status == "succeeded"
    run = get_worker_run(conn, result.task_results[0].worker_run_id)
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (run["result_ref"],)).fetchone()
    assert artifact is not None
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "passed"
    assert get_task(conn, task_id)["status"] == "needs_review"
