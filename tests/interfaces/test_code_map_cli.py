import asyncio
import json

from asec.cli import build_parser
from asec.code_intelligence import list_code_dependency_edges, list_code_files, list_code_symbols, list_codebase_maps
from asec.control.projects import create_project
from asec.interfaces.cli.code_map import cmd_code_map_scan
from asec.control.models import ProjectCreate


def test_code_map_cli_is_registered():
    parser = build_parser()
    init_args = parser.parse_args( ["debug", "code-map", "init", "--project-id", "project-1"])
    scan_args = parser.parse_args( ["debug", "code-map", "scan", "map-1", "--actor", "scanner"])
    show_args = parser.parse_args( ["debug", "code-map", "show", "map-1"])
    list_args = parser.parse_args( ["debug", "code-map", "list", "--project-id", "project-1"])
    files_args = parser.parse_args( ["debug", "code-map", "list-files", "map-1"])
    symbols_args = parser.parse_args( ["debug", "code-map", "list-symbols", "map-1"])
    symbol_descriptions_args = parser.parse_args( ["debug", "code-map", "list-symbol-descriptions", "map-1"])
    dependencies_args = parser.parse_args( ["debug", "code-map", "list-dependencies", "map-1"])
    embed_args = parser.parse_args( ["debug", "code-map", "embed", "map-1", "--actor", "embedder"])
    embeddings_args = parser.parse_args( ["debug", "code-map", "list-embeddings", "map-1"])
    rule_add_args = parser.parse_args(
         ["debug", "code-map", "rule", "add", "map-1", "--type", "ignore", "--path", "vendor", "--actor", "lead"]
    )
    rule_list_args = parser.parse_args( ["debug", "code-map", "rule", "list", "map-1"])

    assert init_args.func.__name__ == "cmd_code_map_init"
    assert init_args.project_id == "project-1"
    assert scan_args.func.__name__ == "cmd_code_map_scan"
    assert scan_args.map_id == "map-1"
    assert scan_args.actor == "scanner"
    assert show_args.func.__name__ == "cmd_code_map_show"
    assert show_args.map_id == "map-1"
    assert list_args.func.__name__ == "cmd_code_map_list"
    assert list_args.project_id == "project-1"
    assert files_args.func.__name__ == "cmd_code_map_list_files"
    assert files_args.map_id == "map-1"
    assert symbols_args.func.__name__ == "cmd_code_map_list_symbols"
    assert symbols_args.map_id == "map-1"
    assert symbol_descriptions_args.func.__name__ == "cmd_code_map_list_symbol_descriptions"
    assert symbol_descriptions_args.map_id == "map-1"
    assert dependencies_args.func.__name__ == "cmd_code_map_list_dependencies"
    assert dependencies_args.map_id == "map-1"
    assert embed_args.func.__name__ == "cmd_code_map_embed"
    assert embed_args.map_id == "map-1"
    assert embed_args.actor == "embedder"
    assert embeddings_args.func.__name__ == "cmd_code_map_list_embeddings"
    assert embeddings_args.map_id == "map-1"
    assert rule_add_args.func.__name__ == "cmd_code_map_rule_add"
    assert rule_add_args.map_id == "map-1"
    assert rule_add_args.type == "ignore"
    assert rule_add_args.path == "vendor"
    assert rule_add_args.actor == "lead"
    assert rule_list_args.func.__name__ == "cmd_code_map_rule_list"
    assert rule_list_args.map_id == "map-1"


def test_code_map_scan_cli_populates_map_and_prints_json(conn, config, capsys):
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "local.py").write_text("VALUE = 1\n", encoding="utf-8")
    (config.root / "pkg" / "module.py").write_text(
        "import pkg.local\n\nclass Worker:\n    pass\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("CLI Map", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    conn.commit()
    parser = build_parser()
    args = parser.parse_args(["--root", str(config.root), "debug", "code-map", "scan", map_id, "--actor", "scanner"])

    asyncio.run(cmd_code_map_scan(args))

    output = json.loads(capsys.readouterr().out)
    assert output["codebase_map_id"] == map_id
    assert output["file_count"] == 2
    assert output["languages"] == ["python"]
    assert [file["path"] for file in list_code_files(conn, codebase_map_id=map_id)] == [
        "pkg/local.py",
        "pkg/module.py",
    ]
    assert [symbol["qualified_name"] for symbol in list_code_symbols(conn, codebase_map_id=map_id)] == [
        "VALUE",
        "Worker",
    ]
    assert [
        (edge["target"], edge["target_path"], edge["is_resolved"])
        for edge in list_code_dependency_edges(conn, codebase_map_id=map_id)
    ] == [("pkg.local", "pkg/local.py", True)]
