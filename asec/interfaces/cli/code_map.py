from __future__ import annotations

import argparse
import json

from ...control.storage.repositories.projects import get_project
from ...code_intelligence import (
    add_code_mapping_rule,
    create_empty_codebase_map,
    generate_code_file_embeddings,
    get_codebase_map,
    list_code_dependency_edges,
    list_code_embeddings,
    list_code_files,
    list_code_mapping_rules,
    list_code_symbols,
    list_codebase_maps,
    list_symbol_descriptions,
    scan_codebase_map_async,
)
from ...storage.db import transaction
from .context import conn_from_args


def register_code_map_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    code_map = sub.add_parser("code-map")
    code_map_sub = code_map.add_subparsers()
    code_map_init = code_map_sub.add_parser("init")
    code_map_init.add_argument("--project-id", required=True)
    code_map_init.set_defaults(func=cmd_code_map_init)
    code_map_scan = code_map_sub.add_parser("scan")
    code_map_scan.add_argument("map_id")
    code_map_scan.add_argument("--actor", default="operator")
    code_map_scan.set_defaults(func=cmd_code_map_scan)
    code_map_embed = code_map_sub.add_parser("embed")
    code_map_embed.add_argument("map_id")
    code_map_embed.add_argument("--actor", default="operator")
    code_map_embed.set_defaults(func=cmd_code_map_embed)
    code_map_rule = code_map_sub.add_parser("rule")
    code_map_rule_sub = code_map_rule.add_subparsers()
    code_map_rule_add = code_map_rule_sub.add_parser("add")
    code_map_rule_add.add_argument("map_id")
    code_map_rule_add.add_argument("--type", required=True, choices=["ignore", "generated", "source_root", "test_root"])
    code_map_rule_add.add_argument("--path", required=True)
    code_map_rule_add.add_argument("--actor", default="operator")
    code_map_rule_add.set_defaults(func=cmd_code_map_rule_add)
    code_map_show = code_map_sub.add_parser("show")
    code_map_show.add_argument("map_id")
    code_map_show.set_defaults(func=cmd_code_map_show)
    code_map_list = code_map_sub.add_parser("list")
    code_map_list.add_argument("--project-id")
    code_map_list.set_defaults(func=cmd_code_map_list)
    code_map_list_files = code_map_sub.add_parser("list-files")
    code_map_list_files.add_argument("map_id")
    code_map_list_files.set_defaults(func=cmd_code_map_list_files)
    code_map_list_symbols = code_map_sub.add_parser("list-symbols")
    code_map_list_symbols.add_argument("map_id")
    code_map_list_symbols.set_defaults(func=cmd_code_map_list_symbols)
    code_map_list_symbol_descriptions = code_map_sub.add_parser("list-symbol-descriptions")
    code_map_list_symbol_descriptions.add_argument("map_id")
    code_map_list_symbol_descriptions.set_defaults(func=cmd_code_map_list_symbol_descriptions)
    code_map_list_dependencies = code_map_sub.add_parser("list-dependencies")
    code_map_list_dependencies.add_argument("map_id")
    code_map_list_dependencies.set_defaults(func=cmd_code_map_list_dependencies)
    code_map_list_embeddings = code_map_sub.add_parser("list-embeddings")
    code_map_list_embeddings.add_argument("map_id")
    code_map_list_embeddings.set_defaults(func=cmd_code_map_list_embeddings)
    code_map_rule_list = code_map_rule_sub.add_parser("list")
    code_map_rule_list.add_argument("map_id")
    code_map_rule_list.set_defaults(func=cmd_code_map_rule_list)


def cmd_code_map_init(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        project = get_project(conn, args.project_id)
        if project is None:
            raise ValueError(f"project not found: {args.project_id}")
        map_id = create_empty_codebase_map(
            conn,
            config,
            project_id=args.project_id,
            repo_path=project["repo_path"],
        )
    print(map_id)


async def cmd_code_map_scan(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        result = await scan_codebase_map_async(conn, config, args.map_id, actor=args.actor)
        conn.commit()
    print(json.dumps(result, indent=2, sort_keys=True))


def cmd_code_map_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_codebase_map(conn, args.map_id), indent=2, sort_keys=True))


def cmd_code_map_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(list_codebase_maps(conn, project_id=args.project_id), indent=2, sort_keys=True))


def cmd_code_map_list_files(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(list_code_files(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_code_map_list_symbols(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(list_code_symbols(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_code_map_list_symbol_descriptions(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(list_symbol_descriptions(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_code_map_list_dependencies(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(list_code_dependency_edges(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_code_map_embed(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = generate_code_file_embeddings(conn, config, args.map_id, actor=args.actor)
    print(json.dumps(result, indent=2, sort_keys=True))


def cmd_code_map_list_embeddings(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(list_code_embeddings(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_code_map_rule_add(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        rule_id = add_code_mapping_rule(
            conn,
            config,
            codebase_map_id=args.map_id,
            rule_type=args.type,
            path_pattern=args.path,
            actor=args.actor,
        )
    print(rule_id)


def cmd_code_map_rule_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(list_code_mapping_rules(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))
