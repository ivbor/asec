from __future__ import annotations

import re
import sqlite3
from typing import Any


def rank_context(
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
