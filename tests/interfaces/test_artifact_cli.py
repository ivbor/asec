from __future__ import annotations

from asec.cli import build_parser


def test_artifact_cli_is_registered():
    parser = build_parser()

    check_args = parser.parse_args(["debug", "artifact", "check", "--project-id", "project-1", "--artifact-type", "summary"])
    repair_args = parser.parse_args(["debug", "artifact", "repair-context", "--project-id", "project-1", "--actor", "operator"])

    assert check_args.func.__name__ == "cmd_artifact_check"
    assert check_args.project_id == "project-1"
    assert check_args.artifact_type == "summary"
    assert repair_args.func.__name__ == "cmd_artifact_repair_context"
    assert repair_args.project_id == "project-1"
    assert repair_args.actor == "operator"
