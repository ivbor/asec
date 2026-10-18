import json

from asec.runtime.config import Config
from asec.monitoring.audit import list_events
from asec.code_intelligence import (
    add_code_mapping_rule,
    EmbeddingInput,
    EmbeddingResult,
    generate_code_file_embeddings,
    get_codebase_map,
    list_code_embeddings,
    list_code_dependency_edges,
    list_code_files,
    list_code_mapping_rules,
    list_code_symbols,
    list_codebase_maps,
    mark_codebase_path_stale,
    scan_codebase_map,
)
from asec.control.models import ProjectCreate
from asec.control.projects import create_project


class FakeExternalEmbeddingProvider:
    name = "external_fixture"

    def __init__(self):
        self.inputs = []

    def embed(self, item: EmbeddingInput) -> EmbeddingResult:
        self.inputs.append(item)
        return EmbeddingResult(
            provider=self.name,
            dimensions=3,
            vector=[0.1, 0.2, 0.3],
            metadata={"model": "fixture-v1"},
        )


class FakeSymbolProvider:
    name = "fake_ctags"

    def is_available(self):
        return True

    def extract_symbols(self, path, *, repo_root):
        from asec.code_intelligence.adapters.base import ExtractedSymbol

        return [
            ExtractedSymbol(
                symbol_type="function",
                name="from_ctags",
                qualified_name="from_ctags",
                signature="from_ctags",
                line_start=1,
                line_end=1,
                visibility="public",
            )
        ]


class FakeDescriptionModelClient:
    def __init__(self, response):
        self.response = response
        self.requests = []

    async def complete(self, request):
        self.requests.append(request)
        return self.response


