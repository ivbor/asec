import json
import asyncio
import subprocess
from pathlib import Path

from asec.monitoring.artifacts import read_artifact
from asec.monitoring.artifacts import write_artifact
from asec.monitoring.audit import list_events
from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.tools.locks import acquire_lock, list_locks
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.model_clients.invocations import get_model_invocation_result
from asec.control.models import ProjectCreate, TaskCreate
from asec.worker.models import WorkerRunCreate
from asec.control.projects import create_project
from asec.review.quality_benchmarks import regression_coverage_command_text
from asec.control.states import transition_task
from asec.control.tasks import create_task
from asec.control.tasks import get_task
from asec.tracing import list_trace_events
from asec.worker.worker_dispatcher import (
    dispatch_parallel_workers,
    dispatch_parallel_workers_async,
    get_sprint_worker_run,
    list_sprint_worker_runs,
)
from asec.worker.dispatch_selection import candidate_tasks
from asec.worker.worker_subloops import (
    complete_worker_subloop,
    create_worker_subloop,
    get_worker_subloop,
    list_worker_attempts,
    record_worker_attempt,
    update_worker_attempt_review,
)
from asec.worker.execution_results import WorkerExecutionResult
from asec.worker.subloop_results import WorkerSubloopAttemptExecutionResult, WorkerSubloopRunResult
from asec.worker.team_specs import (
    DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
    DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
    WorkerTeamTaskSpec,
)
from asec.worker.team_decomposition_parser import parse_model_decomposition
from asec.worker.tool_contracts import MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS
from asec.worker.team_evidence import worker_team_memory_packet
from asec.worker.worker_teams import (
    _continue_worker_team_tasks,
    append_worker_team_tasks,
    apply_worker_team_parent_review,
    complete_worker_team_task,
    complete_worker_team,
    create_worker_team_parent_review,
    create_worker_team,
    create_worker_team_tasks,
    list_worker_team_tasks,
    list_worker_teams,
    start_worker_team_task,
    worker_team_task_plan,
)
from asec.worker.worker_teams import _needs_verification_continuation
from asec.worker.worker_teams import _prior_changed_files
from asec.worker.worker_teams import replan_worker_team_if_requested
from asec.worker.storage.repositories import worker_teams as worker_team_repo
from asec.worker.worker_teams import list_ready_worker_team_tasks
from asec.worker.dispatch_team_recovery import reconcile_terminal_running_team_tasks
from asec.worker.dispatch_team_results import record_worker_team_slice_result
from asec.worker.workers import create_worker_run, get_worker_run


class PromptEditingClient:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        path = payload["task"]["owned_paths"][0].rstrip("/") + "/module.py"
        root = Path(request.working_directory or self.root)
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(
            f"VALUE = {payload['task']['title']!r}\n",
            encoding="utf-8",
        )

        return ModelResponse(
            content=json.dumps(
                {
                    "worker_result": {
                        "tests_run": [regression_coverage_command_text()],
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "notes": "done",
                    }
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


def test_dispatch_with_no_candidate_tasks_is_a_clean_noop(conn, config):
    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: None,
        team_lead_client_factory=lambda: None,
        project_id="missing-project",
    )

    assert result.sprint_worker_run_id is None
    assert result.selected_task_ids == []
    assert result.skipped_tasks == []
    assert result.task_results == []


def test_small_bugfix_dispatch_uses_single_worker_fast_path(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Fix simple bug",
        acceptance_criteria=["bug is fixed"],
    )
    worker = PromptEditingClient(config.root)

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: worker,
        team_lead_client_factory=NoCallTeamLeadClient,
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert len(result.task_results) == 1
    assert result.task_results[0].worker_subloop_status == "succeeded"
    teams = list_worker_teams(conn, task_id=task_id)
    assert teams[0]["metadata"]["decomposition_source"] == "direct_small_task"
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert len(team_tasks) == 1
    assert team_tasks[0]["metadata"]["validation_scope"] == "parent"


def test_compact_greenfield_dispatch_uses_single_worker_fast_path(conn, config):
    _copy_worker_prompt(config)
    project_id = create_project(conn, config, ProjectCreate("Greenfield Project", "Desc", str(config.root)))
    package_root = config.root / "expense_splitter"
    package_root.mkdir(parents=True, exist_ok=True)
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Build expense splitter from scratch",
            goal=(
                "Create the entire working Expense Splitter program from the client's description. "
                "Implement a Python package named expense_splitter with a library API and CLI."
            ),
            owner_role="software_engineer",
            owned_paths=["expense_splitter", "README.md"],
            acceptance_criteria=[
                "library API computes balances",
                "settlements are rounded to cents",
                "invalid inputs are rejected",
                "CLI reads JSON and prints JSON",
                "README documents usage",
            ],
            test_expectations=["python -m pytest specs"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    worker = PromptEditingClient(config.root)

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: worker,
        team_lead_client_factory=NoCallTeamLeadClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    teams = list_worker_teams(conn, task_id=task_id)
    assert teams[0]["metadata"]["decomposition_source"] == "direct_compact_task"
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert len(team_tasks) == 1
    assert team_tasks[0]["metadata"]["validation_scope"] == "parent"
    assert team_tasks[0]["metadata"]["decomposition_source"] == "direct_compact_task"


def test_medium_single_package_upgrade_uses_single_worker_fast_path(conn, config):
    _copy_worker_prompt(config)
    project_id = create_project(conn, config, ProjectCreate("Todo Project", "Desc", str(config.root)))
    package_root = config.root / "todo_app"
    package_root.mkdir(parents=True, exist_ok=True)
    (package_root / "core.py").write_text("def add_task():\n    pass\n", encoding="utf-8")
    (package_root / "__main__.py").write_text("from .core import add_task\n", encoding="utf-8")
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Upgrade Todo CLI with due dates and priority filtering",
            goal=(
                "Substantially upgrade the existing Todo CLI without breaking current add/list/done behavior. "
                "Add optional due dates and priorities, persist them in the JSON store, show them in list output, "
                "sort open tasks by due date then priority then creation order, and add filters for --priority and --overdue."
            ),
            owner_role="software_engineer",
            owned_paths=["todo_app"],
            acceptance_criteria=[
                "existing add/list/done behavior remains compatible",
                "tasks can be created with optional --due YYYY-MM-DD and --priority low|medium|high",
                "list output includes due date and priority when present",
                "open tasks are sorted by due date, priority, then creation order",
                "--priority filters listed tasks",
                "--overdue filters open tasks due before the supplied date",
                "legacy JSON task records without due_date or priority still load",
            ],
            test_expectations=["python -m pytest specs"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    worker = PromptEditingClient(config.root)

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: worker,
        team_lead_client_factory=NoCallTeamLeadClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    teams = list_worker_teams(conn, task_id=task_id)
    assert teams[0]["metadata"]["decomposition_source"] == "direct_compact_task"
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert len(team_tasks) == 1
    assert team_tasks[0]["metadata"]["validation_scope"] == "parent"
    assert team_tasks[0]["metadata"]["decomposition_source"] == "direct_compact_task"


def test_six_criterion_single_package_upgrade_uses_single_worker_fast_path(conn, config):
    _copy_worker_prompt(config)
    project_id = create_project(conn, config, ProjectCreate("Notes Search", "Desc", str(config.root)))
    package_root = config.root / "notes_search"
    package_root.mkdir(parents=True, exist_ok=True)
    (package_root / "core.py").write_text("def search_notes():\n    pass\n", encoding="utf-8")
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Upgrade Notes Search with tags, snippets, and ranking",
            goal=(
                "Upgrade the existing notes search package. Preserve plain text search. "
                "Add front-matter tag parsing, tag filters, case-insensitive ranking by title match before body match, "
                "snippet generation around the first match, and a CLI --tag option that can be repeated."
            ),
            owner_role="software_engineer",
            owned_paths=["notes_search"],
            acceptance_criteria=[
                "plain text search still returns matching notes",
                "YAML-like front matter tags are parsed",
                "tag filters restrict results",
                "title matches rank before body matches",
                "snippets include nearby match context",
                "CLI accepts repeated --tag filters and emits JSON",
            ],
            test_expectations=["python -m pytest specs"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=NoCallTeamLeadClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    teams = list_worker_teams(conn, task_id=task_id)
    assert teams[0]["metadata"]["decomposition_source"] == "direct_compact_task"
    assert len(list_worker_team_tasks(conn, teams[0]["id"])) == 1


def test_create_single_package_engine_uses_single_worker_fast_path(conn, config):
    _copy_worker_prompt(config)
    project_id = create_project(conn, config, ProjectCreate("Rules Engine", "Desc", str(config.root)))
    package_root = config.root / "workflow_rules"
    package_root.mkdir(parents=True, exist_ok=True)
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Build Workflow Rules Engine",
            goal=(
                "Create a workflow rules engine inside the existing package. Rules are JSON objects with conditions "
                "and actions. Support all/any condition groups, comparison operators, deterministic action ordering, "
                "validation errors for malformed rules, and a CLI that evaluates rules against an event JSON file."
            ),
            owner_role="software_engineer",
            owned_paths=["workflow_rules", "README.md"],
            acceptance_criteria=[
                "rules with all and any condition groups evaluate correctly",
                "comparison operators are implemented",
                "matching actions are returned sorted by priority then rule id",
                "malformed rules raise clear validation errors",
                "CLI reads rules and event JSON and prints matching actions",
                "domain logic lives in workflow_rules/core.py and CLI code lives in workflow_rules/__main__.py",
                "README documents rule shape and CLI usage",
            ],
            test_expectations=["python -m pytest specs"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=NoCallTeamLeadClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    teams = list_worker_teams(conn, task_id=task_id)
    assert teams[0]["metadata"]["decomposition_source"] == "direct_compact_task"
    assert len(list_worker_team_tasks(conn, teams[0]["id"])) == 1


def test_service_style_greenfield_does_not_use_single_worker_fast_path(conn, config):
    _copy_worker_prompt(config)
    project_id = create_project(conn, config, ProjectCreate("Plugin Registry", "Desc", str(config.root)))
    package_root = config.root / "plugin_registry"
    package_root.mkdir(parents=True, exist_ok=True)
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Build Plugin Registry Service",
            goal=(
                "Build a local plugin registry service package from the client's description. Implement package upload, "
                "semantic version resolution, dependency compatibility checks, enable/disable state, audit log records, "
                "import/export JSON persistence, and a CLI."
            ),
            owner_role="software_engineer",
            owned_paths=["plugin_registry", "README.md"],
            acceptance_criteria=[
                "plugin manifests are validated and published by name and version",
                "semantic version resolution chooses the newest compatible version",
                "dependencies are checked against available plugin versions",
                "plugins can be enabled and disabled with audit log entries",
                "registry state can be exported and imported as JSON",
                "CLI supports publish, resolve, enable, disable, and export",
                "README documents manifest format and commands",
            ],
            test_expectations=["python -m pytest specs"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Implement plugin registry service core",
                    "goal": "Implement the service package behind the plugin registry benchmark.",
                    "owned_paths": ["plugin_registry", "README.md"],
                    "acceptance_criteria": ["plugin registry service is implemented"],
                    "test_expectations": ["python -m pytest specs"],
                    "assigned_role": "software_engineer",
                    "estimated_reads": 2,
                    "estimated_writes": 2,
                    "split_reason": "Service-style benchmark remains on the model decomposition path.",
                }
            ]
        }
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    assert team_lead.requests
    teams = list_worker_teams(conn, task_id=task_id)
    assert teams[0]["metadata"]["decomposition_source"] == "model"


def test_superseded_worker_dependency_is_ready_for_replacement(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Refactor package")
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Old slice",
                goal="Old slice was replaced.",
                owned_paths=["pkg"],
                acceptance_criteria=["old slice replaced"],
            ),
            WorkerTeamTaskSpec(
                title="Replacement slice",
                goal="Continue with the replacement.",
                owned_paths=["pkg"],
                acceptance_criteria=["replacement runs"],
                dependencies=["Old slice"],
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=task_ids[0],
        status="skipped",
        blocker="superseded by team-lead replan",
    )

    ready = list_ready_worker_team_tasks(conn, team_id)

    assert [task["title"] for task in ready] == ["Replacement slice"]


def test_replanned_repair_runs_before_downstream_superseded_dependency(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Refactor package")
    team_id = create_worker_team(conn, config, task_id=task_id)
    finished_id, superseded_id, downstream_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Finished slice",
                goal="Already completed.",
                owned_paths=["pkg"],
                acceptance_criteria=["finished"],
            ),
            WorkerTeamTaskSpec(
                title="Superseded slice",
                goal="Old work that needs repair.",
                owned_paths=["pkg"],
                acceptance_criteria=["old behavior works"],
                dependencies=["Finished slice"],
            ),
            WorkerTeamTaskSpec(
                title="Downstream slice",
                goal="Build on the repaired behavior.",
                owned_paths=["pkg"],
                acceptance_criteria=["downstream behavior works"],
                dependencies=["Superseded slice"],
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=finished_id, status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=superseded_id,
        status="skipped",
        blocker="superseded by team-lead replan",
    )
    append_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Repair slice",
                goal="Repair the superseded work before downstream slices continue.",
                owned_paths=["pkg"],
                acceptance_criteria=["old behavior works"],
                dependencies=["Finished slice"],
                metadata={"replanned": True, "replan_retry_internal_task_ids": [superseded_id]},
            )
        ],
    )

    ready = list_ready_worker_team_tasks(conn, team_id, limit=2)

    assert [task["title"] for task in ready] == ["Repair slice"]
    assert downstream_id not in {task["id"] for task in ready}


def test_ready_worker_team_tasks_prioritize_parent_validation_after_passing_parent_test_evidence(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Build feature")
    team_id = create_worker_team(conn, config, task_id=task_id)
    implementation = WorkerTeamTaskSpec(
        title="Implementation slice",
        goal="Implement enough of the feature to satisfy parent specs.",
        owned_paths=["pkg"],
        acceptance_criteria=["parent behavior works"],
        test_expectations=["pytest specs"],
        metadata={"validation_scope": "deferred_parent"},
    )
    docs = WorkerTeamTaskSpec(
        title="Docs follow-up",
        goal="Document the completed behavior.",
        owned_paths=["README.md"],
        acceptance_criteria=["docs are updated"],
        metadata={"validation_scope": "deferred_parent"},
    )
    parent_validation = WorkerTeamTaskSpec(
        title="Run Parent Acceptance Validation",
        goal="Run the parent acceptance tests.",
        owned_paths=["pkg"],
        acceptance_criteria=["parent tests pass"],
        test_expectations=["pytest specs"],
        dependencies=["Docs follow-up"],
        metadata={"validation_scope": "parent", "verification_only": True},
    )
    first_id, _, validation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[implementation, docs, parent_validation],
    )
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {
            "changed_files": ["pkg/module.py"],
            "test_status": "passed",
            "tests_run": ["pytest specs"],
            "acceptance_criteria_coverage": ["parent behavior works"],
        },
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=first_id,
        status="succeeded",
        result_ref=result_ref,
    )

    ready = list_ready_worker_team_tasks(conn, team_id, config=config)

    assert ready[0]["id"] == validation_id


