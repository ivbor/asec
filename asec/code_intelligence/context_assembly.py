from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from asec.monitoring.artifacts import now, write_artifact
from asec.monitoring.audit import record_event
from asec.runtime.config import Config
from asec.code_intelligence.codebase_map import (
    create_empty_codebase_map,
    list_code_dependency_edges,
    list_code_files,
    list_code_symbols,
    list_codebase_maps,
)
from asec.code_intelligence.storage.repositories import code_intelligence as code_intelligence_repo
from asec.code_intelligence.context_ranking import rank_context
from asec.control.storage.repositories.tasks import get_task
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event


def assemble_task_context(
    conn: DatabaseConnection,
    config: Config,
    task_id: str,
    *,
    actor: str = "operator",
) -> dict[str, Any]:
    task = get_task(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    codebase_map = _latest_project_map(conn, config, task["project_id"], actor=actor)
    waiver = _code_intelligence_waiver(conn, task_id)
    if codebase_map["status"] != "ready" and waiver is None:
        raise ValueError(
            "task context assembly requires ready codebase map or explicit code intelligence waiver"
        )
    owned_paths = json.loads(task["owned_paths"])
    files = list_code_files(conn, codebase_map_id=codebase_map["id"])
    selected_files = [file for file in files if _path_in_scope(file["path"], owned_paths)]
    selected_paths = [file["path"] for file in selected_files]
    selected_path_set = set(selected_paths)
    selected_symbols = [
        _symbol_context(symbol)
        for symbol in list_code_symbols(conn, codebase_map_id=codebase_map["id"])
        if symbol["path"] in selected_path_set
    ]
    dependency_edges = [
        _dependency_context(edge)
        for edge in list_code_dependency_edges(conn, codebase_map_id=codebase_map["id"])
        if edge["source_path"] in selected_path_set
    ]
    ownership_hints = _ownership_hints_for_selected_paths(conn, task["project_id"], selected_paths)
    unsupported_paths = [
        file["path"]
        for file in selected_files
        if file["scan_status"] == "unsupported" or not file["is_supported"]
    ]
    symbol_descriptions = _symbol_descriptions_for_selected_paths(conn, codebase_map["id"], selected_path_set)
    ranking = rank_context(
        task=task,
        owned_paths=owned_paths,
        selected_files=selected_files,
        selected_symbols=selected_symbols,
        symbol_descriptions=symbol_descriptions,
        dependency_edges=dependency_edges,
        ownership_hints=ownership_hints,
        unsupported_paths=unsupported_paths,
    )
    payload = {
        "task_id": task_id,
        "project_id": task["project_id"],
        "assembled_at": now(),
        "assembled_by": actor,
        "code_intelligence": {
            "enforced": True,
            "map_id": codebase_map["id"],
            "map_status": codebase_map["status"],
            "last_scan_at": codebase_map["last_scan_at"],
            "waived": waiver is not None,
            "waiver_id": waiver["id"] if waiver else None,
            "waiver_reason": waiver["reason"] if waiver else None,
            "fallback": "raw_search" if waiver else None,
            "fallback_reason": _fallback_reason(waiver),
        },
        "owned_paths": owned_paths,
        "ownership_hints": ownership_hints,
        "selected_paths": selected_paths,
        "selected_symbols": selected_symbols,
        "dependency_edges": dependency_edges,
        "unsupported_paths": unsupported_paths,
        "ranked_paths": ranking["ranked_paths"],
        "ranked_symbols": ranking["ranked_symbols"],
        "starting_points": _starting_points(ranking),
    }
    artifact_id = write_artifact(
        conn,
        config,
        "context_bundle",
        payload,
        created_by=actor,
        project_id=task["project_id"],
        task_id=task_id,
    )
    code_intelligence_repo.update_task_context_bundle(
        conn,
        task_id=task_id,
        context_bundle_id=artifact_id,
        updated_at=now(),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="task_context.assembled",
        target_type="task",
        target_id=task_id,
        metadata={
            "project_id": task["project_id"],
            "context_bundle_id": artifact_id,
            "codebase_map_id": codebase_map["id"],
            "map_status": codebase_map["status"],
            "waived": waiver is not None,
            "selected_path_count": len(selected_paths),
            "selected_symbol_count": len(selected_symbols),
            "ownership_hint_count": len(ownership_hints),
            "unsupported_path_count": len(unsupported_paths),
            "ranked_path_count": len(ranking["ranked_paths"]),
            "ranked_symbol_count": len(ranking["ranked_symbols"]),
        },
    )
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type="code_intelligence.context.assembled",
            actor=actor,
            source="code_intelligence.context_assembly",
            summary=f"Code intelligence context assembled for task {task_id}",
            context=TraceContext(project_id=task["project_id"], task_id=task_id),
            target_type="task",
            target_id=task_id,
            status="assembled",
            metadata={
                "context_bundle_id": artifact_id,
                "codebase_map_id": codebase_map["id"],
                "map_status": codebase_map["status"],
                "waived": waiver is not None,
                "selected_path_count": len(selected_paths),
                "selected_symbol_count": len(selected_symbols),
                "dependency_edge_count": len(dependency_edges),
                "ownership_hint_count": len(ownership_hints),
                "unsupported_path_count": len(unsupported_paths),
                "ranked_path_count": len(ranking["ranked_paths"]),
                "ranked_symbol_count": len(ranking["ranked_symbols"]),
            },
        ),
    )
    return {**payload, "context_bundle_id": artifact_id}


