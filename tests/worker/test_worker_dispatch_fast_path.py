import asyncio

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task
from asec.worker.worker_dispatcher import dispatch_parallel_workers_async
from asec.worker.worker_teams import list_worker_team_tasks, list_worker_teams
from tests.worker.dispatcher_fakes import NoCallTeamLeadClient, PromptEditingClient
from tests.worker.dispatcher_helpers import copy_worker_prompt, create_ready_dispatch_task


def dispatch_parallel_workers(*args, **kwargs):
    return asyncio.run(dispatch_parallel_workers_async(*args, **kwargs))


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
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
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
    copy_worker_prompt(config)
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
    copy_worker_prompt(config)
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


def test_compact_upgrade_keeps_single_worker_fast_path_with_parallel_capacity(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "notes_app",
        "Upgrade Notes Search",
        acceptance_criteria=[
            "tag filtering works",
            "snippets are returned",
            "ranking is deterministic",
            "README documents usage",
        ],
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=NoCallTeamLeadClient,
        task_ids=[task_id],
        max_workers=2,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    teams = list_worker_teams(conn, task_id=task_id)
    assert teams[0]["metadata"]["decomposition_source"] == "direct_compact_task"
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert len(team_tasks) == 1
    assert team_tasks[0]["metadata"]["validation_scope"] == "parent"


def test_six_criterion_single_package_upgrade_uses_single_worker_fast_path(conn, config):
    copy_worker_prompt(config)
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
    copy_worker_prompt(config)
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


def test_compact_repair_follow_up_with_broader_owned_paths_uses_single_worker_fast_path(conn, config):
    copy_worker_prompt(config)
    project_id = create_project(conn, config, ProjectCreate("Release Follow-up", "Desc", str(config.root)))
    for path in ["scripts/team-d", "reports", "tests/platform", "tests/finance"]:
        (config.root / path).mkdir(parents=True, exist_ok=True)
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="S6-C3 follow-up: release packet gate validation repair",
            goal=(
                "Repair the release packet completeness validation path after a blocked worker-team slice. "
                "Replace denied or over-broad validation with approved repository validation and produce exact test evidence."
            ),
            owner_role="team_d_release_worker",
            owned_paths=[
                "scripts/team-d",
                "reports/release-packet-completeness.json",
                "reports/release-packet-completeness.md",
                "reports/team-d-sprint5-gui-demo-package.json",
                "tests/platform",
                "tests/finance",
            ],
            acceptance_criteria=[
                "release packet gate has deterministic passing evidence",
                "baseline changes stay limited to release packet surfaces",
                "worker result records changed files and exact tests run",
            ],
            test_expectations=["npm test"],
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
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert len(team_tasks) == 1
    assert team_tasks[0]["metadata"]["validation_scope"] == "parent"


def test_local_service_package_greenfield_uses_single_worker_fast_path(conn, config):
    copy_worker_prompt(config)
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