def test_ready_worker_team_tasks_do_not_prioritize_parent_validation_with_incomplete_acceptance_coverage(conn, config):
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Build feature",
        acceptance_criteria=["code works", "docs are updated"],
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    first_id, second_id, validation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implementation slice",
                goal="Implement code.",
                owned_paths=["pkg"],
                acceptance_criteria=["code works"],
                test_expectations=["pytest specs"],
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Docs follow-up",
                goal="Document the feature.",
                owned_paths=["README.md"],
                acceptance_criteria=["docs are updated"],
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Run the parent acceptance tests.",
                owned_paths=["pkg", "README.md"],
                acceptance_criteria=["parent tests pass"],
                test_expectations=["pytest specs"],
                dependencies=["Docs follow-up"],
                metadata={"validation_scope": "parent", "verification_only": True},
            ),
        ],
    )
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {
            "changed_files": ["pkg/module.py"],
            "test_status": "passed",
            "tests_run": ["pytest specs"],
            "acceptance_criteria_coverage": ["code works"],
        },
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )
    complete_worker_team_task(conn, config, worker_team_task_id=first_id, status="succeeded", result_ref=result_ref)

    ready = list_ready_worker_team_tasks(conn, team_id, config=config)

    assert [task["id"] for task in ready] == [second_id]
    assert validation_id not in [task["id"] for task in ready]


def test_passing_parent_validation_supersedes_pending_team_slices(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Build feature")
    team_id = create_worker_team(conn, config, task_id=task_id)
    impl, docs, validation = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implementation slice",
                goal="Implement the feature.",
                owned_paths=["pkg"],
                acceptance_criteria=["feature works"],
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Docs follow-up",
                goal="Document the feature.",
                owned_paths=["README.md"],
                acceptance_criteria=["docs are updated"],
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Validate parent acceptance.",
                owned_paths=["pkg"],
                acceptance_criteria=["parent tests pass"],
                metadata={"validation_scope": "parent", "verification_only": True},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=impl, status="succeeded")
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {"changed_files": [], "test_status": "passed", "tests_run": ["pytest specs"]},
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )

    record_worker_team_slice_result(
        conn,
        config,
        task_id=task_id,
        worker_team_id=team_id,
        worker_team_task_id=validation,
        result=WorkerSubloopRunResult(
            worker_subloop_id=None,
            status="succeeded",
            review_ids=[],
            attempt_results=[
                WorkerSubloopAttemptExecutionResult(
                    worker_subloop_id="subloop-1",
                    worker_attempt_id="attempt-1",
                    attempt_status="succeeded",
                    worker_execution=WorkerExecutionResult(
                        worker_run_id="run-1",
                        result_ref=result_ref,
                        model_invocation_ids=[],
                        changed_files=[],
                        out_of_scope_changes=[],
                        failures=[],
                        exit_code=0,
                        model="fake-worker",
                    ),
                )
            ],
        ),
        actor="team_lead",
    )

    team_tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in team_tasks] == ["succeeded", "skipped", "succeeded"]
    assert team_tasks[1]["blocker"] == "superseded by passing parent validation"
    assert list_worker_teams(conn, task_id=task_id)[0]["status"] == "succeeded"


class PromptToolRequestClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        path = payload["task"]["owned_paths"][0].rstrip("/") + "/module.py"
        if len(self.requests) > 1:
            return ModelResponse(
                content=json.dumps(
                    {
                        "tool_execution_requests": [],
                        "worker_result": {
                            "tests_run": [regression_coverage_command_text()],
                            "test_status": "passed",
                            "failures": [],
                            "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                            "notes": "tool execution complete",
                        },
                    }
                ),
                exit_code=0,
                model="fake-worker",
            )
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [
                        {
                            "tool_name": "write_file",
                            "arguments": {"path": path, "content": f"VALUE = {payload['task']['title']!r}\n"},
                            "working_directory": ".",
                        }
                    ],
                    "worker_result": {
                        "tests_run": [],
                        "test_status": "not_run",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "notes": "requested tool execution",
                    },
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class AsyncPromptToolRequestClient(PromptToolRequestClient):
    async def complete_async(self, request: ModelRequest) -> ModelResponse:
        return self.complete(request)


def test_candidate_tasks_include_running_tasks_for_resumable_team_selection(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Running task", "desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Resume worker team",
            goal="Continue a resumable worker team",
            owner_role="worker",
            owned_paths=["pkg"],
            acceptance_criteria=["continued"],
        ),
    )
    transition_task(conn, config, task_id=task_id, new_status="ready", actor="test")
    conn.execute("UPDATE tasks SET status = 'running' WHERE id = ?", (task_id,))

    rows = candidate_tasks(conn, task_ids=None, project_id=project_id, sprint_plan_id=None)

    assert [row["id"] for row in rows] == [task_id]


def test_recovery_blocks_stale_running_task_without_subloop(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Recover interrupted dispatch")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[WorkerTeamTaskSpec(title="Orphaned slice", goal="Run the slice.", owned_paths=["pkg"], acceptance_criteria=["done"])],
    )[0]
    conn.execute(
        "UPDATE worker_team_tasks SET status = 'running', started_at = ? WHERE id = ?",
        ("2000-01-01T00:00:00+00:00", team_task_id),
    )

    assert reconcile_terminal_running_team_tasks(conn, config, worker_team_id=team_id) is True
    task = list_worker_team_tasks(conn, team_id)[0]
    assert task["status"] == "blocked"
    assert "dispatch was interrupted" in task["blocker"]


