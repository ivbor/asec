from __future__ import annotations

from argparse import Namespace
import json

from asec.interfaces.cli import build_parser
from asec.interfaces.cli import a2a as a2a_cli


def test_public_cli_registers_a2a_push_delivery_command():
    parser = build_parser()

    args = parser.parse_args([
        "--sqlite",
        "a2a",
        "deliver-push",
        "--actor",
        "delivery-worker",
        "--allow-host",
        "client.example",
        "--allow-host",
        "partner.example",
        "--shared-secret",
        "secret",
        "--limit",
        "25",
        "--timeout-seconds",
        "2.5",
    ])

    assert args.func.__name__ == "cmd_a2a_deliver_push"
    assert args.sqlite is True
    assert args.actor == "delivery-worker"
    assert args.allow_host == ["client.example", "partner.example"]
    assert args.shared_secret == "secret"
    assert args.limit == 25
    assert args.timeout_seconds == 2.5


def test_a2a_push_delivery_cli_requires_allowed_host():
    parser = build_parser()

    try:
        parser.parse_args(["a2a", "deliver-push"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("a2a deliver-push should require --allow-host")


def test_a2a_push_delivery_cli_wires_worker_without_real_network(monkeypatch, capsys):
    calls = {}

    class FakeConnection:
        def commit(self):
            calls["committed"] = True

    class FakeConnectionScope:
        def __enter__(self):
            return FakeConnection()

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeRun:
        def to_dict(self):
            return {"delivered": [{"push_id": "push-1", "delivered": True}], "failed": [], "skipped": []}

    class FakeWorker:
        def __init__(self, service, transport, *, shared_secret, max_deliveries):
            calls["worker"] = {
                "service": service,
                "transport": transport,
                "shared_secret": shared_secret,
                "max_deliveries": max_deliveries,
            }

        def deliver_pending(self):
            calls["delivered"] = True
            return FakeRun()

    def fake_service(app, *, allowed_push_hosts):
        calls["service"] = {"app": app, "allowed_push_hosts": allowed_push_hosts}
        return "service"

    def fake_transport(*, timeout_seconds):
        calls["transport"] = {"timeout_seconds": timeout_seconds}
        return "transport"

    monkeypatch.setattr(a2a_cli, "config_from_args", lambda args: "config")
    monkeypatch.setattr(a2a_cli, "init_db", lambda config: calls.setdefault("init_db", config))
    monkeypatch.setattr(a2a_cli, "AppContext", lambda config: "app-context")
    monkeypatch.setattr(a2a_cli, "connection_scope", lambda config: FakeConnectionScope())
    monkeypatch.setattr(a2a_cli, "runtime_ports_from_context", lambda app_context, conn, actor: {"actor": actor})
    monkeypatch.setattr(a2a_cli, "AsecApplication", lambda ports: {"ports": ports})
    monkeypatch.setattr(a2a_cli, "A2aTaskService", fake_service)
    monkeypatch.setattr(a2a_cli, "UrllibA2aPushTransport", fake_transport)
    monkeypatch.setattr(a2a_cli, "A2aPushDeliveryWorker", FakeWorker)

    a2a_cli.cmd_a2a_deliver_push(
        Namespace(
            actor="delivery-worker",
            allow_host=["client.example"],
            shared_secret="secret",
            limit=3,
            timeout_seconds=1.5,
        )
    )

    assert calls["init_db"] == "config"
    assert calls["service"] == {
        "app": {"ports": {"actor": "delivery-worker"}},
        "allowed_push_hosts": ("client.example",),
    }
    assert calls["transport"] == {"timeout_seconds": 1.5}
    assert calls["worker"] == {
        "service": "service",
        "transport": "transport",
        "shared_secret": "secret",
        "max_deliveries": 3,
    }
    assert calls["delivered"] is True
    assert calls["committed"] is True
    assert json.loads(capsys.readouterr().out) == {
        "delivered": [{"push_id": "push-1", "delivered": True}],
        "failed": [],
        "skipped": [],
    }
