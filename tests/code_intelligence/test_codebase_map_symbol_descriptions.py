import asyncio
import sqlite3

import pytest

from asec.code_intelligence import (
    generate_model_symbol_descriptions,
    list_code_files,
    list_code_symbols,
    list_codebase_maps,
    list_symbol_descriptions,
    scan_codebase_map,
)
from asec.control.models import ProjectCreate
from asec.control.projects import create_project
from asec.model_clients.base import ModelResponse
from asec.model_clients.invocations import list_model_invocation_results
from asec.storage.db import init_db
from tests.code_intelligence.test_codebase_map_scanner import FakeDescriptionModelClient, FakeSymbolProvider


def test_codebase_map_scan_persists_python_docstring_descriptions(conn, config):
    source = config.root / "module.py"
    source.write_text(
        "\n".join(
            [
                "def build(value: str) -> str:",
                "    \"\"\"Build a value for downstream workers.\"\"\"",
                "    return value",
                "",
                "class Worker:",
                "    \"\"\"Coordinates worker execution.\"\"\"",
                "",
                "    def run(self):",
                "        \"\"\"Run one worker cycle.\"\"\"",
                "        return None",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Symbol Descriptions", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    scan_codebase_map(conn, config, map_id)

    file_hash = list_code_files(conn, codebase_map_id=map_id)[0]["content_hash"]
    descriptions = [
        description
        for description in list_symbol_descriptions(conn, codebase_map_id=map_id)
        if description["source_type"] == "docstring"
    ]
    by_symbol = {description["qualified_name"]: description for description in descriptions}
    assert sorted(by_symbol) == ["Worker", "Worker.run", "build"]
    assert by_symbol["build"]["description"] == "Build a value for downstream workers."
    assert by_symbol["Worker"]["description"] == "Coordinates worker execution."
    assert by_symbol["Worker.run"]["description"] == "Run one worker cycle."
    assert all(description["source_type"] == "docstring" for description in descriptions)
    assert all(description["source_quality"] == "formal" for description in descriptions)
    assert all(description["source_hash"] == file_hash for description in descriptions)
    assert by_symbol["build"]["metadata"] == {"line": "2"}


def test_codebase_map_scan_persists_deterministic_python_symbol_metadata(conn, config):
    source = config.root / "module.py"
    source.write_text(
        "\n".join(
            [
                "LIMIT: int = 3",
                "NAMES = ['worker', 'reviewer']",
                "",
                "def build(name: str, retries: int = 2, *tags: str, dry_run: bool = False) -> dict[str, str]:",
                "    return {'name': name}",
                "",
                "class Worker:",
                "    MODES: tuple[str, ...] = ('safe', 'fast')",
                "",
                "    async def run(self, count: int) -> None:",
                "        return None",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Symbol Metadata", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    scan_codebase_map(conn, config, map_id)

    descriptions = [
        description
        for description in list_symbol_descriptions(conn, codebase_map_id=map_id)
        if description["source_type"] == "metadata"
    ]
    by_symbol = {description["qualified_name"]: description for description in descriptions}
    assert by_symbol["LIMIT"]["source_quality"] == "extracted"
    assert by_symbol["LIMIT"]["metadata"] == {"annotation": "int", "value_shape": "literal:int"}
    assert by_symbol["NAMES"]["metadata"] == {"value_shape": "list:len=2"}
    assert by_symbol["build"]["metadata"] == {
        "parameters": "name: str, retries: int = literal:int, *tags: str, dry_run: bool = literal:bool",
        "return_annotation": "dict[str, str]",
    }
    assert by_symbol["Worker.MODES"]["metadata"] == {
        "annotation": "tuple[str, ...]",
        "value_shape": "tuple:len=2",
    }
    assert by_symbol["Worker.run"]["metadata"] == {
        "parameters": "count: int",
        "return_annotation": "None",
    }
    assert all(
        description["description"] in {
            "Deterministic assignment metadata extracted from syntax.",
            "Deterministic function metadata extracted from syntax.",
        }
        for description in descriptions
    )


def test_generate_model_symbol_descriptions_is_lazy_and_cached(conn, config):
    source = config.root / "module.py"
    source.write_text("def build(value: str) -> str:\n    return value\n\ndef unused():\n    return None\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Lazy Descriptions", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    symbols = {symbol["qualified_name"]: symbol for symbol in list_code_symbols(conn, codebase_map_id=map_id)}
    client = FakeDescriptionModelClient(
        ModelResponse(content="Build returns the supplied string value.", exit_code=0, model="fixture-model")
    )

    result = asyncio.run(generate_model_symbol_descriptions(
        conn,
        config,
        map_id,
        candidate_symbol_ids=[symbols["build"]["id"]],
        model_client=client,
    ))
    cached = asyncio.run(generate_model_symbol_descriptions(
        conn,
        config,
        map_id,
        candidate_symbol_ids=[symbols["build"]["id"]],
        model_client=client,
    ))

    descriptions = [
        description
        for description in list_symbol_descriptions(conn, codebase_map_id=map_id)
        if description["source_type"] == "model"
    ]
    assert result["generated_symbol_ids"] == [symbols["build"]["id"]]
    assert cached["skipped_cached_symbol_ids"] == [symbols["build"]["id"]]
    assert len(client.requests) == 1
    assert "Qualified name: build" in client.requests[0].prompt
    assert descriptions[0]["qualified_name"] == "build"
    assert descriptions[0]["description"] == "Build returns the supplied string value."
    assert descriptions[0]["source_quality"] == "generated"
    assert descriptions[0]["metadata"]["model"] == "fixture-model"
    assert "invocation_id" in descriptions[0]["metadata"]
    invocations = list_model_invocation_results(conn, role="code_intelligence_symbol_description")
    assert len(invocations) == 1
    assert invocations[0]["error_class"] == "none"


def test_generate_model_symbol_descriptions_classifies_failures_without_persisting_description(conn, config):
    source = config.root / "module.py"
    source.write_text("def build():\n    return None\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Failed Lazy Descriptions", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    symbol = list_code_symbols(conn, codebase_map_id=map_id)[0]
    client = FakeDescriptionModelClient(ModelResponse(content="", exit_code=1, stderr="rate limit exceeded"))

    result = asyncio.run(generate_model_symbol_descriptions(
        conn,
        config,
        map_id,
        candidate_symbol_ids=[symbol["id"]],
        model_client=client,
    ))

    assert result["generated_symbol_ids"] == []
    assert result["failed"] == [
        {
            "symbol_id": symbol["id"],
            "qualified_name": "build",
            "error_class": "rate_limited",
            "resolution_strategy": "retry_same_task",
            "invocation_id": result["failed"][0]["invocation_id"],
        }
    ]
    assert [
        description
        for description in list_symbol_descriptions(conn, codebase_map_id=map_id)
        if description["source_type"] == "model"
    ] == []
    invocations = list_model_invocation_results(conn, role="code_intelligence_symbol_description")
    assert len(invocations) == 1
    assert invocations[0]["error_class"] == "rate_limited"


def test_codebase_map_scan_persists_python_leading_comment_descriptions(conn, config):
    source = config.root / "module.py"
    source.write_text(
        "\n".join(
            [
                "# Important value",
                "# Used by the worker.",
                "CONSTANT = 1",
                "",
                "# Build helper",
                "def build():",
                "    return CONSTANT",
                "",
                "class Worker:",
                "    # Worker mode",
                "    KIND = 'worker'",
                "",
                "    # Run helper",
                "    def run(self):",
                "        return None",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Comment Descriptions", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    scan_codebase_map(conn, config, map_id)

    descriptions = [
        description
        for description in list_symbol_descriptions(conn, codebase_map_id=map_id)
        if description["source_type"] == "comment"
    ]
    by_symbol = {description["qualified_name"]: description for description in descriptions}
    assert by_symbol["CONSTANT"]["description"] == "Important value\nUsed by the worker."
    assert by_symbol["CONSTANT"]["metadata"] == {"line_end": "2", "line_start": "1"}
    assert by_symbol["build"]["description"] == "Build helper"
    assert by_symbol["Worker.KIND"]["description"] == "Worker mode"
    assert by_symbol["Worker.run"]["description"] == "Run helper"
    assert all(description["source_quality"] == "conventional" for description in descriptions)


def test_codebase_map_scan_ignores_detached_leading_comments(conn, config):
    source = config.root / "module.py"
    source.write_text("# Detached comment\n\nVALUE = 1\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Detached Comments", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    scan_codebase_map(conn, config, map_id)

    comments = [
        description
        for description in list_symbol_descriptions(conn, codebase_map_id=map_id)
        if description["source_type"] == "comment"
    ]
    assert comments == []


def test_codebase_map_scan_can_use_optional_symbol_provider(conn, config):
    source = config.root / "module.py"
    source.write_text("def adapter_symbol():\n    pass\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Ctags Symbols", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    scan_codebase_map(conn, config, map_id, symbol_provider=FakeSymbolProvider())

    symbols = list_code_symbols(conn, codebase_map_id=map_id)
    assert [symbol["qualified_name"] for symbol in symbols] == ["from_ctags"]
    assert symbols[0]["language"] == "python"


def test_codebase_map_scan_replaces_stale_symbols(conn, config):
    source = config.root / "module.py"
    source.write_text("def old():\n    pass\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Symbol Rescan", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    source.write_text("def new():\n    pass\n", encoding="utf-8")

    scan_codebase_map(conn, config, map_id)

    assert [symbol["qualified_name"] for symbol in list_code_symbols(conn, codebase_map_id=map_id)] == ["new"]


def test_codebase_map_rescan_replaces_stale_symbol_descriptions(conn, config):
    source = config.root / "module.py"
    source.write_text('def old():\n    """Old behavior."""\n    pass\n', encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Description Rescan", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    source.write_text('def new():\n    """New behavior."""\n    pass\n', encoding="utf-8")

    scan_codebase_map(conn, config, map_id)

    descriptions = list_symbol_descriptions(conn, codebase_map_id=map_id)
    assert [(description["qualified_name"], description["description"]) for description in descriptions] == [
        ("new", "New behavior.")
    ]


def test_symbol_description_migration_replaces_numeric_confidence_with_source_quality(config):
    if config.database.active_backend != "sqlite":
        pytest.skip("legacy raw SQLite migration test")
    config.state_dir.mkdir(parents=True)
    legacy_conn = conn = sqlite3.connect(config.db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                repo_path TEXT NOT NULL,
                status TEXT NOT NULL,
                owner TEXT,
                current_phase TEXT,
                active_sprint_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE codebase_maps (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL UNIQUE,
                repo_path TEXT NOT NULL,
                status TEXT NOT NULL,
                languages TEXT NOT NULL DEFAULT '[]',
                frameworks TEXT NOT NULL DEFAULT '[]',
                source_roots TEXT NOT NULL DEFAULT '[]',
                test_roots TEXT NOT NULL DEFAULT '[]',
                ignored_paths TEXT NOT NULL DEFAULT '[]',
                generated_paths TEXT NOT NULL DEFAULT '[]',
                unsupported_paths TEXT NOT NULL DEFAULT '[]',
                entry_points TEXT NOT NULL DEFAULT '[]',
                ownership_hints TEXT NOT NULL DEFAULT '[]',
                last_scan_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE code_files (
                id TEXT PRIMARY KEY,
                codebase_map_id TEXT NOT NULL,
                path TEXT NOT NULL,
                language TEXT,
                adapter TEXT,
                content_hash TEXT,
                is_supported INTEGER NOT NULL DEFAULT 0,
                is_test INTEGER NOT NULL DEFAULT 0,
                is_generated INTEGER NOT NULL DEFAULT 0,
                scan_status TEXT NOT NULL,
                last_scanned_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE code_symbols (
                id TEXT PRIMARY KEY,
                code_file_id TEXT NOT NULL,
                path TEXT NOT NULL,
                language TEXT NOT NULL,
                symbol_type TEXT NOT NULL,
                name TEXT NOT NULL,
                qualified_name TEXT NOT NULL,
                signature TEXT,
                parent_symbol_id TEXT,
                line_start INTEGER,
                line_end INTEGER,
                visibility TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE symbol_descriptions (
                id TEXT PRIMARY KEY,
                code_symbol_id TEXT NOT NULL,
                source_hash TEXT NOT NULL,
                description TEXT NOT NULL,
                source_type TEXT NOT NULL,
                confidence REAL NOT NULL,
                metadata TEXT NOT NULL DEFAULT '{}',
                generated_at TEXT NOT NULL
            );
            INSERT INTO code_symbols
                (id, code_file_id, path, language, symbol_type, name, qualified_name,
                 signature, parent_symbol_id, line_start, line_end, visibility, created_at)
            VALUES
                ('symbol-1', 'file-1', 'module.py', 'python', 'function', 'doc', 'doc',
                 'doc', NULL, 1, 2, 'public', 'now'),
                ('symbol-2', 'file-1', 'module.py', 'python', 'function', 'comment', 'comment',
                 'comment', NULL, 3, 4, 'public', 'now');
            INSERT INTO symbol_descriptions
                (id, code_symbol_id, source_hash, description, source_type, confidence, metadata, generated_at)
            VALUES
                ('doc', 'symbol-1', 'hash', 'Formal docs', 'docstring', 1.0, '{}', 'now'),
                ('comment', 'symbol-2', 'hash', 'Comment docs', 'comment', 0.85, '{}', 'now');
            """
        )
        conn.commit()
    finally:
        legacy_conn.close()

    init_db(config)
    migrated = sqlite3.connect(config.db_path)
    migrated.row_factory = sqlite3.Row
    try:
        columns = {row["name"] for row in migrated.execute("PRAGMA table_info(symbol_descriptions)").fetchall()}
        rows = migrated.execute("SELECT id, source_quality FROM symbol_descriptions ORDER BY id").fetchall()
    finally:
        migrated.close()

    assert "confidence" not in columns
    assert "source_quality" in columns
    assert [(row["id"], row["source_quality"]) for row in rows] == [
        ("comment", "conventional"),
        ("doc", "formal"),
    ]