class RetryThenPassClient:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        path = payload["task"]["owned_paths"][0].rstrip("/") + "/module.py"
        if len(self.requests) == 1:
            (self.root / path).write_text("VALUE = 'needs-review'\n", encoding="utf-8")
            return ModelResponse(
                content=json.dumps(
                    {
                        "worker_result": {
                            "tests_run": [],
                            "test_status": "not_run",
                            "failures": [],
                            "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                            "notes": "first attempt missed regression evidence",
                        }
                    }
                ),
                exit_code=0,
                model="fake-worker",
            )
        return ModelResponse(
            content=json.dumps(
                {
                    "worker_result": {
                        "tests_run": [regression_coverage_command_text()],
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "notes": "retry added benchmark evidence",
                    }
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class AlwaysIncompleteClient:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        path = payload["task"]["owned_paths"][0].rstrip("/") + "/module.py"
        (self.root / path).write_text(f"VALUE = 'attempt-{len(self.requests)}'\n", encoding="utf-8")
        return ModelResponse(
            content=json.dumps(
                {
                    "worker_result": {
                        "tests_run": [],
                        "test_status": "not_run",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "notes": "changed code without regression evidence",
                    }
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class StructuredBlockerClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        return ModelResponse(
            content=json.dumps(
                {
                    "worker_result": {
                        "changed_files": [],
                        "tests_run": [],
                        "test_status": "blocked",
                        "failures": ["missing owned path"],
                        "acceptance_criteria_coverage": [],
                        "blocker_report": {
                            "blocker_type": "missing_owned_path",
                            "blocked_on": "pkg/generated.py",
                            "evidence": ["the internal task requires a generated module outside owned paths"],
                            "why_worker_cannot_continue": "writing that module would exceed approved scope",
                            "recommended_repair": "extend owned paths before retrying this team task",
                            "suggested_task_candidate": {
                                "title": "Authorize generated module path",
                                "goal": "Allow the team task to create the generated module.",
                                "owner_role": payload["task"]["owner_role"],
                                "owned_paths": ["pkg", "pkg/generated.py"],
                                "acceptance_criteria": ["generated module path is authorized"],
                            },
                        },
                    }
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class AsyncPromptEditingClient(PromptEditingClient):
    async def complete_async(self, request: ModelRequest) -> ModelResponse:
        return self.complete(request)


class DecompositionClient:
    def __init__(self, content: dict | str) -> None:
        self.content = content
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        content = self.content if isinstance(self.content, str) else json.dumps(self.content)
        return ModelResponse(content=content, exit_code=0, model="fake-team-lead")


class NoCallTeamLeadClient:
    def complete(self, request: ModelRequest) -> ModelResponse:
        raise AssertionError("small bugfix fast path should not call team-lead decomposition")


class NoCallWorkerClient:
    def complete(self, request: ModelRequest) -> ModelResponse:
        raise AssertionError("direct validation should not call the worker model")


class QueuedDecompositionClient:
    def __init__(self, contents: list[dict | str]) -> None:
        self.contents = list(contents)
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        if not self.contents:
            raise AssertionError("unexpected decomposition request")
        content = self.contents.pop(0)
        payload = content if isinstance(content, str) else json.dumps(content)
        return ModelResponse(content=payload, exit_code=0, model="fake-team-lead")


class PromptDecompositionClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        parent = payload["parent_task"]
        criteria = parent["acceptance_criteria"] or [parent["goal"]]
        key = "team_packages" if "team_packages" in payload.get("output_contract", {}) else "internal_tasks"
        items = [
            {
                "title": parent["title"] if len(criteria) == 1 else f"{parent['title']} [{index}/{len(criteria)}]",
                "goal": f"Implement this worker-team package: {criterion}",
                "owned_paths": parent["owned_paths"],
                "acceptance_criteria": [criterion],
                "test_expectations": parent["test_expectations"],
                "assigned_role": parent["owner_role"],
                "team_lead_role": "team_lead",
                "estimated_reads": min(len(parent["owned_paths"]), DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK),
                "estimated_writes": min(len(parent["owned_paths"]), DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK),
                "split_reason": "Split by acceptance criterion within worker read/write budget.",
                "parallel_group": "acceptance-criteria",
                "estimated_worker_slices": 1,
                "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                "integration_notes": ["Integrates through package acceptance evidence."],
                "coordination_risks": ["Preserve parent task acceptance criteria."],
            }
            for index, criterion in enumerate(criteria, start=1)
        ]
        for item in items:
            if key == "team_packages":
                item.pop("assigned_role", None)
            else:
                item.pop("team_lead_role", None)
        return ModelResponse(
            content=json.dumps({key: items, "rationale": "Split by acceptance criteria."}),
            exit_code=0,
            model="fake-team-lead",
        )


def test_worker_team_task_plan_includes_no_change_deliverable_guidance():
    plan = worker_team_task_plan(
        {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Verify CLI test fix",
            "goal": "Run focused and file-level CLI tests without changing files.",
            "owned_paths": ["tests/interfaces/test_worker_cli.py"],
            "acceptance_criteria": ["focused and file-level tests pass"],
            "test_expectations": [".venv/bin/python -m pytest tests/interfaces/test_worker_cli.py -q"],
        },
        parent_plan={"summary": "Fix worker-review CLI test fixture."},
    )

    assert "deliverable_guidance" in plan
    assert "analysis_report" in plan["deliverable_guidance"]["no_file_change_types"]
    assert "no_change_decision" in plan["deliverable_guidance"]["no_file_change_types"]
    assert any("verification-only" in rule for rule in plan["deliverable_guidance"]["rules"])


def test_worker_team_task_plan_makes_verification_only_retry_explicit():
    plan = worker_team_task_plan(
        {
            "id": "team-task-verification",
            "sequence": 1,
            "title": "Verify documentation change",
            "goal": "Verify the existing documentation change.",
            "owned_paths": ["docs/contract.md"],
            "acceptance_criteria": ["focused verification passes"],
            "test_expectations": ["pytest tests/docs -q"],
            "metadata": {
                "verification_only": True,
                "prior_changed_files": ["docs/contract.md"],
                "estimated_writes": 0,
            },
        },
        parent_plan={"summary": "Verify prior documentation work."},
    )

    assert plan["implementation_pressure"]["required"] is False
    assert plan["implementation_pressure"]["verification_only"] is True
    assert plan["implementation_pressure"]["prior_changed_files"] == ["docs/contract.md"]
    assert plan["worker_effort_budget"]["estimated_writes"] == 0


def test_verification_continuation_requires_prior_edit_and_verification_failure():
    task = {
        "metadata": {
            "task_intent": {"deliverable_types": ["docs_change"]},
        },
        "blocker": "Provide passing test evidence before acceptance.",
    }

    assert _needs_verification_continuation(task, ["docs/contract.md"], []) is True
    assert _needs_verification_continuation(task, [], []) is False
    assert _needs_verification_continuation(
        {"metadata": {"task_intent": {"deliverable_types": ["docs_change"]}}, "blocker": "scope unclear"},
        ["docs/contract.md"],
        [],
    ) is False
    assert _needs_verification_continuation(
        {"metadata": {"verification_only": True}, "blocker": "verification evidence is incomplete"},
        ["docs/contract.md"],
        [],
    ) is False


def test_prior_changed_files_follow_continuation_lineage(conn, config):
    original = {
        "id": "original-task",
        "metadata": {"prior_changed_files": ["docs/contract.md"]},
    }
    continuation = {
        "id": "continuation-task",
        "metadata": {"continued_from_worker_team_task_id": "original-task"},
    }

    assert _prior_changed_files(conn, config, continuation, {
        original["id"]: original,
        continuation["id"]: continuation,
    }) == ["docs/contract.md"]
    assert _needs_verification_continuation(
        {
            "metadata": {
                "task_intent": {
                    "deliverable_types": [],
                    "requires_code_change": True,
                    "task_kind": "implementation",
                },
            },
            "blocker": "result_contract_error: changed_files missing",
        },
        ["docs/contract.md"],
        [],
    ) is True


def test_worker_team_task_plan_includes_effort_budget():
    plan = worker_team_task_plan(
        {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Extract CLI parser",
            "goal": "Move parser setup into a focused module.",
            "owned_paths": ["asec/cli.py", "tests/interfaces/test_worker_cli.py"],
            "acceptance_criteria": ["parser setup is extracted"],
            "test_expectations": ["pytest tests/interfaces/test_worker_cli.py -q"],
            "metadata": {
                "estimated_reads": 3,
                "estimated_writes": 2,
                "split_reason": "Parser setup is one cohesive slice.",
                "parallel_group": "cli-refactor",
            },
        },
        parent_plan={"summary": "Refactor large CLI file."},
    )

    assert plan["worker_effort_budget"]["estimated_reads"] == 3
    assert plan["worker_effort_budget"]["estimated_writes"] == 2
    assert plan["worker_effort_budget"]["max_reads"] == DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK
    assert plan["worker_effort_budget"]["max_writes"] == DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK
    assert plan["worker_effort_budget"]["split_reason"] == "Parser setup is one cohesive slice."
    assert plan["implementation_pressure"]["required"] is True
    assert plan["implementation_pressure"]["discovery_only_slice"] is False


def test_worker_team_task_plan_marks_discovery_only_slice():
    plan = worker_team_task_plan(
        {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Find parser candidate files",
            "goal": "Locate files that may contain parser wiring.",
            "owned_paths": ["pkg"],
            "acceptance_criteria": ["candidate files are identified"],
            "test_expectations": [],
            "metadata": {"implementation_pressure": True, "estimated_reads": 4, "estimated_writes": 0},
        },
        parent_plan={"summary": "Refactor parser wiring."},
    )

    assert plan["implementation_pressure"]["required"] is True
    assert plan["implementation_pressure"]["discovery_only_slice"] is True
    assert any("Do not report completion merely because candidate files were found" in rule for rule in plan["implementation_pressure"]["rules"])


def test_worker_team_task_plan_includes_team_memory():
    plan = worker_team_task_plan(
        {
            "id": "team-task-2",
            "sequence": 2,
            "title": "Use prior evidence",
            "goal": "Use accepted discovery facts.",
            "owned_paths": ["pkg"],
            "acceptance_criteria": ["prior accepted facts are cited"],
            "test_expectations": [],
        },
        parent_plan={"summary": "Parent task"},
        team_memory={
            "schema_version": 1,
            "accepted_results": [
                {
                    "internal_task_id": "team-task-1",
                    "title": "Identify target",
                    "accepted_facts": ["target file is pkg/module.py"],
                    "result_ref": "artifact-1",
                }
            ],
        },
    )

    assert plan["team_memory"]["accepted_results"][0]["accepted_facts"] == ["target file is pkg/module.py"]


def test_worker_team_memory_packet_extracts_accepted_prior_task_evidence(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Parent task")
    worker_team_id = create_worker_team(conn, config, task_id=task_id)
    first_spec = WorkerTeamTaskSpec(
        title="Identify target",
        goal="Find the target module.",
        owned_paths=["pkg"],
        acceptance_criteria=["target module identified"],
        test_expectations=[],
    )
    second_spec = WorkerTeamTaskSpec(
        title="Use target",
        goal="Use accepted Identify target evidence.",
        owned_paths=["pkg"],
        acceptance_criteria=["accepted evidence is used"],
        test_expectations=[],
        dependencies=["Identify target"],
    )
    first_id, second_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=worker_team_id,
        specs=[first_spec, second_spec],
    )
    result_ref = write_artifact(
        conn,
        config,
        "summary",
        {
            "changed_files": [],
            "acceptance_criteria_coverage": ["target file is pkg/module.py"],
            "notes": "Use pkg/module.py for the follow-up slice.",
            "structured_report": {"execution_notes": ["No code changes were needed."]},
        },
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=first_id,
        status="succeeded",
        worker_subloop_id=None,
        result_ref=result_ref,
        actor="team_lead",
    )
    current = next(task for task in list_worker_team_tasks(conn, worker_team_id) if task["id"] == second_id)

    packet = worker_team_memory_packet(conn, config, worker_team_id=worker_team_id, current_team_task=current)

    assert packet["accepted_results"][0]["internal_task_id"] == first_id
    assert packet["accepted_results"][0]["result_ref"] == result_ref
    assert "target file is pkg/module.py" in packet["accepted_results"][0]["accepted_facts"]


def test_dispatch_parallel_workers_runs_non_overlapping_ready_tasks(conn, config):
    _copy_worker_prompt(config)
    task_one = _ready_task(conn, config, "pkg_one", "Task one")
    task_two = _ready_task(conn, config, "pkg_two", "Task two")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_one, task_two],
        max_workers=2,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.selected_task_ids == [task_one, task_two]
    assert result.sprint_worker_run_id is not None
    assert result.skipped_tasks == []
    assert [task_result.task_id for task_result in result.task_results] == [task_one, task_two]
    assert [task_result.changed_files for task_result in result.task_results] == [
        ["pkg_one/module.py"],
        ["pkg_two/module.py"],
    ]
    assert get_task(conn, task_one)["status"] == "needs_review"
    assert get_task(conn, task_two)["status"] == "needs_review"
    assert [get_worker_run(conn, task_result.worker_run_id)["status"] for task_result in result.task_results] == [
        "reviewed",
        "reviewed",
    ]
    assert [task_result.worker_subloop_status for task_result in result.task_results] == [
        "succeeded",
        "succeeded",
    ], [task_result.error for task_result in result.task_results]
    assert all(task_result.worker_subloop_id for task_result in result.task_results)
    event_types = [event["event_type"] for event in list_events(conn, limit=100)]
    assert "worker_dispatch.started" in event_types
    assert "worker_dispatch.completed" in event_types
    assert "sprint_worker_run.started" in event_types
    assert "sprint_worker_run.completed" in event_types
    assert list_locks(conn) == []
    sprint_run = get_sprint_worker_run(conn, result.sprint_worker_run_id)
    assert sprint_run["status"] == "completed"
    assert sprint_run["selected_task_ids"] == [task_one, task_two]
    assert sprint_run["task_results"][0]["task_id"] == task_one
    assert sprint_run["task_results"][1]["task_id"] == task_two
    assert sprint_run["task_results"][0]["worker_subloop_status"] == "succeeded"
    assert sprint_run["max_workers"] == 2
    assert [item["id"] for item in list_sprint_worker_runs(conn, project_id=sprint_run["project_id"])] == [
        result.sprint_worker_run_id
    ]


def test_dispatch_parallel_workers_uses_enforced_tool_loop_by_default(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=PromptToolRequestClient,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
    )

    assert result.selected_task_ids == [task_id]
    assert result.task_results[0].changed_files == ["pkg/module.py"]
    assert result.task_results[0].failures == []
    run = get_worker_run(conn, result.task_results[0].worker_run_id)
    assert len(run["tool_request_ids"]) == 1
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "VALUE = 'Task one'\n"


def test_dispatch_parallel_workers_runs_child_retry_subloop(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    client = RetryThenPassClient(config.root)

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: client,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.selected_task_ids == [task_id]
    assert result.task_results[0].worker_subloop_status == "succeeded"
    assert result.task_results[0].worker_subloop_id is not None
    assert len(result.task_results[0].review_ids) == 2
    assert len(client.requests) == 2
    assert "subloop_retry" in client.requests[1].prompt
    assert get_worker_subloop(conn, result.task_results[0].worker_subloop_id)["status"] == "succeeded"
    node_sources = [
        event["source"]
        for event in list_trace_events(conn, event_type="node.started")
        if event["source"].startswith("worker_team_task.")
    ]
    assert node_sources == [
        "worker_team_task.prepare_team_task",
        "worker_team_task.execute_worker_subloop",
        "worker_team_task.record_team_result",
    ]
    sprint_run = get_sprint_worker_run(conn, result.sprint_worker_run_id)
    assert sprint_run["task_results"][0]["worker_subloop_status"] == "succeeded"
    assert sprint_run["task_results"][0]["review_ids"] == result.task_results[0].review_ids


def test_dispatch_parallel_workers_runs_parent_validation_without_worker_model(conn, config):
    _copy_worker_prompt(config)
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


def test_direct_parent_validation_runs_in_project_repo_path(conn, config):
    _copy_worker_prompt(config)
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


def test_dispatch_parallel_workers_runs_one_worker_team_slice_per_tick(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Task one",
        acceptance_criteria=["first slice is done", "second slice is done"],
    )
    client = PromptEditingClient(config.root)

    first = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: client,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert first.task_results[0].worker_team_id is not None
    assert first.task_results[0].worker_team_task_id is not None
    assert first.task_results[0].worker_subloop_status == "succeeded"
    assert get_task(conn, task_id)["status"] == "ready"
    teams = list_worker_teams(conn, task_id=task_id)
    assert len(teams) == 1
    assert teams[0]["status"] == "running"
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert [item["status"] for item in team_tasks] == ["succeeded", "pending"]
    first_payload = json.loads(client.requests[0].prompt)
    assert first_payload["task"]["acceptance_criteria"] == ["first slice is done"]
    assert first_payload["parent_task"]["acceptance_criteria"] == ["first slice is done", "second slice is done"]

    second = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: client,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert second.task_results[0].worker_team_id == teams[0]["id"]
    assert get_task(conn, task_id)["status"] == "needs_review"
    completed_team = list_worker_teams(conn, task_id=task_id)[0]
    assert completed_team["status"] == "succeeded"
    assert completed_team["metadata"]["final_result_status"] == "succeeded"
    assert completed_team["metadata"]["final_result_ref"]
    assert [item["status"] for item in list_worker_team_tasks(conn, teams[0]["id"])] == ["succeeded", "succeeded"]
    second_payload = json.loads(client.requests[1].prompt)
    assert second_payload["task"]["acceptance_criteria"] == ["second slice is done"]


def test_worker_team_parent_review_recommends_accept_when_all_slices_succeed(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="First slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Second slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="succeeded")
    complete_worker_team(conn, config, worker_team_id=team_id, status="succeeded")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "accept"
    assert review["policy_outcome"]["kind"] == "accept"
    assert review["policy_outcome"]["owner"] == "operator"
    assert review["policy_outcome"]["retryable"] is False
    assert review["retry_internal_task_ids"] == []
    assert set(review["accepted_internal_task_ids"]) == set(team_task_ids)
    assert review["artifact_id"]
    assert list_worker_teams(conn, task_id=task_id)[0]["metadata"]["parent_review"]["recommended_action"] == "accept"


def test_worker_team_parent_review_cache_is_invalidated_after_task_failure(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="First slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Second slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="succeeded")
    complete_worker_team(conn, config, worker_team_id=team_id, status="succeeded")
    create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        blocker="worker model interrupted",
    )
    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_some"
    assert review["retry_internal_task_ids"] == [team_task_ids[1]]


def test_worker_team_parent_review_does_not_retry_skipped_or_pending_history(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Old slice", goal="Old slice.", owned_paths=["pkg"], acceptance_criteria=["old done"]),
            WorkerTeamTaskSpec(title="Failed slice", goal="Failed slice.", owned_paths=["pkg"], acceptance_criteria=["failed fixed"]),
            WorkerTeamTaskSpec(title="Queued slice", goal="Queued slice.", owned_paths=["pkg"], acceptance_criteria=["queued done"]),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="skipped",
        blocker="superseded by team-lead replan",
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        blocker="nested Codex subprocess interrupted",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_all"
    assert review["retry_internal_task_ids"] == [team_task_ids[1]]


def test_apply_worker_team_parent_review_accept_clears_pending_review(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Finished slice",
                goal="Do first slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["first done"],
            )
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team(conn, config, worker_team_id=team_id, status="succeeded")
    create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="accept")

    team = list_worker_teams(conn, task_id=task_id)[0]
    assert "parent_review" not in team["metadata"]
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "accept"
    assert team["metadata"]["last_parent_review_decision"]["policy_outcome"]["kind"] == "accept"
    event = next(
        event
        for event in list_events(conn)
        if event["event_type"] == "worker_team.parent_review.decision_applied"
    )
    assert json.loads(event["metadata"])["policy_outcome"]["kind"] == "accept"
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_worker_team_parent_review_recommends_retry_some_for_partial_stall(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Finished slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Stalled slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        blocker="verification did not complete",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_some"
    assert review["policy_outcome"]["kind"] == "retryable_block"
    assert review["policy_outcome"]["owner"] == "worker_team"
    assert review["policy_outcome"]["retryable"] is True
    assert review["retry_internal_task_ids"] == [team_task_ids[1]]
    assert review["accepted_internal_task_ids"] == [team_task_ids[0]]
    assert "retry only the stalled slices" in review["reason"]


def test_worker_team_parent_review_recommends_continue_some_for_read_only_stall(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Finished slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(
                title="Inspect slice",
                goal="Inspect the current implementation.",
                owned_paths=["pkg"],
                acceptance_criteria=["findings reported"],
                metadata={"estimated_writes": 0},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        blocker="read_file request limit exceeded after focused read attempts",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "continue_some"
    assert review["policy_outcome"]["kind"] == "retryable_block"
    assert review["policy_outcome"]["owner"] == "worker_team"
    assert review["policy_outcome"]["retryable"] is True
    assert review["retry_internal_task_ids"] == [team_task_ids[1]]
    assert "continue the same slices" in review["reason"]


def test_worker_team_parent_review_replans_failed_parent_validation_tests(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Build feature")
    team_id = create_worker_team(conn, config, task_id=task_id)
    implementation_id, validation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implementation slice",
                goal="Implement the feature.",
                owned_paths=["pkg"],
                acceptance_criteria=["feature works"],
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Run parent specs.",
                owned_paths=["pkg"],
                acceptance_criteria=["parent specs pass"],
                dependencies=["Implementation slice"],
                metadata={"validation_scope": "parent", "verification_only": True},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=implementation_id, status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=validation_id,
        status="failed",
        blocker=(
            "tool request failed (command_failed): stdout=specs/spec_feature.py FF [100%]\n"
            "E AssertionError: expected repaired behavior\n"
            "FAILED specs/spec_feature.py::test_feature"
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_some"
    assert review["retry_internal_task_ids"] == [validation_id]
    assert review["retry_policies"][validation_id]["mode"] == "implementation_repair"


def test_worker_team_parent_review_recommends_retry_all_when_every_slice_stalls(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="First stalled slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Second stalled slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="blocked", blocker="missing input")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="failed", blocker="test evidence missing")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_all"
    assert review["policy_outcome"]["kind"] == "retryable_block"
    assert review["policy_outcome"]["owner"] == "worker_team"
    assert review["policy_outcome"]["retryable"] is True
    assert set(review["retry_internal_task_ids"]) == set(team_task_ids)
    assert review["accepted_internal_task_ids"] == []


def test_worker_team_parent_review_retry_all_excludes_pending_slices(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Failed first slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Unstarted second slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="failed", blocker="test evidence missing")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_all"
    assert review["retry_internal_task_ids"] == [team_task_ids[0]]


def test_apply_worker_team_parent_review_retry_some_reopens_only_stalled_slices(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Finished slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Stalled slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    failed_subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_ids[1]},
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        worker_subloop_id=failed_subloop_id,
        blocker="missing evidence",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")

    review = apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_some")

    assert review["recommended_action"] == "retry_some"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert "parent_review" not in team["metadata"]
    assert team["metadata"]["pending_replan"]["retry_internal_task_ids"] == [team_task_ids[1]]
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "retry_some"
    assert team["metadata"]["last_parent_review_decision"]["policy_outcome"]["kind"] == "retryable_block"
    tasks = list_worker_team_tasks(conn, team_id)
    assert tasks[0]["status"] == "succeeded"
    assert tasks[1]["status"] == "failed"
    assert tasks[1]["worker_subloop_id"] == failed_subloop_id
    assert tasks[1]["blocker"] == "missing evidence"
    assert get_task(conn, task_id)["status"] == "ready"


def test_apply_worker_team_parent_review_continue_some_appends_same_slice_without_replan(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Finished slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(
                title="Inspect slice",
                goal="Inspect the current implementation.",
                owned_paths=["pkg"],
                acceptance_criteria=["findings reported"],
                metadata={"estimated_writes": 0},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        blocker="read_file request limit exceeded after focused read attempts",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")

    review = apply_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "continue_some"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert "pending_replan" not in team["metadata"]
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "continue_some"
    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in tasks] == ["succeeded", "skipped", "pending"]
    assert tasks[2]["title"] == "Inspect slice continuation"
    assert tasks[2]["metadata"]["continued_from_worker_team_task_id"] == team_task_ids[1]
    assert tasks[2]["metadata"]["max_read_file_requests"] == MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS
    assert get_task(conn, task_id)["status"] == "ready"


def test_implementation_repair_overrides_verification_continuation_heuristic(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Repair broken implementation")
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Repair slice",
                goal="Repair the implementation contract.",
                owned_paths=["pkg"],
                acceptance_criteria=["the implementation contract is repaired"],
                metadata={
                    "estimated_writes": 0,
                    "task_intent": {
                        "task_kind": "implementation",
                        "deliverable_types": ["code_change"],
                        "requires_code_change": True,
                    },
                },
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=task_ids[0],
        status="failed",
        blocker="test command failed after an incomplete implementation",
    )

    _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=task_ids,
        review={
            "reason": "repair the implementation contract, then run focused validation",
            "retry_policies": {
                task_ids[0]: {
                    "blocker_type": "implementation_repair",
                    "mode": "implementation_repair",
                    "retryable": True,
                },
            },
        },
        actor="team_lead",
    )

    continuation = list_worker_team_tasks(conn, team_id)[1]
    metadata = continuation["metadata"]
    assert metadata["verification_only"] is False
    assert metadata["implementation_pressure"] is True
    assert metadata["estimated_writes"] == 1
    assert metadata["task_intent"]["requires_code_change"] is True
    assert continuation["goal"].startswith("Repair the implementation failure in this slice.")
    assert continuation["metadata"]["repair_failure"].startswith("test command failed")

    repair_task_id = continuation["id"]
    reused = _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=[repair_task_id],
        review={
            "reason": "retry the focused repair",
            "retry_policies": {
                repair_task_id: {
                    "blocker_type": "implementation_repair",
                    "mode": "implementation_repair",
                    "retryable": True,
                },
            },
        },
        actor="team_lead",
    )
    assert reused == [repair_task_id]
    assert len(list_worker_team_tasks(conn, team_id)) == 2


def test_continue_some_reuses_existing_continuation_task(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Retry continued documentation")
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Document CLI contract",
                goal="Document the CLI contract.",
                owned_paths=["README.md"],
                acceptance_criteria=["README documents the CLI contract"],
                metadata={"estimated_writes": 1},
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=task_ids[0],
        status="failed",
        blocker="documentation still needs review evidence",
    )
    first_continuation_ids = _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=task_ids,
        review={"reason": "continue documentation repair"},
        actor="team_lead",
    )
    continuation_id = first_continuation_ids[0]
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=continuation_id,
        status="failed",
        blocker="documentation still needs review evidence",
    )

    reused_ids = _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=[continuation_id],
        review={"reason": "continue documentation repair again"},
        actor="team_lead",
    )

    tasks = list_worker_team_tasks(conn, team_id)
    assert reused_ids == [continuation_id]
    assert len(tasks) == 2
    assert tasks[1]["status"] == "pending"
    assert tasks[1]["worker_subloop_id"] is None
    assert not any("continuation continuation" in task["title"] for task in tasks)
    assert list_worker_team_tasks(conn, team_id)[1]["status"] == "pending"


def test_apply_worker_team_parent_review_retry_all_reopens_only_failed_slices(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Failed slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Unstarted slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    failed_subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_ids[0]},
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="failed",
        worker_subloop_id=failed_subloop_id,
        blocker="missing evidence",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_all")

    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert team["metadata"]["last_parent_review_decision"]["retry_internal_task_ids"] == [team_task_ids[0]]
    assert team["metadata"]["pending_replan"]["retry_internal_task_ids"] == [team_task_ids[0]]
    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in tasks] == ["failed", "pending"]
    assert tasks[0]["worker_subloop_id"] == failed_subloop_id


def test_dispatch_replans_parent_review_retry_before_running_replacement_slice(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Finished slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Broad stalled slice", goal="Do too much at once.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="failed", blocker="too broad")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")
    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_some")
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Narrow retry slice",
                    "goal": "Retry only the narrow remaining work.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["second done"],
                    "test_expectations": [regression_coverage_command_text()],
                    "dependencies": ["Finished slice"],
                    "assigned_role": "worker",
                    "estimated_reads": 1,
                    "estimated_writes": 1,
                    "split_reason": "Replaces the broad stalled slice with one narrow task.",
                    "parallel_group": "retry",
                }
            ]
        }
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    assert len(team_lead.requests) == 1
    assert json.loads(team_lead.requests[0].prompt)["instruction"].startswith("Replan only the remaining stalled")
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert "pending_replan" not in team["metadata"]
    assert team["metadata"]["replan_history"][0]["status"] == "completed"
    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["title"] for task in tasks] == ["Finished slice", "Broad stalled slice", "Narrow retry slice"]
    assert [task["status"] for task in tasks] == ["succeeded", "skipped", "succeeded"]
    assert tasks[2]["metadata"]["replanned"] is True
    assert tasks[2]["metadata"]["replan_retry_internal_task_ids"] == [team_task_ids[1]]


def test_second_parent_retry_reuses_slice_without_another_model_replan(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Retry bounded task")
    team_id = create_worker_team(conn, config, task_id=task_id)
    internal_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[WorkerTeamTaskSpec(title="Failed slice", goal="Retry it.", owned_paths=["pkg"], acceptance_criteria=["done"])],
    )[0]
    complete_worker_team_task(conn, config, worker_team_task_id=internal_id, status="failed", blocker="validation failed")
    worker_team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=team_id,
        metadata_json=json.dumps(
            {
                "replan_history": [{"status": "completed", "replacement_task_ids": ["previous"]}],
                "pending_replan": {
                    "retry_internal_task_ids": [internal_id],
                    "review": {"reason": "retry failed slice"},
                },
            },
        ),
    )

    class UnexpectedModelCall:
        def complete(self, request):
            raise AssertionError("second retry must not invoke the team lead model")

    replacement_ids = replan_worker_team_if_requested(
        conn,
        config,
        worker_team_id=team_id,
        team_lead_client=UnexpectedModelCall(),
    )

    assert len(replacement_ids) == 1
    tasks = list_worker_team_tasks(conn, team_id)
    assert tasks[0]["status"] == "skipped"
    assert tasks[0]["blocker"] == "continued by same-slice worker-team parent review"
    assert tasks[1]["metadata"]["continued_from_worker_team_task_id"] == internal_id


def test_dispatch_parallel_workers_uses_model_assisted_team_decomposition(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring", "extract handlers"],
    )
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Extract parser wiring",
                    "goal": "Move only parser registration into a focused module.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["extract parser wiring"],
                    "test_expectations": ["pytest tests/test_worker_dispatcher.py"],
                    "assigned_role": "cli_refactor_worker",
                },
                {
                    "title": "Extract handlers",
                    "goal": "Move only handlers after parser wiring is stable.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["extract handlers"],
                    "dependencies": ["Extract parser wiring"],
                    "assigned_role": "cli_refactor_worker",
                },
            ]
        }
    )
    worker = PromptEditingClient(config.root)

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: worker,
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    teams = list_worker_teams(conn, task_id=task_id)
    assert len(team_lead.requests) == 1
    assert teams[0]["metadata"]["decomposition_source"] == "model"
    invocation_id = teams[0]["metadata"]["decomposition_model_invocation_id"]
    invocation = get_model_invocation_result(conn, invocation_id)
    assert invocation["role"] == "team_lead"
    assert invocation["error_class"] == "none"
    invocation_trace = list_trace_events(conn, model_invocation_id=invocation_id)
    assert [event["event_type"] for event in invocation_trace] == [
        "model.invocation.requested",
        "model.invocation.started",
        "model.invocation.finished",
    ]
    assert {event["source"] for event in invocation_trace} == {"model.team_lead"}
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert [item["title"] for item in team_tasks] == ["Extract parser wiring", "Extract handlers"]
    assert team_tasks[0]["metadata"]["estimated_reads"] == 1
    assert team_tasks[0]["metadata"]["estimated_writes"] == 1
    assert team_tasks[0]["metadata"]["split_reason"] == "within worker read/write budget"
    assert team_tasks[0]["status"] == "succeeded"
    assert team_tasks[1]["status"] == "pending"
    assert result.task_results[0].worker_team_task_id == team_tasks[0]["id"]
    prompt_payload = json.loads(worker.requests[0].prompt)
    assert prompt_payload["task"]["title"] == "Extract parser wiring"
    assert prompt_payload["task"]["acceptance_criteria"] == ["extract parser wiring"]
    assert prompt_payload["plan"]["worker_effort_budget"]["estimated_reads"] == 1
    assert prompt_payload["plan"]["worker_effort_budget"]["estimated_writes"] == 1

    second = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: worker,
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert len(team_lead.requests) == 1
    assert second.task_results[0].worker_team_id == teams[0]["id"]
    assert second.task_results[0].worker_subloop_status == "succeeded"
    updated_team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert [item["status"] for item in updated_team_tasks] == ["succeeded", "succeeded"]
    completed_team = list_worker_teams(conn, task_id=task_id)[0]
    assert completed_team["metadata"]["final_result_status"] == "succeeded"
    assert completed_team["metadata"]["final_result_ref"]
    second_prompt_payload = json.loads(worker.requests[1].prompt)
    assert second_prompt_payload["task"]["title"] == "Extract handlers"
    assert second_prompt_payload["task"]["acceptance_criteria"] == ["extract handlers"]


def test_dispatch_parallel_workers_runs_independent_team_tasks_in_parallel(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring", "extract command handlers"],
    )
    team_lead = QueuedDecompositionClient(
        [
            {
                "team_packages": [
                    {
                        "title": "Extract parser wiring",
                        "goal": "Move parser wiring into a focused module.",
                        "owned_paths": ["pkg/parser"],
                        "acceptance_criteria": ["extract parser wiring"],
                        "team_lead_role": "cli_refactor_team_lead",
                        "estimated_worker_slices": 2,
                        "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                        "split_reason": "Parser wiring can be handled by one small team.",
                        "integration_notes": ["Parser package must keep CLI registration behavior stable."],
                        "coordination_risks": ["Parser and handler packages must preserve public CLI behavior."],
                    },
                    {
                        "title": "Extract command handlers",
                        "goal": "Move command handlers into a focused module.",
                        "owned_paths": ["pkg/handlers"],
                        "acceptance_criteria": ["extract command handlers"],
                        "team_lead_role": "cli_refactor_team_lead",
                        "estimated_worker_slices": 2,
                        "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                        "split_reason": "Handler extraction is independent once CLI contract is preserved.",
                        "integration_notes": ["Handler package must integrate with parser package through CLI tests."],
                        "coordination_risks": ["Parser and handler packages must preserve public CLI behavior."],
                    },
                ],
                "rationale": "Parser and handler paths can run in separate teams.",
            },
            {
                "internal_tasks": [
                    {
                        "title": "Move parser registration",
                        "goal": "Move only parser registration into the parser package.",
                        "owned_paths": ["pkg/parser"],
                        "acceptance_criteria": ["extract parser wiring"],
                        "assigned_role": "parser_worker",
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                        "split_reason": "One parser slice.",
                    }
                ]
            },
            {
                "internal_tasks": [
                    {
                        "title": "Move command handlers",
                        "goal": "Move only command handlers into the handlers package.",
                        "owned_paths": ["pkg/handlers"],
                        "acceptance_criteria": ["extract command handlers"],
                        "assigned_role": "handler_worker",
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                        "split_reason": "One handler slice.",
                    }
                ]
            },
        ]
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=2,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    teams = list_worker_teams(conn, task_id=task_id)
    team_tasks = [list_worker_team_tasks(conn, team["id"])[0] for team in teams]
    assert result.selected_task_ids == [task_id]
    assert len(team_lead.requests) >= 1
    assert json.loads(team_lead.requests[0].prompt)["output_contract"].keys() == {
        "rationale",
        "shared_invariants",
        "integration_plan",
        "team_packages",
    }
    assert len(teams) == 2
    assert len(result.task_results) == 2
    assert [task_result.worker_subloop_status for task_result in result.task_results] == [
        "succeeded",
        "succeeded",
    ], [task_result.error for task_result in result.task_results]
    assert [task_result.worker_team_task_id for task_result in result.task_results] == [
        team_tasks[0]["id"],
        team_tasks[1]["id"],
    ]
    assert [item["status"] for item in team_tasks] == ["succeeded", "succeeded"]
    node_sources = [
        event["source"]
        for event in list_trace_events(conn, event_type="node.started")
        if event["source"].startswith("worker_team_task.")
    ]
    assert node_sources.count("worker_team_task.execute_worker_subloop") == 2
    assert node_sources.count("worker_team_task.record_team_result") == 2
    trace_events = list_trace_events(conn, task_id=task_id)
    engineering_plan_traces = [
        event
        for event in trace_events
        if event["source"] == "model.engineering_lead"
        and event["metadata"].get("operation") == "engineering_team_plan"
    ]
    assert [event["event_type"] for event in engineering_plan_traces].count("model.invocation.requested") == 1
    assert [event["event_type"] for event in engineering_plan_traces].count("model.invocation.started") == 1
    assert [event["event_type"] for event in engineering_plan_traces].count("model.invocation.finished") == 1
    assert len({event["model_invocation_id"] for event in engineering_plan_traces}) == 1
    package_decomposition_traces = [
        event
        for event in trace_events
        if event["source"] == "model.team_lead"
        and event["metadata"].get("operation") == "worker_team_package_decomposition"
    ]
    assert [event["event_type"] for event in package_decomposition_traces].count("model.invocation.requested") == 2
    assert [event["event_type"] for event in package_decomposition_traces].count("model.invocation.started") == 2
    assert [event["event_type"] for event in package_decomposition_traces].count("model.invocation.finished") == 2
    parallel_event_types = [event["event_type"] for event in trace_events if event["event_type"].startswith("parallel.")]
    assert parallel_event_types.count("parallel.group.started") == 1
    assert parallel_event_types.count("parallel.group.join.started") == 1
    assert parallel_event_types.count("parallel.branch.started") == 2
    assert parallel_event_types.count("parallel.branch.finished") == 2
    assert parallel_event_types.count("parallel.group.join.finished") == 1
    graph_run_ids = {event["graph_run_id"] for event in trace_events if event["event_type"].startswith("parallel.")}
    assert len(graph_run_ids) == 1
    assert [team["status"] for team in teams] == ["succeeded", "succeeded"]
    assert [task["title"] for task in team_tasks] == [
        "Move parser registration",
        "Move command handlers",
    ]
    plan = conn.execute("SELECT * FROM engineering_team_plans WHERE task_id = ?", (task_id,)).fetchone()
    assert plan["status"] == "succeeded"
    plan_metadata = json.loads(plan["metadata"])
    ledger = plan_metadata["coordination_ledger"]
    assert ledger["parent_title"] == "Refactor package"
    assert ledger["parent_objective"] == "Update pkg"
    assert ledger["worker_sizing_budget"]["max_reads_per_worker_slice"] == DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK
    assert ledger["worker_sizing_budget"]["max_writes_per_worker_slice"] == DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK
    assert ledger["shared_invariants"] == ["Parser and handler packages must preserve public CLI behavior."]
    assert [package["status"] for package in ledger["packages"]] == ["succeeded", "succeeded"]
    assert {package["worker_team_id"] for package in ledger["packages"]} == {team["id"] for team in teams}
    assert all(package["result_ref"] for package in ledger["packages"])
    assert len(ledger["completed_evidence"]) == 2
    assert ledger["unresolved_blockers"] == []
    packages = conn.execute(
        "SELECT title, status, worker_team_id, metadata FROM engineering_team_plan_packages WHERE engineering_team_plan_id = ? ORDER BY sequence",
        (plan["id"],),
    ).fetchall()
    assert [package["status"] for package in packages] == ["succeeded", "succeeded"]
    assert {package["worker_team_id"] for package in packages} == {team["id"] for team in teams}
    first_package_metadata = json.loads(packages[0]["metadata"])
    assert first_package_metadata["estimated_worker_slices"] == 2
    assert first_package_metadata["split_reason"] == "Parser wiring can be handled by one small team."
    assert [team["metadata"]["decomposition_source"] for team in teams] == ["model_package", "model_package"]
    assert [task["metadata"]["package_title"] for task in team_tasks] == [
        "Extract parser wiring",
        "Extract command handlers",
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_dispatch_parallel_workers_async_runs_independent_team_tasks(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring", "extract command handlers"],
    )
    team_lead = QueuedDecompositionClient(
        [
            {
                "team_packages": [
                    {
                        "title": "Extract parser wiring",
                        "goal": "Move parser wiring into a focused module.",
                        "owned_paths": ["pkg/parser"],
                        "acceptance_criteria": ["extract parser wiring"],
                        "team_lead_role": "cli_refactor_team_lead",
                        "estimated_worker_slices": 2,
                        "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                        "split_reason": "Parser wiring can be handled by one small team.",
                        "integration_notes": ["Parser package must keep CLI registration behavior stable."],
                        "coordination_risks": ["Parser and handler packages must preserve public CLI behavior."],
                    },
                    {
                        "title": "Extract command handlers",
                        "goal": "Move command handlers into a focused module.",
                        "owned_paths": ["pkg/handlers"],
                        "acceptance_criteria": ["extract command handlers"],
                        "team_lead_role": "cli_refactor_team_lead",
                        "estimated_worker_slices": 2,
                        "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                        "split_reason": "Handler extraction is independent once CLI contract is preserved.",
                        "integration_notes": ["Handler package must integrate with parser package through CLI tests."],
                        "coordination_risks": ["Parser and handler packages must preserve public CLI behavior."],
                    },
                ],
                "rationale": "Parser and handler paths can run in separate teams.",
            },
            {
                "internal_tasks": [
                    {
                        "title": "Move parser registration",
                        "goal": "Move only parser registration into the parser package.",
                        "owned_paths": ["pkg/parser"],
                        "acceptance_criteria": ["extract parser wiring"],
                        "assigned_role": "parser_worker",
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                        "split_reason": "One parser slice.",
                    }
                ]
            },
            {
                "internal_tasks": [
                    {
                        "title": "Move command handlers",
                        "goal": "Move only command handlers into the handlers package.",
                        "owned_paths": ["pkg/handlers"],
                        "acceptance_criteria": ["extract command handlers"],
                        "assigned_role": "handler_worker",
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                        "split_reason": "One handler slice.",
                    }
                ]
            },
        ]
    )

    result = asyncio.run(
        dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=lambda: AsyncPromptEditingClient(config.root),
            team_lead_client_factory=lambda: team_lead,
            task_ids=[task_id],
            max_workers=2,
            isolate_worktrees=False,
            enforce_tool_loop=False,
        )
    )

    teams = list_worker_teams(conn, task_id=task_id)
    team_tasks = [list_worker_team_tasks(conn, team["id"])[0] for team in teams]
    assert result.selected_task_ids == [task_id]
    assert len(team_lead.requests) >= 1
    assert len(teams) == 2
    assert len(result.task_results) == 2
    assert [task_result.worker_subloop_status for task_result in result.task_results] == ["succeeded", "succeeded"]
    assert [task_result.worker_team_task_id for task_result in result.task_results] == [
        team_tasks[0]["id"],
        team_tasks[1]["id"],
    ]
    assert [item["status"] for item in team_tasks] == ["succeeded", "succeeded"]
    assert get_sprint_worker_run(conn, result.sprint_worker_run_id)["metadata"] == {
        "mode": "async_parallel_dispatch",
        "execution_mode": "async",
    }
    trace_events = list_trace_events(conn, task_id=task_id)
    assert any(event["source"] == "worker_dispatcher.async_parallel_team_assignments" for event in trace_events)
    assert any(event["source"] == "worker_dispatcher.async_worker_team_branch" for event in trace_events)
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_dispatch_parallel_workers_async_runs_supervised_tool_loop(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    worker = AsyncPromptToolRequestClient()

    result = asyncio.run(
        dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=lambda: worker,
            team_lead_client_factory=lambda: PromptDecompositionClient(),
            task_ids=[task_id],
            max_workers=1,
            isolate_worktrees=False,
            enforce_tool_loop=True,
        )
    )

    assert result.selected_task_ids == [task_id]
    assert len(result.task_results) == 1
    task_result = result.task_results[0]
    assert task_result.worker_subloop_status == "succeeded"
    assert task_result.changed_files == ["pkg/module.py"]
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "VALUE = 'Task one'\n"
    assert get_sprint_worker_run(conn, result.sprint_worker_run_id)["metadata"]["execution_mode"] == "async"
    run = get_worker_run(conn, task_result.worker_run_id)
    assert len(run["tool_request_ids"]) == 1
    tool_events = [
        event
        for event in list_trace_events(conn, tool_execution_id=run["tool_request_ids"][0])
        if event["event_type"].startswith("tool.execution.")
    ]
    assert [event["metadata"]["execution_mode"] for event in tool_events] == ["async", "async"]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_dispatch_parallel_workers_async_runs_supervised_tools_for_non_overlapping_tasks(conn, config):
    _copy_worker_prompt(config)
    task_one = _ready_task(conn, config, "pkg_one", "Task one")
    task_two = _ready_task(conn, config, "pkg_two", "Task two")

    result = asyncio.run(
        dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=AsyncPromptToolRequestClient,
            team_lead_client_factory=PromptDecompositionClient,
            task_ids=[task_one, task_two],
            max_workers=2,
            isolate_worktrees=False,
            enforce_tool_loop=True,
        )
    )

    assert result.selected_task_ids == [task_one, task_two]
    assert result.skipped_tasks == []
    assert [task_result.worker_subloop_status for task_result in result.task_results] == ["succeeded", "succeeded"]
    assert [task_result.changed_files for task_result in result.task_results] == [
        ["pkg_one/module.py"],
        ["pkg_two/module.py"],
    ]
    assert (config.root / "pkg_one" / "module.py").read_text(encoding="utf-8") == "VALUE = 'Task one'\n"
    assert (config.root / "pkg_two" / "module.py").read_text(encoding="utf-8") == "VALUE = 'Task two'\n"
    assert list_locks(conn) == []
    for task_result in result.task_results:
        run = get_worker_run(conn, task_result.worker_run_id)
        assert len(run["tool_request_ids"]) == 1
        tool_events = [
            event
            for event in list_trace_events(conn, tool_execution_id=run["tool_request_ids"][0])
            if event["event_type"].startswith("tool.execution.")
        ]
        assert [event["metadata"]["execution_mode"] for event in tool_events] == ["async", "async"]
    assert get_task(conn, task_one)["status"] == "needs_review"
    assert get_task(conn, task_two)["status"] == "needs_review"


def test_dispatch_parallel_workers_fails_when_team_decomposition_is_invalid(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["first slice", "second slice"],
    )
    team_lead = DecompositionClient({"internal_tasks": [{"title": "Unsafe", "goal": "Edit elsewhere", "owned_paths": ["other"]}]})

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].worker_run_id is None
    assert result.task_results[0].error is not None
    assert "team lead decomposition failed validation" in result.task_results[0].error
    assert get_task(conn, task_id)["status"] == "blocked"
    assert list_worker_teams(conn, task_id=task_id) == []
    assert any(
        event["event_type"] == "task.blocked_by_decomposition_validation"
        and event["target_id"] == task_id
        for event in list_events(conn, limit=20)
    )


def test_team_decomposition_rejects_file_location_only_worker_tasks(conn, config):
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Assess backend maintainability",
        acceptance_criteria=["backend risks are understood"],
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Locate backend files",
                        "goal": "Find the files and module paths involved in backend parsing.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["list exact file paths"],
                        "estimated_reads": 0,
                        "estimated_writes": 0,
                        "task_kind": "file_location",
                        "scope_kind": "file_location_only",
                    }
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert specs is None
    assert error is not None
    assert "file-location-only" in error
    assert "task intent metadata" in error


