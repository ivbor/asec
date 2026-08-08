from asec.cli import build_parser


def test_database_status_cli_is_registered():
    parser = build_parser()
    args = parser.parse_args(["debug", "database", "status"])

    assert args.func.__name__ == "cmd_database_status"
