import asyncio

from asec.code_intelligence import CtagsSymbolProvider, symbol_provider_from_config
from asec.code_intelligence.ctags import _CompletedCommand
from asec.runtime.config import Config


def test_symbol_provider_from_config_is_disabled_by_default(tmp_path):
    config = Config.from_root(tmp_path)

    assert symbol_provider_from_config(config) is None


def test_symbol_provider_from_config_loads_ctags_provider(tmp_path):
    state_dir = tmp_path / ".asec"
    state_dir.mkdir()
    (state_dir / "config.toml").write_text(
        "\n".join(
            [
                "[ctags]",
                "enabled = true",
                'command = "uctags"',
                "timeout_seconds = 2",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    config = Config.from_root(tmp_path)

    provider = symbol_provider_from_config(config)

    assert isinstance(provider, CtagsSymbolProvider)
    assert provider.command == "uctags"
    assert provider.timeout_seconds == 2.0


def test_ctags_provider_reports_unavailable_when_command_is_missing(monkeypatch):
    async def fake_run_command(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr("asec.code_intelligence.ctags._run_command", fake_run_command)
    provider = CtagsSymbolProvider(command="missing-ctags")

    assert asyncio.run(provider.is_available()) is False


def test_ctags_provider_extracts_symbols_from_json_lines(tmp_path, monkeypatch):
    source = tmp_path / "module.py"
    source.write_text("class Worker:\n    def run(self):\n        pass\n", encoding="utf-8")
    calls = []

    async def fake_run_command(*args, **kwargs):
        calls.append((args, kwargs))
        return _CompletedCommand(
            returncode=0,
            stdout=(
                '{"_type":"tag","name":"Worker","path":"module.py","kind":"class","line":1,"end":3}\n'
                '{"_type":"tag","name":"run","path":"module.py","kind":"method","scope":"Worker",'
                '"line":2,"signature":"(self)"}\n'
            ),
            stderr="",
        )

    monkeypatch.setattr("asec.code_intelligence.ctags._run_command", fake_run_command)
    provider = CtagsSymbolProvider(command="ctags", timeout_seconds=4)

    symbols = asyncio.run(provider.extract_symbols(source, repo_root=tmp_path))

    assert calls[0][1]["cwd"] == tmp_path
    assert calls[0][1]["timeout"] == 4
    assert [symbol.qualified_name for symbol in symbols] == ["Worker", "Worker.run"]
    assert symbols[0].symbol_type == "class"
    assert symbols[0].line_start == 1
    assert symbols[0].line_end == 3
    assert symbols[1].symbol_type == "method"
    assert symbols[1].parent_qualified_name == "Worker"
    assert symbols[1].signature == "(self)"