def test_team_decomposition_allows_discovery_only_slice_for_analysis_parent(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Analysis Dispatch Project", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Run README/MVP Gap Audit",
            goal=(
                "Audit the current implementation as an analysis-only worker result. "
                "Do not modify repository files. Submit an analysis_report/no_change_decision."
            ),
            owner_role="platform",
            owned_paths=["."],
            acceptance_criteria=["analysis result references concrete files"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps({
            "internal_tasks": [
                {
                    "title": "Audit current implementation",
                    "goal": "Read docs and code and submit an analysis report.",
                    "owned_paths": ["."],
                    "acceptance_criteria": ["report lists satisfied and missing requirements"],
                    "test_expectations": ["npm test"],
                    "task_kind": "audit",
                    "deliverable_types": ["analysis_report", "no_change_decision"],
                    "estimated_reads": 4,
                    "estimated_writes": 0,
                    "requires_code_change": False,
                    "requires_discovery": True,
                    "scope_kind": "analysis_slice",
                }
            ]
        }),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert error is None
    assert specs is not None
    assert specs[0].metadata["task_intent"]["audit_or_report"] is True
    assert specs[0].metadata["task_intent"]["requires_implementation"] is False


def test_dispatch_parallel_workers_rejects_oversized_team_decomposition_slice(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["split a broad implementation into bounded worker slices"],
    )
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Oversized slice",
                    "goal": "Touch too much code in one worker task.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["broad implementation is complete"],
                    "estimated_reads": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK + 1,
                    "estimated_writes": 1,
                    "split_reason": "Still too broad.",
                }
            ]
        }
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].worker_run_id is None
    assert result.task_results[0].error is not None
    assert "estimated_reads exceeds max_reads_per_worker" in result.task_results[0].error
    assert list_worker_teams(conn, task_id=task_id) == []


