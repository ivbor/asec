import json

from asec.cli import build_parser
from asec.control.approvals import create_approval
from asec.control.capabilities import list_capabilities
from asec.control.models import ApprovalCreate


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


def test_capability_waiver_list_cli_outputs_task_waivers(conn, config, capsys):
    parser = build_parser()
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="capability_waiver",
            target_id="task-1",
            task_id="task-1",
            decision="approved",
            actor="operator",
            reason="allowed to implement",
            metadata={"capability": "pytest", "action": "implement_missing_capability"},
        ),
    )
    conn.commit()

    args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
            "capability",
            "waiver-list",
            "--task-id",
            "task-1",
        ]
    )
    args.func(args)

    output = capsys.readouterr().out
    assert '"target_type": "capability_waiver"' in output
    assert json.loads(json.loads(output)["metadata"]) == {
        "capability": "pytest",
        "action": "implement_missing_capability",
    }
