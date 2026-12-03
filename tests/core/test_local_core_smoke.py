from __future__ import annotations

from asec.cli import build_parser, main
from asec.runtime.config import Config
from asec.storage.db import connect


def test_fresh_local_sqlite_core_initializes_and_exposes_public_commands(tmp_path, capsys):
    main(["--root", str(tmp_path), "init"])
    assert f"initialized {tmp_path / '.asec'}" in capsys.readouterr().out
    config = Config.from_root(tmp_path)
    with connect(config) as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'tasks'").fetchone()
    parser = build_parser()
    assert parser.parse_args(["plugin", "discover"]).func.__name__ == "cmd_plugin_discover"
    assert parser.parse_args(["execute", "--task", "inspect", "--prepare-only"]).provider == "codex"