def test_dispatch_parallel_workers_retries_discovery_only_slice_for_refactor_parent(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring into a focused module"],
    )
    team_lead = QueuedDecompositionClient(
        [
            {
                "internal_tasks": [
                    {
                        "title": "Find parser candidate files",
                        "goal": "Locate files that may contain parser wiring.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["candidate files are identified"],
                        "estimated_reads": 4,
                        "estimated_writes": 0,
                    }
                ]
            },
            {
                "internal_tasks": [
                    {
                        "title": "Extract parser wiring",
                        "goal": "Inspect the parser wiring, decide the minimal extraction, and implement it or report a blocker.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["extract parser wiring into a focused module"],
                        "test_expectations": [regression_coverage_command_text()],
                        "estimated_reads": 4,
                        "estimated_writes": 1,
                        "split_reason": "Combines bounded inspection with implementation responsibility.",
                    }
                ]
            },
        ]
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    assert result.task_results[0].worker_run_id is not None
    assert len(team_lead.requests) == 2
    retry_prompt = json.loads(team_lead.requests[1].prompt)
    assert "validation_feedback" in retry_prompt
    assert "discovery-only" in retry_prompt["validation_feedback"]["reason"]
    team_tasks = list_worker_team_tasks(conn, result.task_results[0].worker_team_id)
    assert [task["title"] for task in team_tasks] == ["Extract parser wiring"]


def test_team_decomposition_allows_dependent_read_only_validation_slice(conn, config):
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring into a focused module"],
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Extract parser wiring",
                        "goal": "Inspect the parser wiring, decide the extraction, and implement it or report a blocker.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["extract parser wiring into a focused module"],
                        "test_expectations": [regression_coverage_command_text()],
                        "estimated_reads": 4,
                        "estimated_writes": 1,
                    },
                    {
                        "title": "Run final specs validation",
                        "goal": "Validate the implementation against the parent acceptance criteria.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["full specs pass"],
                        "test_expectations": [regression_coverage_command_text()],
                        "dependencies": ["Extract parser wiring"],
                        "estimated_reads": 2,
                        "estimated_writes": 0,
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert error is None
    assert specs is not None
    assert [spec.title for spec in specs] == ["Extract parser wiring", "Run final specs validation"]


def test_team_decomposition_moves_regression_specs_after_implementation(conn, config):
    _copy_worker_prompt(config)
    (config.root / "invoice_math").mkdir(parents=True, exist_ok=True)
    (config.root / "specs").mkdir(parents=True, exist_ok=True)
    project = conn.execute("SELECT id FROM projects LIMIT 1").fetchone()
    project_id = (
        project["id"]
        if project is not None
        else create_project(conn, config, ProjectCreate("Dispatch Project", "Desc", str(config.root)))
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Fix invoice discount bug",
            goal="Fix invoice discount behavior.",
            owner_role="platform",
            owned_paths=["invoice_math", "specs"],
            acceptance_criteria=["percentage discounts use percent-of-subtotal math"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    conn.commit()
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Add Discount Regression Specs",
                        "goal": "Add or update focused pytest coverage for invoice discount behavior.",
                        "owned_paths": ["specs"],
                        "acceptance_criteria": ["percentage discount tests assert percent-of-subtotal math"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 4,
                        "estimated_writes": 1,
                        "split_reason": "This slice is limited to regression coverage.",
                    },
                    {
                        "title": "Fix Discount Calculation",
                        "goal": "Update the invoice math implementation so percentage discounts subtract subtotal multiplied by percentage.",
                        "owned_paths": ["invoice_math"],
                        "acceptance_criteria": ["percentage discounts use percent-of-subtotal math"],
                        "test_expectations": ["python -m pytest specs"],
                        "dependencies": ["Add Discount Regression Specs"],
                        "estimated_reads": 5,
                        "estimated_writes": 2,
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert error is None
    assert specs is not None
    assert [spec.title for spec in specs] == ["Fix Discount Calculation", "Add Discount Regression Specs"]
    assert specs[1].dependencies == ["Fix Discount Calculation"]
    assert specs[1].metadata["order_normalized"] is True


def test_team_decomposition_moves_foundational_model_slice_before_consumers(conn, config):
    task_id = _ready_task(
        conn,
        config,
        "todo_app",
        "Upgrade Todo CLI",
        acceptance_criteria=["due dates and priorities are supported"],
    )
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["python -m pytest specs"]), task_id))
    conn.commit()
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Add CLI Inputs For Due Date And Priority",
                        "goal": "Update add command flags for due and priority metadata.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["CLI accepts metadata flags"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 4,
                        "estimated_writes": 2,
                    },
                    {
                        "title": "Display And Sort Open Tasks",
                        "goal": "Render due dates and priority while sorting open tasks.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["list output is sorted"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 4,
                        "estimated_writes": 2,
                    },
                    {
                        "title": "Extend Task Model And Storage Compatibility",
                        "goal": "Extend the task model and JSON storage schema for due dates and priorities.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["task metadata is persisted"],
                        "test_expectations": ["python -m pytest specs"],
                        "dependencies": ["Add CLI Inputs For Due Date And Priority", "Display And Sort Open Tasks"],
                        "estimated_reads": 4,
                        "estimated_writes": 2,
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=5,
    )

    assert error is None
    assert specs is not None
    assert [spec.title for spec in specs] == [
        "Extend Task Model And Storage Compatibility",
        "Add CLI Inputs For Due Date And Priority",
        "Display And Sort Open Tasks",
        "Run Parent Acceptance Validation",
    ]
    assert specs[0].dependencies == []
    assert specs[1].dependencies == ["Extend Task Model And Storage Compatibility"]
    assert specs[2].dependencies == ["Extend Task Model And Storage Compatibility"]
    assert [spec.metadata["validation_scope"] for spec in specs] == [
        "deferred_parent",
        "deferred_parent",
        "deferred_parent",
        "parent",
    ]
    assert specs[3].title == "Run Parent Acceptance Validation"
    assert specs[3].dependencies == [
        "Extend Task Model And Storage Compatibility",
        "Add CLI Inputs For Due Date And Priority",
        "Display And Sort Open Tasks",
    ]