def _latest_project_map(
    conn: DatabaseConnection,
    config: Config,
    project_id: str,
    *,
    actor: str,
) -> dict[str, Any]:
    maps = list_codebase_maps(conn, project_id=project_id)
    if maps:
        return maps[0]
    project = code_intelligence_repo.get_project_repo_path(conn, project_id)
    if project is None:
        raise ValueError(f"project not found: {project_id}")
    map_id = create_empty_codebase_map(
        conn,
        config,
        project_id=project_id,
        repo_path=project["repo_path"],
        actor=actor,
    )
    return list_codebase_maps(conn, project_id=project_id)[0] | {"id": map_id}


def _code_intelligence_waiver(conn: DatabaseConnection, task_id: str) -> sqlite3.Row | None:
    rows = code_intelligence_repo.list_code_intelligence_waivers_for_task(conn, task_id)
    for row in rows:
        if row["reason"] and row["reason"].strip():
            return row
    return None


def _fallback_reason(waiver: sqlite3.Row | None) -> str | None:
    if waiver is None:
        return None
    metadata = json.loads(waiver["metadata"])
    reason = metadata.get("fallback_reason")
    return reason if isinstance(reason, str) and reason.strip() else waiver["reason"]


def _starting_points(ranking: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    return {
        "purpose": (
            "Precomputed likely files and symbols for worker execution. Workers should begin from these "
            "locations and should not spend a standalone task locating files."
        ),
        "primary_paths": ranking["ranked_paths"][:8],
        "primary_symbols": ranking["ranked_symbols"][:12],
    }


def _path_in_scope(path: str, owned_paths: list[str]) -> bool:
    return any(path == owned_path.strip("/") or path.startswith(f"{owned_path.strip('/')}/") for owned_path in owned_paths)


def _ownership_hints_for_selected_paths(
    conn: DatabaseConnection,
    project_id: str,
    selected_paths: list[str],
) -> list[dict[str, Any]]:
    if not selected_paths:
        return []
    rows = code_intelligence_repo.list_approved_team_boundaries_for_project(conn, project_id)
    hints: list[dict[str, Any]] = []
    for row in rows:
        owned_paths = json.loads(row["owned_paths"])
        matched_paths = [
            path for path in selected_paths if any(_path_in_scope(path, [owned_path]) for owned_path in owned_paths)
        ]
        if not matched_paths:
            continue
        hints.append(
            {
                "source": "approved_team_boundary",
                "team_boundary_id": row["id"],
                "architecture_package_id": row["architecture_package_id"],
                "name": row["name"],
                "responsibilities": json.loads(row["responsibilities"]),
                "owned_paths": owned_paths,
                "matched_paths": matched_paths,
            }
        )
    return hints


def _symbol_descriptions_for_selected_paths(
    conn: DatabaseConnection,
    codebase_map_id: str,
    selected_path_set: set[str],
) -> dict[str, list[dict[str, Any]]]:
    if not selected_path_set:
        return {}
    rows = code_intelligence_repo.list_symbol_descriptions_for_map(conn, codebase_map_id)
    descriptions: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row["path"] not in selected_path_set:
            continue
        descriptions.setdefault(row["qualified_name"], []).append(
            {
                "description": row["description"],
                "source_type": row["source_type"],
                "source_quality": row["source_quality"],
                "metadata": json.loads(row["metadata"]),
            }
        )
    return descriptions


def _symbol_context(symbol: dict[str, Any]) -> dict[str, Any]:
    return {
        "path": symbol["path"],
        "language": symbol["language"],
        "symbol_type": symbol["symbol_type"],
        "qualified_name": symbol["qualified_name"],
        "signature": symbol["signature"],
        "line_start": symbol["line_start"],
        "line_end": symbol["line_end"],
        "visibility": symbol["visibility"],
    }


def _dependency_context(edge: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_path": edge["source_path"],
        "target": edge["target"],
        "target_path": edge["target_path"],
        "dependency_type": edge["dependency_type"],
        "is_resolved": edge["is_resolved"],
        "language": edge["language"],
    }
