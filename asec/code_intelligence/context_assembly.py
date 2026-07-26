from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from asec.artifacts import now, write_artifact
from asec.audit import record_event
from asec.config import Config
from asec.code_intelligence.codebase_map import (
    create_empty_codebase_map,
    list_code_dependency_edges,
    list_code_files,
    list_code_symbols,
    list_codebase_maps,
)


def assemble_task_context(
    conn: sqlite3.Connection,
    config: Config,
    task_id: str,
    *,
    actor: str = "operator",
) -> dict[str, Any]:
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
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
    ranking = _rank_context(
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
    conn.execute(
        "UPDATE tasks SET context_bundle_id = ?, updated_at = ? WHERE id = ?",
        (artifact_id, now(), task_id),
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
    return {**payload, "context_bundle_id": artifact_id}


def _latest_project_map(
    conn: sqlite3.Connection,
    config: Config,
    project_id: str,
    *,
    actor: str,
) -> dict[str, Any]:
    maps = list_codebase_maps(conn, project_id=project_id)
    if maps:
        return maps[0]
    project = conn.execute("SELECT repo_path FROM projects WHERE id = ?", (project_id,)).fetchone()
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


def _code_intelligence_waiver(conn: sqlite3.Connection, task_id: str) -> sqlite3.Row | None:
    rows = conn.execute(
        """
        SELECT *
        FROM approvals
        WHERE target_type = 'code_intelligence_waiver'
          AND target_id = ?
          AND decision = 'approved'
        ORDER BY created_at DESC
        """,
        (task_id,),
    ).fetchall()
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


def _path_in_scope(path: str, owned_paths: list[str]) -> bool:
    return any(path == owned_path.strip("/") or path.startswith(f"{owned_path.strip('/')}/") for owned_path in owned_paths)


def _ownership_hints_for_selected_paths(
    conn: sqlite3.Connection,
    project_id: str,
    selected_paths: list[str],
) -> list[dict[str, Any]]:
    if not selected_paths:
        return []
    rows = conn.execute(
        """
        SELECT boundaries.*, packages.id AS architecture_package_id
        FROM team_boundaries boundaries
        JOIN architecture_packages packages ON packages.id = boundaries.architecture_package_id
        WHERE packages.project_id = ?
          AND packages.status = 'approved'
        ORDER BY boundaries.created_at, boundaries.name
        """,
        (project_id,),
    ).fetchall()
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
    conn: sqlite3.Connection,
    codebase_map_id: str,
    selected_path_set: set[str],
) -> dict[str, list[dict[str, Any]]]:
    if not selected_path_set:
        return {}
    rows = conn.execute(
        """
        SELECT symbols.qualified_name, symbols.path, descriptions.description, descriptions.source_type,
               descriptions.source_quality, descriptions.metadata
        FROM symbol_descriptions descriptions
        JOIN code_symbols symbols ON symbols.id = descriptions.code_symbol_id
        JOIN code_files files ON files.id = symbols.code_file_id
        WHERE files.codebase_map_id = ?
        ORDER BY symbols.path, symbols.qualified_name, descriptions.source_type
        """,
        (codebase_map_id,),
    ).fetchall()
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


def _rank_context(
    *,
    task: sqlite3.Row,
    owned_paths: list[str],
    selected_files: list[dict[str, Any]],
    selected_symbols: list[dict[str, Any]],
    symbol_descriptions: dict[str, list[dict[str, Any]]],
    dependency_edges: list[dict[str, Any]],
    ownership_hints: list[dict[str, Any]],
    unsupported_paths: list[str],
) -> dict[str, list[dict[str, Any]]]:
    task_terms = _task_terms(task)
    symbol_reasons_by_path: dict[str, list[str]] = {}
    ranked_symbols = _rank_symbols(selected_symbols, symbol_descriptions, task_terms, symbol_reasons_by_path)
    ranked_paths = _rank_paths(
        selected_files=selected_files,
        owned_paths=owned_paths,
        task_terms=task_terms,
        symbol_reasons_by_path=symbol_reasons_by_path,
        dependency_edges=dependency_edges,
        ownership_hints=ownership_hints,
        unsupported_paths=unsupported_paths,
    )
    return {"ranked_paths": ranked_paths, "ranked_symbols": ranked_symbols}


def _rank_symbols(
    selected_symbols: list[dict[str, Any]],
    symbol_descriptions: dict[str, list[dict[str, Any]]],
    task_terms: set[str],
    symbol_reasons_by_path: dict[str, list[str]],
) -> list[dict[str, Any]]:
    ranked: list[dict[str, Any]] = []
    for symbol in selected_symbols:
        reasons: list[str] = []
        symbol_text = " ".join(
            str(value or "")
            for value in [
                symbol["qualified_name"],
                symbol["signature"],
                symbol["symbol_type"],
            ]
        )
        for term in sorted(task_terms):
            if _contains_term(symbol_text, term):
                reasons.append(f"task_term_in_symbol:{term}")
        for description in symbol_descriptions.get(symbol["qualified_name"], []):
            description_text = " ".join(
                [
                    description["description"],
                    " ".join(str(value) for value in description["metadata"].values()),
                ]
            )
            for term in sorted(task_terms):
                if _contains_term(description_text, term):
                    reasons.append(f"task_term_in_description:{term}")
        if reasons:
            symbol_reasons_by_path.setdefault(symbol["path"], []).extend(
                f"symbol_match:{symbol['qualified_name']}:{reason}" for reason in reasons
            )
        ranked.append(
            {
                "path": symbol["path"],
                "qualified_name": symbol["qualified_name"],
                "rank": 0,
                "reasons": _unique_reasons(reasons),
            }
        )
    return _with_ranks(ranked, key_fields=("path", "qualified_name"))


def _rank_paths(
    *,
    selected_files: list[dict[str, Any]],
    owned_paths: list[str],
    task_terms: set[str],
    symbol_reasons_by_path: dict[str, list[str]],
    dependency_edges: list[dict[str, Any]],
    ownership_hints: list[dict[str, Any]],
    unsupported_paths: list[str],
) -> list[dict[str, Any]]:
    dependency_paths = {edge["source_path"] for edge in dependency_edges}
    ownership_by_path: dict[str, list[str]] = {}
    for hint in ownership_hints:
        for path in hint["matched_paths"]:
            ownership_by_path.setdefault(path, []).append(f"ownership_hint_match:{hint['name']}")
    ranked: list[dict[str, Any]] = []
    for file in selected_files:
        path = file["path"]
        reasons = _owned_path_reasons(path, owned_paths)
        for term in sorted(task_terms):
            if _contains_term(path, term):
                reasons.append(f"task_term_in_path:{term}")
        reasons.extend(symbol_reasons_by_path.get(path, []))
        if path in dependency_paths:
            reasons.append("dependency_source")
        reasons.extend(ownership_by_path.get(path, []))
        if path in unsupported_paths:
            reasons.append("unsupported_in_scope")
        ranked.append({"path": path, "rank": 0, "reasons": _unique_reasons(reasons)})
    return _with_ranks(ranked, key_fields=("path",))


def _task_terms(task: sqlite3.Row) -> set[str]:
    text = " ".join(str(task[field] or "") for field in ["title", "goal", "owner_role"])
    return {term for term in _tokens(text) if len(term) >= 3}


def _owned_path_reasons(path: str, owned_paths: list[str]) -> list[str]:
    reasons: list[str] = []
    for owned_path in owned_paths:
        normalized = owned_path.strip("/")
        if path == normalized:
            reasons.append(f"owned_path_exact:{normalized}")
        elif path.startswith(f"{normalized}/"):
            reasons.append(f"owned_path_prefix:{normalized}")
    return reasons


def _contains_term(text: str, term: str) -> bool:
    return term in set(_tokens(text))


def _tokens(text: str) -> list[str]:
    return [part.lower() for part in re.findall(r"[A-Za-z][A-Za-z0-9]+", text.replace("_", " "))]


def _unique_reasons(reasons: list[str]) -> list[str]:
    return list(dict.fromkeys(reasons))


def _with_ranks(items: list[dict[str, Any]], *, key_fields: tuple[str, ...]) -> list[dict[str, Any]]:
    ordered = sorted(
        items,
        key=lambda item: (-len(item["reasons"]), *(str(item[field]) for field in key_fields)),
    )
    return [{**item, "rank": index + 1} for index, item in enumerate(ordered)]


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