def test_team_decomposition_reserves_parent_validation_when_model_fills_task_cap(conn, config):
    task_id = _ready_task(
        conn,
        config,
        "todo_app",
        "Upgrade Todo CLI",
        acceptance_criteria=["metadata works", "filters work"],
    )
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["python -m pytest specs"]), task_id))
    conn.commit()
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": f"Implementation Slice {index}",
                        "goal": "Implement part of the requested behavior.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["part works"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 3,
                        "estimated_writes": 2,
                    }
                    for index in range(1, 5)
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert error is None
    assert specs is not None
    assert len(specs) == 4
    assert specs[-1].title == "Run Parent Acceptance Validation"
    assert specs[-1].metadata["validation_scope"] == "parent"
    assert specs[-1].dependencies == ["Implementation Slice 1", "Implementation Slice 2", "Implementation Slice 3"]


def test_team_decomposition_stamps_model_authored_parent_validation_scope(conn, config):
    task_id = _ready_task(conn, config, "todo_app", "Upgrade Todo CLI")
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["python -m pytest specs"]), task_id))
    conn.commit()
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Implement Todo Upgrade",
                        "goal": "Implement todo app changes.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["behavior works"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 4,
                        "estimated_writes": 2,
                    },
                    {
                        "title": "Validate Todo CLI Upgrade",
                        "goal": "Run the parent task acceptance validation.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["parent tests pass"],
                        "test_expectations": ["python -m pytest specs"],
                        "dependencies": ["Implement Todo Upgrade"],
                        "estimated_reads": 2,
                        "estimated_writes": 0,
                        "task_kind": "validation",
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=5,
    )

    assert error is None
    assert specs is not None
    assert specs[1].metadata["validation_scope"] == "parent"


