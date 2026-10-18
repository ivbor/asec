from __future__ import annotations

from argparse import Namespace
import asyncio
import json

from asec.interfaces.cli import build_parser
from asec.interfaces.cli import tool_gaps as tool_gap_cli


def test_public_cli_registers_mcp_serve_command():
    parser = build_parser()

    args = parser.parse_args([
        "--sqlite",
        "mcp",
        "serve",
        "--actor",
        "operator",
        "--allow-generic-state-collection",
        "custom_collection",
    ])

    assert args.func.__name__ == "cmd_mcp_serve"
    assert args.sqlite is True
    assert args.actor == "operator"
    assert args.allow_generic_mutation_tools is False
    assert args.allow_generic_state_collection == ["custom_collection"]


def test_public_cli_mcp_serve_can_enable_generic_mutation_tools():
    parser = build_parser()

    args = parser.parse_args(["mcp", "serve", "--allow-generic-mutation-tools"])

    assert args.allow_generic_mutation_tools is True


def test_public_cli_registers_tool_gap_commands():
    parser = build_parser()

    proposed = parser.parse_args([
        "--sqlite",
        "tool-gap",
        "propose",
        "--project-id",
        "project-1",
        "--tool-name",
        "asec.custom.browser_probe",
        "--reason",
        "Need browser evidence.",
        "--capability",
        "browser_state",
        "--risk-note",
        "Requires approval.",
    ])
    listed = parser.parse_args(["tool-gap", "list", "--project-id", "project-1", "--status", "needs_operator_approval"])
    shown = parser.parse_args(["tool-gap", "show", "artifact-1"])
    approved = parser.parse_args(["tool-gap", "approve", "artifact-1", "--owned-path", "asec/tools"])
    rejected = parser.parse_args(["tool-gap", "reject", "artifact-1", "--reason", "Not needed"])
    implemented = parser.parse_args(["tool-gap", "mark-implemented", "artifact-1"])
    enabled = parser.parse_args(["tool-gap", "enable", "artifact-1"])
    disabled = parser.parse_args(["tool-gap", "disable", "artifact-1"])
    registry_list = parser.parse_args(["tool-gap", "registry", "list", "--project-id", "project-1", "--lifecycle-status", "enabled"])
    registry_show = parser.parse_args(["tool-gap", "registry", "show", "custom-tool-1"])
    registry_update = parser.parse_args([
        "tool-gap",
        "registry",
        "update",
        "custom-tool-1",
        "--entry-point",
        "asec.custom.browser_probe.v2",
        "--compatibility-json",
        "{\"mcp_tool\":\"asec.custom.browser_probe.v2\"}",
    ])

    assert proposed.func.__name__ == "cmd_tool_gap_propose"
    assert proposed.sqlite is True
    assert proposed.capability == ["browser_state"]
    assert proposed.risk_note == ["Requires approval."]
    assert listed.func.__name__ == "cmd_tool_gap_list"
    assert shown.func.__name__ == "cmd_tool_gap_show"
    assert approved.func.__name__ == "cmd_tool_gap_approve"
    assert approved.owned_path == ["asec/tools"]
    assert rejected.func.__name__ == "cmd_tool_gap_reject"
    assert implemented.func.__name__ == "cmd_tool_gap_mark_implemented"
    assert enabled.func.__name__ == "cmd_tool_gap_enable"
    assert disabled.func.__name__ == "cmd_tool_gap_disable"
    assert registry_list.func.__name__ == "cmd_tool_gap_registry_list"
    assert registry_list.lifecycle_status == "enabled"
    assert registry_show.func.__name__ == "cmd_tool_gap_registry_show"
    assert registry_update.func.__name__ == "cmd_tool_gap_registry_update"
    assert registry_update.compatibility_json == "{\"mcp_tool\":\"asec.custom.browser_probe.v2\"}"


def test_tool_gap_cli_prints_decoded_mcp_tool_result(monkeypatch, capsys):
    calls = {}

    class FakeConnectionScope:
        def __enter__(self):
            return "conn"

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeServer:
        def call_tool(self, tool_name, arguments):
            calls["tool_name"] = tool_name
            calls["arguments"] = arguments
            return {
                "content": [{"type": "text", "text": json.dumps({"ok": True, "tool": tool_name})}],
                "isError": False,
            }

    monkeypatch.setattr(tool_gap_cli, "config_from_args", lambda args: "config")
    monkeypatch.setattr(tool_gap_cli, "init_db", lambda config: None)
    monkeypatch.setattr(tool_gap_cli, "AppContext", lambda config: "app-context")
    monkeypatch.setattr(tool_gap_cli, "connection_scope", lambda config: FakeConnectionScope())
    monkeypatch.setattr(tool_gap_cli, "runtime_ports_from_context", lambda app_context, conn, actor: "ports")
    monkeypatch.setattr(tool_gap_cli, "AsecApplication", lambda ports: "app")
    monkeypatch.setattr(tool_gap_cli, "create_mcp_server", lambda app: FakeServer())

    asyncio.run(
        tool_gap_cli.cmd_tool_gap_list(Namespace(actor="operator", project_id="project-1", status="needs_operator_approval"))
    )

    assert calls == {
        "tool_name": "asec.tool_gap.list",
        "arguments": {"project_id": "project-1", "status": "needs_operator_approval"},
    }
    assert json.loads(capsys.readouterr().out) == {"ok": True, "tool": "asec.tool_gap.list"}