def test_codebase_map_scan_populates_file_inventory_and_language_metadata(conn, config):
    (config.root / "pyproject.toml").write_text("[project]\nname = 'sample'\n", encoding="utf-8")
    (config.root / "asec").mkdir()
    (config.root / "asec" / "worker.py").write_text("def run():\n    pass\n", encoding="utf-8")
    (config.root / "tests").mkdir()
    (config.root / "tests" / "test_worker.py").write_text("def test_run():\n    pass\n", encoding="utf-8")
    (config.root / "README.md").write_text("# Sample\n", encoding="utf-8")
    (config.root / ".git").mkdir()
    (config.root / ".git" / "ignored.py").write_text("ignored = True\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Scan", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    result = scan_codebase_map(conn, config, map_id, actor="scanner")

    assert result == {
        "codebase_map_id": map_id,
        "file_count": 4,
        "languages": ["python"],
        "unsupported_paths": ["README.md", "pyproject.toml"],
    }
    codebase_map = get_codebase_map(conn, map_id)
    assert codebase_map["status"] == "ready"
    assert codebase_map["languages"] == ["python"]
    assert codebase_map["unsupported_paths"] == ["README.md", "pyproject.toml"]
    assert ".git" in codebase_map["ignored_paths"]
    assert codebase_map["last_scan_at"] is not None
    files = list_code_files(conn, codebase_map_id=map_id)
    assert [file["path"] for file in files] == [
        "README.md",
        "asec/worker.py",
        "pyproject.toml",
        "tests/test_worker.py",
    ]
    supported = {file["path"]: file for file in files if file["is_supported"]}
    assert supported["asec/worker.py"]["language"] == "python"
    assert supported["asec/worker.py"]["adapter"] == "python_ast"
    assert supported["asec/worker.py"]["scan_status"] == "ready"
    assert supported["tests/test_worker.py"]["is_test"] is True
    unsupported = {file["path"]: file for file in files if not file["is_supported"]}
    assert unsupported["README.md"]["language"] == "unknown"
    assert unsupported["README.md"]["adapter"] is None
    assert unsupported["README.md"]["scan_status"] == "unsupported"
    event = next(event for event in list_events(conn) if event["event_type"] == "codebase_map.scanned")
    assert event["actor"] == "scanner"
    assert event["target_id"] == map_id


def test_codebase_map_scan_ignores_generated_cache_and_model_call_outputs_by_default(conn, config):
    (config.root / "asec").mkdir()
    (config.root / "asec" / "worker.py").write_text("def run():\n    pass\n", encoding="utf-8")
    (config.root / "asec" / "__pycache__").mkdir()
    (config.root / "asec" / "__pycache__" / "worker.cpython-313.pyc").write_bytes(b"cache")
    (config.root / ".coverage").write_text("coverage data", encoding="utf-8")
    (config.root / "asec.egg-info").mkdir()
    (config.root / "asec.egg-info" / "PKG-INFO").write_text("metadata", encoding="utf-8")
    (config.root / "tests" / "model_calls" / "records" / "live" / "pm" / "latest").mkdir(parents=True)
    (config.root / "tests" / "model_calls" / "records" / "live" / "pm" / "latest" / "case.json").write_text("{}", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Generated", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    result = scan_codebase_map(conn, config, map_id, actor="scanner")

    assert result["file_count"] == 1
    assert result["unsupported_paths"] == []
    codebase_map = get_codebase_map(conn, map_id)
    assert ".coverage" in codebase_map["ignored_paths"]
    assert "*.egg-info" in codebase_map["ignored_paths"]
    assert "tests/model_calls/records/live/*/*" in codebase_map["ignored_paths"]
    assert [file["path"] for file in list_code_files(conn, codebase_map_id=map_id)] == ["asec/worker.py"]


def test_codebase_map_scan_replaces_stale_file_inventory(conn, config):
    source = config.root / "module.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Rescan", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    source.unlink()
    (config.root / "other.py").write_text("VALUE = 2\n", encoding="utf-8")

    scan_codebase_map(conn, config, map_id)

    assert [file["path"] for file in list_code_files(conn, codebase_map_id=map_id)] == ["other.py"]


def test_codebase_map_scan_persists_python_symbols(conn, config):
    source = config.root / "module.py"
    source.write_text(
        "\n".join(
            [
                "CONSTANT = 1",
                "runtime_value = 2",
                "",
                "def build(value: str) -> str:",
                "    return value",
                "",
                "class Worker:",
                "    KIND = 'worker'",
                "",
                "    def run(self, count: int = 1) -> int:",
                "        return count",
                "",
                "    async def wait(self):",
                "        return None",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Symbols", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    scan_codebase_map(conn, config, map_id)

    symbols = list_code_symbols(conn, codebase_map_id=map_id)
    by_qualified_name = {symbol["qualified_name"]: symbol for symbol in symbols}
    assert list(by_qualified_name) == [
        "CONSTANT",
        "runtime_value",
        "build",
        "Worker",
        "Worker.KIND",
        "Worker.run",
        "Worker.wait",
    ]
    assert by_qualified_name["CONSTANT"]["symbol_type"] == "constant"
    assert by_qualified_name["runtime_value"]["symbol_type"] == "variable"
    assert by_qualified_name["build"]["symbol_type"] == "function"
    assert by_qualified_name["build"]["signature"] == "def build(value: str)"
    assert by_qualified_name["Worker"]["symbol_type"] == "class"
    assert by_qualified_name["Worker.run"]["symbol_type"] == "method"
    assert by_qualified_name["Worker.run"]["signature"] == "def run(self, count: int=1)"
    assert by_qualified_name["Worker.wait"]["signature"] == "async def wait(self)"
    assert by_qualified_name["Worker.KIND"]["parent_symbol_id"] == by_qualified_name["Worker"]["id"]
    assert by_qualified_name["Worker.run"]["parent_symbol_id"] == by_qualified_name["Worker"]["id"]
    assert by_qualified_name["Worker.run"]["line_start"] == 10
    assert all(symbol["path"] == "module.py" for symbol in symbols)
    assert all(symbol["language"] == "python" for symbol in symbols)


def test_codebase_map_scan_persists_python_import_dependency_edges(conn, config):
    source = config.root / "module.py"
    source.write_text(
        "\n".join(
            [
                "import json",
                "import sqlite3 as db",
                "from pathlib import Path",
                "from .local import helper",
                "from ..shared import value",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Dependencies", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    scan_codebase_map(conn, config, map_id)

    edges = list_code_dependency_edges(conn, codebase_map_id=map_id)
    assert [
        {
            "source_path": edge["source_path"],
            "target": edge["target"],
            "target_path": edge["target_path"],
            "dependency_type": edge["dependency_type"],
            "is_resolved": edge["is_resolved"],
            "language": edge["language"],
        }
        for edge in edges
    ] == [
        {
            "source_path": "module.py",
            "target": "..shared",
            "target_path": None,
            "dependency_type": "import",
            "is_resolved": False,
            "language": "python",
        },
        {
            "source_path": "module.py",
            "target": ".local",
            "target_path": None,
            "dependency_type": "import",
            "is_resolved": False,
            "language": "python",
        },
        {
            "source_path": "module.py",
            "target": "json",
            "target_path": None,
            "dependency_type": "import",
            "is_resolved": False,
            "language": "python",
        },
        {
            "source_path": "module.py",
            "target": "pathlib",
            "target_path": None,
            "dependency_type": "import",
            "is_resolved": False,
            "language": "python",
        },
        {
            "source_path": "module.py",
            "target": "sqlite3",
            "target_path": None,
            "dependency_type": "import",
            "is_resolved": False,
            "language": "python",
        },
    ]


def test_codebase_map_scan_replaces_stale_dependency_edges(conn, config):
    source = config.root / "module.py"
    source.write_text("import json\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Dependency Rescan", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    source.write_text("import pathlib\n", encoding="utf-8")

    scan_codebase_map(conn, config, map_id)

    assert [edge["target"] for edge in list_code_dependency_edges(conn, codebase_map_id=map_id)] == ["pathlib"]


def test_codebase_map_scan_resolves_local_python_dependency_edges(conn, config):
    package = config.root / "pkg"
    subpackage = package / "sub"
    subpackage.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "local.py").write_text("VALUE = 1\n", encoding="utf-8")
    (subpackage / "__init__.py").write_text("", encoding="utf-8")
    (subpackage / "peer.py").write_text("def helper():\n    pass\n", encoding="utf-8")
    (subpackage / "module.py").write_text(
        "\n".join(
            [
                "import json",
                "import pkg.local",
                "from .peer import helper",
                "from ..local import VALUE",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Resolved Dependencies", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    scan_codebase_map(conn, config, map_id)

    edges = list_code_dependency_edges(conn, codebase_map_id=map_id)
    by_target = {edge["target"]: edge for edge in edges if edge["source_path"] == "pkg/sub/module.py"}
    assert by_target["json"]["target_path"] is None
    assert by_target["json"]["is_resolved"] is False
    assert by_target["pkg.local"]["target_path"] == "pkg/local.py"
    assert by_target["pkg.local"]["is_resolved"] is True
    assert by_target[".peer"]["target_path"] == "pkg/sub/peer.py"
    assert by_target[".peer"]["is_resolved"] is True
    assert by_target["..local"]["target_path"] == "pkg/local.py"
    assert by_target["..local"]["is_resolved"] is True


def test_mark_codebase_path_stale_marks_map_and_known_file(conn, config):
    (config.root / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Stale", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)

    stale_map_ids = mark_codebase_path_stale(
        conn,
        config,
        project_id=project_id,
        path="module.py",
        actor="tool_executor",
    )

    assert stale_map_ids == [map_id]
    assert get_codebase_map(conn, map_id)["status"] == "stale"
    assert list_code_files(conn, codebase_map_id=map_id)[0]["scan_status"] == "stale"
    event = next(event for event in list_events(conn) if event["event_type"] == "codebase_map.stale")
    metadata = json.loads(event["metadata"])
    assert event["actor"] == "tool_executor"
    assert event["target_id"] == map_id
    assert metadata["path"] == "module.py"
    assert metadata["file_known"] is True


def test_operator_mapping_rules_control_scan_roots_ignored_and_generated_paths(conn, config):
    (config.root / "src").mkdir()
    (config.root / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (config.root / "spec").mkdir()
    (config.root / "spec" / "app_spec.py").write_text("def checks():\n    pass\n", encoding="utf-8")
    (config.root / "vendor").mkdir()
    (config.root / "vendor" / "ignored.py").write_text("VALUE = 2\n", encoding="utf-8")
    (config.root / "generated").mkdir()
    (config.root / "generated" / "model.py").write_text("VALUE = 3\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Rules", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    ignore_rule_id = add_code_mapping_rule(
        conn,
        config,
        codebase_map_id=map_id,
        rule_type="ignore",
        path_pattern="vendor",
        actor="operator",
    )
    add_code_mapping_rule(
        conn,
        config,
        codebase_map_id=map_id,
        rule_type="generated",
        path_pattern="generated",
        actor="operator",
    )
    add_code_mapping_rule(
        conn,
        config,
        codebase_map_id=map_id,
        rule_type="source_root",
        path_pattern="src",
        actor="operator",
    )
    add_code_mapping_rule(
        conn,
        config,
        codebase_map_id=map_id,
        rule_type="test_root",
        path_pattern="spec",
        actor="operator",
    )

    result = scan_codebase_map(conn, config, map_id)

    assert result["file_count"] == 3
    codebase_map = get_codebase_map(conn, map_id)
    assert "vendor" in codebase_map["ignored_paths"]
    assert "generated" in codebase_map["generated_paths"]
    assert codebase_map["source_roots"] == ["src"]
    assert codebase_map["test_roots"] == ["spec"]
    files = {file["path"]: file for file in list_code_files(conn, codebase_map_id=map_id)}
    assert sorted(files) == ["generated/model.py", "spec/app_spec.py", "src/app.py"]
    assert files["generated/model.py"]["is_generated"] is True
    assert files["spec/app_spec.py"]["is_test"] is True
    ignore_rules = [
        rule["id"]
        for rule in list_code_mapping_rules(conn, codebase_map_id=map_id)
        if rule["rule_type"] == "ignore"
    ]
    assert ignore_rules == [ignore_rule_id]
    event_types = [event["event_type"] for event in list_events(conn)]
    assert "code_mapping_rule.upserted" in event_types


def test_operator_mapping_rule_rejects_unsafe_or_unknown_rules(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Bad Rules", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    try:
        add_code_mapping_rule(conn, config, codebase_map_id=map_id, rule_type="unknown", path_pattern="src")
    except ValueError as exc:
        assert "unsupported code mapping rule type" in str(exc)
    else:
        raise AssertionError("unknown mapping rule type was accepted")

    try:
        add_code_mapping_rule(conn, config, codebase_map_id=map_id, rule_type="ignore", path_pattern="../outside")
    except ValueError as exc:
        assert "must not traverse outside repository" in str(exc)
    else:
        raise AssertionError("unsafe mapping rule path was accepted")


def test_generate_code_file_embeddings_persists_local_embedding_artifacts(conn, config):
    (config.root / "src").mkdir()
    (config.root / "src" / "app.py").write_text("VALUE = 1\n\ndef run():\n    return VALUE\n", encoding="utf-8")
    (config.root / "README.md").write_text("# Project\nRun the app.\n", encoding="utf-8")
    (config.root / "generated").mkdir()
    (config.root / "generated" / "model.py").write_text("VALUE = 2\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Embeddings", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    add_code_mapping_rule(
        conn,
        config,
        codebase_map_id=map_id,
        rule_type="generated",
        path_pattern="generated",
    )
    scan_codebase_map(conn, config, map_id)

    result = generate_code_file_embeddings(conn, config, map_id, actor="embedder")

    assert result["provider"] == "local_lexical_hash"
    assert result["count"] == 2
    assert result["paths"] == ["README.md", "src/app.py"]
    embeddings = list_code_embeddings(conn, codebase_map_id=map_id)
    assert [embedding["scope_path"] for embedding in embeddings] == ["README.md", "src/app.py"]
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (embeddings[0]["embedding_ref"],)).fetchone()
    assert artifact["artifact_type"] == "embedding"
    payload = json.loads((config.root / artifact["content_ref"]).read_text(encoding="utf-8"))
    assert payload["provider"] == "local_lexical_hash"
    assert payload["dimensions"] == 32
    assert len(payload["vector"]) == 32
    assert payload["scope_path"] == "README.md"
    event = next(event for event in list_events(conn) if event["event_type"] == "code_embeddings.generated")
    assert event["actor"] == "embedder"
    assert json.loads(event["metadata"])["count"] == 2


def test_generate_code_file_embeddings_accepts_external_provider(conn, config):
    source = config.root / "module.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("External Embeddings", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    file_row = list_code_files(conn, codebase_map_id=map_id)[0]
    provider = FakeExternalEmbeddingProvider()

    result = generate_code_file_embeddings(conn, config, map_id, actor="embedder", provider=provider)

    assert result["provider"] == "external_fixture"
    assert result["count"] == 1
    assert result["paths"] == ["module.py"]
    assert len(provider.inputs) == 1
    assert provider.inputs[0].scope_type == "code_file"
    assert provider.inputs[0].scope_path == "module.py"
    assert provider.inputs[0].source_hash == file_row["content_hash"]
    assert provider.inputs[0].metadata == {"language": "python"}
    embeddings = list_code_embeddings(conn, codebase_map_id=map_id)
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (embeddings[0]["embedding_ref"],)).fetchone()
    payload = json.loads((config.root / artifact["content_ref"]).read_text(encoding="utf-8"))
    assert payload["provider"] == "external_fixture"
    assert payload["dimensions"] == 3
    assert payload["vector"] == [0.1, 0.2, 0.3]
    assert payload["metadata"] == {"model": "fixture-v1"}
    event = next(event for event in list_events(conn) if event["event_type"] == "code_embeddings.generated")
    assert json.loads(event["metadata"])["provider"] == "external_fixture"


def test_generate_code_file_embeddings_uses_configured_provider(conn, config, monkeypatch):
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return json.dumps({"data": [{"embedding": [0.4, 0.5]}]}).encode("utf-8")

    def fake_urlopen(request, timeout):
        calls.append((request, timeout))
        return Response()

    (config.root / ".asec").mkdir(exist_ok=True)
    (config.root / ".asec" / "config.toml").write_text(
        "\n".join(
            [
                "[embeddings]",
                'provider = "openai_compatible"',
                'endpoint = "http://localhost:9999/v1/embeddings"',
                'model = "fixture-model"',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    configured = Config.from_root(config.root)
    (config.root / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    project_id = create_project(conn, configured, ProjectCreate("Configured Embeddings", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, configured, map_id)
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    result = generate_code_file_embeddings(conn, configured, map_id)

    assert result["provider"] == "openai_compatible"
    assert result["count"] == 1
    assert calls[0][1] == 30.0
    embeddings = list_code_embeddings(conn, codebase_map_id=map_id)
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (embeddings[0]["embedding_ref"],)).fetchone()
    payload = json.loads((configured.root / artifact["content_ref"]).read_text(encoding="utf-8"))
    assert payload["provider"] == "openai_compatible"
    assert payload["dimensions"] == 2
    assert payload["metadata"] == {"model": "fixture-model"}
    assert payload["vector"] == [0.4, 0.5]


def test_stale_codebase_path_removes_file_embedding(conn, config):
    (config.root / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Stale Embedding", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    generate_code_file_embeddings(conn, config, map_id)
    assert len(list_code_embeddings(conn, codebase_map_id=map_id)) == 1

    mark_codebase_path_stale(conn, config, project_id=project_id, path="module.py")

    assert list_code_embeddings(conn, codebase_map_id=map_id) == []