def test_team_decomposition_drops_forbidden_inline_eval_test_expectations(conn, config):
    task_id = _ready_task(
        conn,
        config,
        "expense_splitter",
        "Create expense splitter",
        acceptance_criteria=["package imports"],
    )
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["python -m pytest specs"]), task_id))
    conn.commit()
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Create Library API Foundation",
                        "goal": "Create the package foundation and public imports.",
                        "owned_paths": ["expense_splitter"],
                        "acceptance_criteria": ["package imports"],
                        "test_expectations": [
                            'python -c "import expense_splitter"',
                            "python - <<'PY'\nimport expense_splitter\nprint(expense_splitter.__all__)\nPY",
                        ],
                        "estimated_reads": 2,
                        "estimated_writes": 2,
                    }
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=5,
    )

    assert error is None
    assert specs is not None
    assert specs[0].test_expectations == []


def test_dispatch_parallel_workers_orders_forward_team_decomposition_dependency(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["first slice", "second slice"],
    )
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "First slice",
                    "goal": "Implement the first slice.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["first slice"],
                    "dependencies": ["Second slice"],
                },
                {
                    "title": "Second slice",
                    "goal": "Implement the second slice.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["second slice"],
                },
            ]
        }
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    teams = list_worker_teams(conn, task_id=task_id)
    assert len(teams) == 1
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert [task["title"] for task in team_tasks] == ["Second slice", "First slice"]
    assert team_tasks[0]["status"] == "succeeded"


def test_dispatch_parallel_workers_consolidates_blocked_team_task_before_escalation(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Refactor package", acceptance_criteria=["blocked slice"])
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Blocked slice",
                    "goal": "Attempt work that discovers a scoped blocker.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["blocked slice"],
                    "assigned_role": "cli_refactor_worker",
                }
            ]
        }
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=StructuredBlockerClient,
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    team = list_worker_teams(conn, task_id=task_id)[0]
    team_task = list_worker_team_tasks(conn, team["id"])[0]
    subloop = get_worker_subloop(conn, result.task_results[0].worker_subloop_id)
    consolidation = team["metadata"]["blocker_consolidation"]
    artifact_row = conn.execute(
        "SELECT content_ref FROM artifacts WHERE id = ?",
        (consolidation["artifact_id"],),
    ).fetchone()
    payload = json.loads(read_artifact(config, artifact_row["content_ref"]))

    assert result.task_results[0].worker_subloop_status == "blocked"
    assert team["status"] == "blocked"
    assert team_task["status"] == "blocked"
    assert "missing owned path" in team_task["blocker"]
    assert consolidation["status"] == "blocked"
    assert consolidation["blocked_internal_task_ids"] == [team_task["id"]]
    assert payload["blocked_internal_tasks"][0]["id"] == team_task["id"]
    assert payload["blocked_internal_tasks"][0]["result_ref"] == team_task["result_ref"]
    assert subloop["metadata"]["escalation"]["recommended_next_action"] == "worker_team_blocker_consolidation"
    assert subloop["metadata"]["escalation"]["worker_team_blocker_consolidation_ref"] == consolidation["artifact_id"]


