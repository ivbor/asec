from asec.cli import build_parser
from asec.control.capabilities import list_capabilities


def test_capability_set_cli_persists_capability(conn, config, capsys):
    parser = build_parser()
    args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "capability",
            "set",
            "--project-id",
            "project-1",
            "--name",
            "pytest",
            "--kind",
            "local",
            "--status",
            "available",
        ]
    )

    args.func(args)

    cap_id = capsys.readouterr().out.strip()
    rows = list_capabilities(conn, "project-1")
    assert rows[0]["id"] == cap_id
    assert rows[0]["name"] == "pytest"
    assert rows[0]["status"] == "available"
