from types import SimpleNamespace

from asec.cli import build_parser
from asec.interfaces.cli import context as cli_context


def test_database_status_cli_is_registered():
    parser = build_parser()
    args = parser.parse_args(["debug", "database", "status"])

    assert args.func.__name__ == "cmd_database_status"


def test_sqlite_cli_flag_is_registered_globally():
    parser = build_parser()
    args = parser.parse_args(["--sqlite", "debug", "database", "status"])

    assert args.sqlite is True
    assert args.func.__name__ == "cmd_database_status"


def test_sqlite_cli_flag_is_passed_to_config(monkeypatch, tmp_path):
    captured = {}

    def fake_from_root(root, *, database_backend=None):
        captured["root"] = root
        captured["database_backend"] = database_backend
        return "config"

    monkeypatch.setattr(cli_context.Config, "from_root", fake_from_root)

    config = cli_context.config_from_args(SimpleNamespace(root=tmp_path, sqlite=True))

    assert config == "config"
    assert captured == {"root": tmp_path, "database_backend": "sqlite"}
