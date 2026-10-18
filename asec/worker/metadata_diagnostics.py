from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
from typing import Any


def diagnose_worker_metadata_gaps(conn: DatabaseConnection, *, project_id: str | None = None) -> dict[str, Any]:
    clauses = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("wt.project_id = ?")
        params.append(project_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT wtt.id, wtt.worker_team_id, wtt.task_id, wtt.project_id, wtt.title,
               wtt.acceptance_criteria, wtt.metadata
        FROM worker_team_tasks wtt
        JOIN worker_teams wt ON wt.id = wtt.worker_team_id
        {where}
        ORDER BY wtt.worker_team_id, wtt.sequence
        """,
        params,
    ).fetchall()
    missing_validation_contract: list[dict[str, Any]] = []
    missing_parent_acceptance_ownership: list[dict[str, Any]] = []
    for row in rows:
        metadata = _json_object(row["metadata"])
        contract = metadata.get("validation_contract")
        acceptance = _json_list(row["acceptance_criteria"])
        if not isinstance(contract, dict):
            if acceptance:
                missing_validation_contract.append(_gap_row(row, acceptance))
            continue
        owned = _string_list(contract.get("parent_acceptance_owned"))
        if acceptance and not owned:
            missing_parent_acceptance_ownership.append(_gap_row(row, acceptance))
    total = len(missing_validation_contract) + len(missing_parent_acceptance_ownership)
    return {
        "status": "needs_repair" if total else "ok",
        "missing_validation_contract_count": len(missing_validation_contract),
        "missing_parent_acceptance_ownership_count": len(missing_parent_acceptance_ownership),
        "missing_validation_contract": missing_validation_contract,
        "missing_parent_acceptance_ownership": missing_parent_acceptance_ownership,
        "repair_path": [
            "inspect each listed worker_team_task acceptance_criteria",
            "recover the parent acceptance criteria owned by that task from the parent task or review ledger",
            "write metadata.validation_contract.parent_acceptance_owned before retrying parent-level replans",
        ]
        if total
        else [],
    }


def _gap_row(row: Any, acceptance: list[str]) -> dict[str, Any]:
    return {
        "worker_team_task_id": row["id"],
        "worker_team_id": row["worker_team_id"],
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "title": row["title"],
        "acceptance_criteria": acceptance,
    }


def _json_object(value: object) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str):
        return {}
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _json_list(value: object) -> list[str]:
    if isinstance(value, list):
        return _string_list(value)
    if not isinstance(value, str):
        return []
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError:
        return []
    return _string_list(decoded)


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]
