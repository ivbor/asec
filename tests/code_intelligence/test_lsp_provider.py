import asyncio
import io
import json

from asec.code_intelligence import LspSymbolProvider, symbol_provider_from_config
from asec.code_intelligence.lsp import StdioLspClient
from asec.runtime.config import Config


class FakeLspClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def document_symbols(self, path, *, repo_root):
        self.calls.append((path, repo_root))
        return self.payload


class FakeStdin:
    def __init__(self):
        self.buffer = io.BytesIO()

    def write(self, data):
        self.buffer.write(data)

    async def drain(self):
        return None

    def getvalue(self):
        return self.buffer.getvalue()


class FakeStdout:
    def __init__(self, data):
        self.buffer = io.BytesIO(data)

    async def read(self, size=-1):
        return self.buffer.read(size)


class FakeProcess:
    def __init__(self, stdout):
        self.stdin = FakeStdin()
        self.stdout = FakeStdout(stdout)
        self.stderr = FakeStdout(b"")
        self.terminated = False
        self.killed = False

    def terminate(self):
        self.terminated = True

    async def wait(self):
        return 0

    def kill(self):
        self.killed = True


def _lsp_message(payload):
    body = json.dumps(payload).encode("utf-8")
    return f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body


def test_lsp_symbol_provider_from_config_is_disabled_by_default(tmp_path):
    config = Config.from_root(tmp_path)

    assert symbol_provider_from_config(config) is None


def test_lsp_symbol_provider_from_config_loads_lsp_provider(tmp_path):
    state_dir = tmp_path / ".asec"
    state_dir.mkdir()
    (state_dir / "config.toml").write_text(
        "\n".join(
            [
                "[lsp]",
                "enabled = true",
                'command = ["pyright-langserver", "--stdio"]',
                "timeout_seconds = 3",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    config = Config.from_root(tmp_path)

    provider = symbol_provider_from_config(config)

    assert isinstance(provider, LspSymbolProvider)
    assert provider.command == ("pyright-langserver", "--stdio")
    assert provider.timeout_seconds == 3.0


def test_lsp_symbol_provider_from_config_accepts_string_command(tmp_path):
    state_dir = tmp_path / ".asec"
    state_dir.mkdir()
    (state_dir / "config.toml").write_text(
        "\n".join(
            [
                "[lsp]",
                "enabled = true",
                'command = "pyright-langserver --stdio"',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    config = Config.from_root(tmp_path)

    provider = symbol_provider_from_config(config)

    assert isinstance(provider, LspSymbolProvider)
    assert provider.command == ("pyright-langserver", "--stdio")


def test_lsp_provider_reports_unavailable_when_command_is_missing(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda command: None)
    provider = LspSymbolProvider(command=("missing-lsp", "--stdio"))

    assert asyncio.run(provider.is_available()) is False


def test_stdio_lsp_client_sends_lifecycle_and_reads_document_symbols(tmp_path, monkeypatch):
    source = tmp_path / "module.py"
    source.write_text("def run():\n    pass\n", encoding="utf-8")
    stdout = b"".join(
        [
            _lsp_message({"jsonrpc": "2.0", "id": 1, "result": {}}),
            _lsp_message(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "result": [
                        {
                            "name": "run",
                            "kind": 12,
                            "range": {"start": {"line": 0}, "end": {"line": 1}},
                        }
                    ],
                }
            ),
            _lsp_message({"jsonrpc": "2.0", "id": 3, "result": None}),
        ]
    )
    process = FakeProcess(stdout)
    calls = []

    async def fake_create_subprocess_exec(*command, **kwargs):
        calls.append((list(command), kwargs))
        return process

    monkeypatch.setattr("asyncio.create_subprocess_exec", fake_create_subprocess_exec)

    payload = asyncio.run(StdioLspClient(command=("fake-lsp", "--stdio")).document_symbols(source, repo_root=tmp_path))

    assert calls[0][0] == ["fake-lsp", "--stdio"]
    assert calls[0][1]["cwd"] == tmp_path
    assert payload[0]["name"] == "run"
    sent = process.stdin.getvalue().decode("utf-8")
    assert '"method":"initialize"' in sent
    assert '"method":"textDocument/didOpen"' in sent
    assert '"method":"textDocument/documentSymbol"' in sent
    assert '"method":"shutdown"' in sent
    assert '"method":"exit"' in sent
    assert process.terminated is True
    assert process.killed is False


def test_lsp_provider_extracts_nested_document_symbols(tmp_path):
    source = tmp_path / "module.py"
    source.write_text("class Worker:\n    def run(self):\n        pass\n", encoding="utf-8")
    client = FakeLspClient(
        [
            {
                "name": "Worker",
                "kind": 5,
                "range": {"start": {"line": 0}, "end": {"line": 2}},
                "children": [
                    {
                        "name": "run",
                        "kind": 6,
                        "detail": "(self)",
                        "range": {"start": {"line": 1}, "end": {"line": 2}},
                    }
                ],
            }
        ]
    )
    provider = LspSymbolProvider(command=("fake-lsp",), client=client)

    symbols = asyncio.run(provider.extract_symbols(source, repo_root=tmp_path))

    assert client.calls == [(source, tmp_path)]
    assert [symbol.qualified_name for symbol in symbols] == ["Worker", "Worker.run"]
    assert symbols[0].symbol_type == "class"
    assert symbols[0].line_start == 1
    assert symbols[0].line_end == 3
    assert symbols[1].symbol_type == "method"
    assert symbols[1].signature == "(self)"
    assert symbols[1].parent_qualified_name == "Worker"


def test_lsp_provider_extracts_symbol_information_response(tmp_path):
    source = tmp_path / "module.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    client = FakeLspClient(
        [
            {
                "name": "VALUE",
                "kind": 14,
                "location": {"range": {"start": {"line": 0}, "end": {"line": 0}}},
            }
        ]
    )
    provider = LspSymbolProvider(command=("fake-lsp",), client=client)

    symbols = asyncio.run(provider.extract_symbols(source, repo_root=tmp_path))

    assert len(symbols) == 1
    assert symbols[0].qualified_name == "VALUE"
    assert symbols[0].symbol_type == "constant"
    assert symbols[0].line_start == 1
    assert symbols[0].line_end == 1


def test_symbol_provider_config_rejects_multiple_enabled_providers(tmp_path):
    state_dir = tmp_path / ".asec"
    state_dir.mkdir()
    (state_dir / "config.toml").write_text(
        "\n".join(
            [
                "[ctags]",
                "enabled = true",
                "[lsp]",
                "enabled = true",
                'command = ["pyright-langserver", "--stdio"]',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    config = Config.from_root(tmp_path)

    try:
        symbol_provider_from_config(config)
    except ValueError as exc:
        assert "only one optional symbol provider" in str(exc)
    else:
        raise AssertionError("multiple enabled symbol providers were accepted")