def test_dispatch_parallel_workers_persists_failed_child_retry_subloop(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    client = AlwaysIncompleteClient(config.root)

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: client,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    subloop_id = result.task_results[0].worker_subloop_id
    assert subloop_id is not None
    assert result.task_results[0].worker_subloop_status == "failed"
    assert get_worker_subloop(conn, subloop_id)["status"] == "failed"
    assert [attempt["status"] for attempt in list_worker_attempts(conn, subloop_id)] == [
        "retry_requested",
        "retry_requested",
        "retry_requested",
    ]


def test_dispatch_parallel_workers_skips_overlapping_task_scope(conn, config):
    _copy_worker_prompt(config)
    task_one = _ready_task(conn, config, "pkg", "Task one")
    task_two = _ready_task(conn, config, "pkg/sub", "Task two")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_one, task_two],
        max_workers=2,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.selected_task_ids == [task_one]
    assert [(task.task_id, task.reason) for task in result.skipped_tasks] == [
        (task_two, "owned paths overlap with selected task")
    ]
    assert get_task(conn, task_one)["status"] == "needs_review"
    assert get_task(conn, task_two)["status"] == "ready"


def test_dispatch_parallel_workers_skips_locked_paths(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    acquire_lock(conn, "worker:path:pkg", "other-dispatcher")
    conn.commit()

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.selected_task_ids == []
    assert result.task_results == []
    assert result.skipped_tasks[0].task_id == task_id
    assert result.skipped_tasks[0].reason == "owned path is locked: pkg"
    assert get_task(conn, task_id)["status"] == "ready"
    sprint_run = get_sprint_worker_run(conn, result.sprint_worker_run_id)
    assert sprint_run["status"] == "completed"
    assert sprint_run["selected_task_ids"] == []
    assert sprint_run["skipped_tasks"][0]["task_id"] == task_id


def test_dispatch_parallel_workers_records_failed_sprint_worker_run(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")

    def failing_factory():
        raise RuntimeError("client unavailable")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=failing_factory,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error == "RuntimeError: client unavailable"
    sprint_run = get_sprint_worker_run(conn, result.sprint_worker_run_id)
    assert sprint_run["status"] == "failed"
    assert sprint_run["task_results"][0]["error"] == "RuntimeError: client unavailable"


def test_sprint_worker_run_list_filters_and_validation(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )
    sprint_run = get_sprint_worker_run(conn, result.sprint_worker_run_id)

    assert [item["id"] for item in list_sprint_worker_runs(conn, status="completed")] == [
        result.sprint_worker_run_id
    ]
    assert [item["id"] for item in list_sprint_worker_runs(conn, project_id=sprint_run["project_id"])] == [
        result.sprint_worker_run_id
    ]

    try:
        list_sprint_worker_runs(conn, status="unknown")
    except ValueError as exc:
        assert "invalid sprint worker run status" in str(exc)
    else:
        raise AssertionError("expected ValueError")

    try:
        get_sprint_worker_run(conn, "missing")
    except ValueError as exc:
        assert "sprint worker run not found" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_dispatch_parallel_workers_skips_unmerged_dependencies(conn, config):
    _copy_worker_prompt(config)
    dependency = _ready_task(conn, config, "dep", "Dependency")
    task_id = _ready_task(conn, config, "pkg", "Task one", dependencies=[dependency])

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.selected_task_ids == []
    assert result.skipped_tasks[0].reason == f"dependency task is not merged: {dependency}"


def test_dispatch_parallel_workers_ignores_lineage_source_task_dependencies(conn, config):
    _copy_worker_prompt(config)
    source_task_id = _ready_task(conn, config, "dep", "Source task")
    task_id = _ready_task(conn, config, "pkg", "Task one", dependencies=[f"source_task:{source_task_id}"])

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.selected_task_ids == [task_id]
    assert result.skipped_tasks == []
    assert result.task_results[0].changed_files == ["pkg/module.py"]


def test_dispatch_parallel_workers_can_use_git_worktree_isolation(conn, config):
    _copy_worker_prompt(config)
    _init_git_repo(config.root)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    _git(config.root, "add", ".")
    _git(config.root, "commit", "-m", "baseline")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=True,
        enforce_tool_loop=False,
    )

    assert result.selected_task_ids == [task_id]
    assert result.task_results[0].changed_files == ["pkg/module.py"]
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "VALUE = 'Task one'\n"
    assert list_locks(conn) == []


def test_dispatch_does_not_mark_running_team_succeeded_when_no_internal_task_is_ready(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="First slice",
                goal="Do first slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["first slice done"],
            ),
            WorkerTeamTaskSpec(
                title="Second slice",
                goal="Do second slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["second slice done"],
                dependencies=["First slice"],
            ),
        ],
    )
    start_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0])

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error == "ValueError: worker team has a running internal task but no ready pending task"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["id"] == team_id
    assert team["status"] == "running"
    team_tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in team_tasks] == ["running", "pending"]


def test_dispatch_recovers_running_team_task_with_terminal_subloop(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    stale_team_id = create_worker_team(conn, config, task_id=task_id)
    stale_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=stale_team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Verify stale slice",
                goal="Verify stale slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["slice verified"],
            )
        ],
    )
    stale_subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": stale_team_id, "worker_team_task_id": stale_task_ids[0]},
    )
    start_worker_team_task(conn, config, worker_team_task_id=stale_task_ids[0])
    complete_worker_subloop(conn, config, worker_subloop_id=stale_subloop_id, status="failed")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    teams = list_worker_teams(conn, task_id=task_id)
    stale_team = next(team for team in teams if team["id"] == stale_team_id)
    retry_team = next(team for team in teams if team["id"] != stale_team_id)
    assert stale_team["status"] == "failed"
    assert retry_team["status"] == "succeeded"
    stale_task = list_worker_team_tasks(conn, stale_team_id)[0]
    assert stale_task["status"] == "failed"
    assert "Recovered stale running team task" in stale_task["blocker"]


def test_dispatch_recovers_stale_created_subloop_and_releases_path_lock(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Recover created subloop")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[WorkerTeamTaskSpec(title="Interrupted slice", goal="Run slice.", owned_paths=["pkg"], acceptance_criteria=["done"])],
    )[0]
    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_id},
    )
    start_worker_team_task(conn, config, worker_team_task_id=team_task_id)
    conn.execute("UPDATE worker_subloops SET started_at = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", subloop_id))
    conn.execute("UPDATE worker_team_tasks SET started_at = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", team_task_id))
    assert acquire_lock(conn, "worker:path:pkg", "orchestrator:parallel-dispatch") is True

    assert reconcile_terminal_running_team_tasks(conn, config, worker_team_id=team_id) is True
    recovered = list_worker_team_tasks(conn, team_id)[0]
    assert recovered["status"] == "blocked"
    assert "subloop" in recovered["blocker"]
    assert list_locks(conn) == []


def test_recovery_preserves_retry_requested_orphan_subloop(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Recover retryable orphan")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[WorkerTeamTaskSpec(title="Retry slice", goal="Retry slice.", owned_paths=["pkg"], acceptance_criteria=["done"])],
    )[0]
    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_id},
    )
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    attempt_id = record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=run_id)
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=attempt_id,
        status="retry_requested",
        critique="Retry with the corrected command.",
        actor="team_lead",
    )
    start_worker_team_task(conn, config, worker_team_task_id=team_task_id)
    conn.execute("UPDATE worker_subloops SET started_at = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", subloop_id))
    conn.execute("UPDATE worker_team_tasks SET started_at = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", team_task_id))

    assert reconcile_terminal_running_team_tasks(conn, config, worker_team_id=team_id) is True

    recovered = list_worker_team_tasks(conn, team_id)[0]
    assert recovered["status"] == "running"
    assert recovered["worker_subloop_id"] == subloop_id
    assert get_worker_subloop(conn, subloop_id)["status"] == "running"
    assert list_worker_attempts(conn, subloop_id)[0]["status"] == "retry_requested"


def test_dispatch_resumes_running_team_task_with_metadata_linked_subloop(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Resume slice",
                goal="Resume interrupted slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["slice resumed"],
            )
        ],
    )
    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_ids[0]},
    )
    prior_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    prior_attempt_id = record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=prior_run_id)
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=prior_attempt_id,
        status="retry_requested",
        critique="Provide passing test evidence.",
        actor="team_lead",
    )
    start_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0])

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    assert result.task_results[0].worker_subloop_id == subloop_id
    attempts = list_worker_attempts(conn, subloop_id)
    assert [attempt["status"] for attempt in attempts] == ["retry_requested", "succeeded"]
    team_task = list_worker_team_tasks(conn, team_id)[0]
    assert team_task["worker_subloop_id"] == subloop_id
    assert team_task["status"] == "succeeded"


def test_dispatch_resumes_created_team_task_subloop_with_no_attempts(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Resume unstarted slice",
                goal="Resume a slice whose subloop was created before dispatch stopped.",
                owned_paths=["pkg"],
                acceptance_criteria=["slice resumed from created subloop"],
            )
        ],
    )
    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_ids[0]},
    )
    start_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0])

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    assert result.task_results[0].worker_subloop_id == subloop_id
    team_task = list_worker_team_tasks(conn, team_id)[0]
    assert team_task["worker_subloop_id"] == subloop_id
    assert team_task["status"] == "succeeded"


def test_dispatch_finalizes_stale_failed_team_and_creates_retry_team(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    stale_team_id = create_worker_team(conn, config, task_id=task_id)
    stale_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=stale_team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Failed slice",
                goal="Do first slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["first slice done"],
            ),
            WorkerTeamTaskSpec(
                title="Dependent slice",
                goal="Do second slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["second slice done"],
                dependencies=["Failed slice"],
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=stale_task_ids[0],
        status="failed",
        blocker="local attempts exhausted",
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    teams = list_worker_teams(conn, task_id=task_id)
    stale_team = next(team for team in teams if team["id"] == stale_team_id)
    retry_team = next(team for team in teams if team["id"] != stale_team_id)
    assert stale_team["status"] == "failed"
    assert retry_team["status"] == "succeeded"
    assert result.task_results[0].worker_team_id == retry_team["id"]
    assert result.task_results[0].changed_files == ["pkg/module.py"]


def _ready_task(
    conn,
    config,
    owned_path: str,
    title: str,
    dependencies: list[str] | None = None,
    acceptance_criteria: list[str] | None = None,
) -> str:
    root = config.root / owned_path
    root.mkdir(parents=True, exist_ok=True)
    (root / "module.py").write_text("VALUE = None\n", encoding="utf-8")
    project = conn.execute("SELECT id FROM projects LIMIT 1").fetchone()
    if project is None:
        project_id = create_project(conn, config, ProjectCreate("Dispatch Project", "Desc", str(config.root)))
    else:
        project_id = project["id"]
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title=title,
            goal=f"Update {owned_path}",
            owner_role="platform",
            owned_paths=[owned_path],
            dependencies=dependencies or [],
            acceptance_criteria=acceptance_criteria or [f"{owned_path} is updated"],
            test_expectations=[],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    conn.commit()
    return task_id


def _init_git_repo(root: Path) -> None:
    _git(root, "init")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test User")


def _git(root: Path, *args: str) -> None:
    completed = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def _copy_worker_prompt(config):
    source_prompt = Path(__file__).resolve().parents[2] / "prompts" / "general_software_engineer.md"
    (config.prompts_dir / "general_software_engineer.md").write_text(
        source_prompt.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
