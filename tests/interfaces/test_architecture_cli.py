from asec.cli import build_parser


def test_architecture_package_cli_is_registered():
    parser = build_parser()
    public_list_args = parser.parse_args(["architecture", "package", "list", "--project-id", "project-1"])
    create_args = parser.parse_args(
        [
            "debug",
            "architecture",
            "package",
            "create",
            "--project-id",
            "project-1",
            "--summary",
            "Package",
            "--stack-direction",
            "Python CLI",
            "--data-model-direction",
            "SQLite",
            "--api-boundary",
            "CLI to domain modules",
            "--testing-strategy",
            "pytest",
            "--security-assumption",
            "local supervised execution",
        ]
    )
    list_args = parser.parse_args( ["debug", "architecture", "package", "list", "--project-id", "project-1"])
    latest_args = parser.parse_args( ["debug", "architecture", "package", "latest", "--project-id", "project-1"])
    show_args = parser.parse_args( ["debug", "architecture", "package", "show", "package-1"])
    approve_args = parser.parse_args(
         ["debug", "architecture", "package", "approve", "package-1", "--actor", "lead", "--reason", "ready"]
    )
    approve_for_sprint_args = parser.parse_args(
         ["debug", "architecture", "package", "approve-for-sprint", "package-1", "--actor", "lead", "--reason", "ready"]
    )

    assert create_args.func.__name__ == "cmd_architecture_package_create"
    assert public_list_args.func.__name__ == "cmd_architecture_package_list"
    assert create_args.project_id == "project-1"
    assert create_args.api_boundary == ["CLI to domain modules"]
    assert create_args.security_assumption == ["local supervised execution"]
    assert list_args.func.__name__ == "cmd_architecture_package_list"
    assert list_args.project_id == "project-1"
    assert latest_args.func.__name__ == "cmd_architecture_package_latest"
    assert latest_args.project_id == "project-1"
    assert show_args.func.__name__ == "cmd_architecture_package_show"
    assert show_args.package_id == "package-1"
    assert approve_args.func.__name__ == "cmd_architecture_package_approve"
    assert approve_args.actor == "lead"
    assert approve_args.reason == "ready"
    assert approve_for_sprint_args.func.__name__ == "cmd_architecture_package_approve_for_sprint"
    assert approve_for_sprint_args.package_id == "package-1"
    assert approve_for_sprint_args.actor == "lead"
    assert approve_for_sprint_args.reason == "ready"


def test_architecture_adr_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "debug",
            "architecture",
            "adr",
            "create",
            "--project-id",
            "project-1",
            "--title",
            "Use SQLite",
            "--context",
            "Local state",
            "--decision",
            "Use SQLite",
            "--consequence",
            "Simple persistence",
            "--alternative",
            "JSON files",
            "--owner",
            "architect",
            "--status",
            "proposed",
        ]
    )
    list_args = parser.parse_args( ["debug", "architecture", "adr", "list", "--project-id", "project-1"])
    show_args = parser.parse_args( ["debug", "architecture", "adr", "show", "adr-1"])
    status_args = parser.parse_args( ["debug", "architecture", "adr", "status", "adr-1", "approved"])

    assert create_args.func.__name__ == "cmd_architecture_adr_create"
    assert create_args.project_id == "project-1"
    assert create_args.title == "Use SQLite"
    assert create_args.alternative == ["JSON files"]
    assert list_args.func.__name__ == "cmd_architecture_adr_list"
    assert list_args.project_id == "project-1"
    assert show_args.func.__name__ == "cmd_architecture_adr_show"
    assert show_args.decision_id == "adr-1"
    assert status_args.func.__name__ == "cmd_architecture_adr_status"
    assert status_args.decision_id == "adr-1"
    assert status_args.status == "approved"


def test_architecture_review_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "debug",
            "architecture",
            "review",
            "create",
            "--package-id",
            "package-1",
            "--reviewer-role",
            "engineering_lead",
            "--verdict",
            "request_changes",
            "--finding",
            "Testing strategy is vague",
            "--required-change",
            "Add integration test expectations",
            "--risk",
            "Weak verification",
            "--actor",
            "lead",
        ]
    )
    list_args = parser.parse_args( ["debug", "architecture", "review", "list", "--package-id", "package-1"])

    assert create_args.func.__name__ == "cmd_architecture_review_create"
    assert create_args.package_id == "package-1"
    assert create_args.reviewer_role == "engineering_lead"
    assert create_args.verdict == "request_changes"
    assert create_args.finding == ["Testing strategy is vague"]
    assert create_args.required_change == ["Add integration test expectations"]
    assert create_args.risk == ["Weak verification"]
    assert create_args.actor == "lead"
    assert list_args.func.__name__ == "cmd_architecture_review_list"
    assert list_args.package_id == "package-1"


def test_architecture_boundary_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "debug",
            "architecture",
            "boundary",
            "create",
            "--package-id",
            "package-1",
            "--name",
            "Platform",
            "--responsibility",
            "Control plane",
            "--owned-path",
            "asec",
            "--interface",
            "CLI",
            "--dependency",
            "pytest",
            "--risk",
            "Schema drift",
            "--actor",
            "lead",
        ]
    )
    list_args = parser.parse_args( ["debug", "architecture", "boundary", "list", "--package-id", "package-1"])

    assert create_args.func.__name__ == "cmd_architecture_boundary_create"
    assert create_args.package_id == "package-1"
    assert create_args.name == "Platform"
    assert create_args.responsibility == ["Control plane"]
    assert create_args.owned_path == ["asec"]
    assert create_args.interface == ["CLI"]
    assert create_args.dependency == ["pytest"]
    assert create_args.risk == ["Schema drift"]
    assert create_args.actor == "lead"
    assert list_args.func.__name__ == "cmd_architecture_boundary_list"
    assert list_args.package_id == "package-1"
