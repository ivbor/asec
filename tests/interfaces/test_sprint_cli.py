from asec.cli import build_parser


def test_sprint_plan_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "debug",
            "sprint",
            "plan",
            "create",
            "--project-id",
            "project-1",
            "--architecture-package-id",
            "package-1",
            "--architecture-revision-id",
            "revision-1",
            "--number",
            "1",
            "--goal",
            "Build sprint planning",
            "--capacity-budget",
            "one task",
            "--token-budget",
            "1000",
            "--actor",
            "planner",
        ]
    )
    list_args = parser.parse_args( ["debug", "sprint", "plan", "list", "--project-id", "project-1"])
    show_args = parser.parse_args( ["debug", "sprint", "plan", "show", "plan-1"])
    readiness_args = parser.parse_args( ["debug", "sprint", "plan", "readiness", "plan-1"])
    approve_args = parser.parse_args( ["debug", "sprint", "plan", "approve", "plan-1", "--actor", "lead", "--reason", "ok"])
    approve_for_execution_args = parser.parse_args(
        ["debug", "sprint", "plan", "approve-for-execution", "plan-1", "--actor", "lead", "--reason", "ok"]
    )

    assert create_args.func.__name__ == "cmd_sprint_plan_create"
    assert create_args.project_id == "project-1"
    assert create_args.architecture_package_id == "package-1"
    assert create_args.architecture_revision_id == "revision-1"
    assert create_args.number == 1
    assert create_args.goal == "Build sprint planning"
    assert create_args.capacity_budget == "one task"
    assert create_args.token_budget == 1000
    assert create_args.actor == "planner"
    assert list_args.func.__name__ == "cmd_sprint_plan_list"
    assert list_args.project_id == "project-1"
    assert show_args.func.__name__ == "cmd_sprint_plan_show"
    assert show_args.plan_id == "plan-1"
    assert readiness_args.func.__name__ == "cmd_sprint_plan_readiness"
    assert readiness_args.plan_id == "plan-1"
    assert approve_args.func.__name__ == "cmd_sprint_plan_approve"
    assert approve_args.actor == "lead"
    assert approve_args.reason == "ok"
    assert approve_for_execution_args.func.__name__ == "cmd_sprint_plan_approve_for_execution"
    assert approve_for_execution_args.plan_id == "plan-1"
    assert approve_for_execution_args.actor == "lead"
    assert approve_for_execution_args.reason == "ok"


def test_sprint_task_cli_is_registered():
    parser = build_parser()
    add_args = parser.parse_args(
        [
            "debug",
            "sprint",
            "task",
            "add",
            "--sprint-plan-id",
            "plan-1",
            "--project-id",
            "project-1",
            "--title",
            "Add CLI",
            "--goal",
            "Expose sprint flow",
            "--owner-role",
            "platform",
            "--owned-path",
            "asec/cli.py",
            "--acceptance",
            "commands parse",
            "--test",
            "pytest tests/interfaces/test_sprint_cli.py",
            "--team-boundary-id",
            "boundary-1",
            "--dependency",
            "plan exists",
            "--required-capability",
            "pytest",
            "--risk",
            "arg drift",
            "--actor",
            "planner",
        ]
    )
    list_args = parser.parse_args( ["debug", "sprint", "task", "list", "--sprint-plan-id", "plan-1"])
    promote_args = parser.parse_args( ["debug", "sprint", "task", "promote", "--sprint-plan-id", "plan-1", "--actor", "lead"])

    assert add_args.func.__name__ == "cmd_sprint_task_add"
    assert add_args.sprint_plan_id == "plan-1"
    assert add_args.project_id == "project-1"
    assert add_args.owned_path == ["asec/cli.py"]
    assert add_args.acceptance == ["commands parse"]
    assert add_args.test == ["pytest tests/interfaces/test_sprint_cli.py"]
    assert add_args.team_boundary_id == "boundary-1"
    assert add_args.dependency == ["plan exists"]
    assert add_args.required_capability == ["pytest"]
    assert add_args.risk == ["arg drift"]
    assert add_args.actor == "planner"
    assert list_args.func.__name__ == "cmd_sprint_task_list"
    assert list_args.sprint_plan_id == "plan-1"
    assert promote_args.func.__name__ == "cmd_sprint_task_promote"
    assert promote_args.actor == "lead"


def test_sprint_capability_check_cli_is_registered():
    parser = build_parser()
    args = parser.parse_args(
        [
            "debug",
            "sprint",
            "capability-check",
            "--sprint-plan-id",
            "plan-1",
            "--waive",
            "docker",
            "--actor",
            "planner",
        ]
    )

    assert args.func.__name__ == "cmd_sprint_capability_check"
    assert args.sprint_plan_id == "plan-1"
    assert args.waive == ["docker"]
    assert args.actor == "planner"
