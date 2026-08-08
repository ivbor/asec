from asec.cli import build_parser


def test_requirements_history_cli_is_registered():
    parser = build_parser()
    args = parser.parse_args(["requirements", "history", "--project-id", "project-1"])
    assert args.project_id == "project-1"
    assert args.func.__name__ == "cmd_requirements_history"
