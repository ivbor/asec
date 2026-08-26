from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from asec.monitoring.artifacts import now
from asec.planning.storage.repositories import team_plans as team_plan_repo
from asec.planning.team_plan_modeling import DEFAULT_MAX_ESTIMATED_WORKER_SLICES_PER_TEAM_PACKAGE
from asec.planning.team_plan_specs import EngineeringTeamPackageSpec
from asec.worker.team_specs import (
    DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
    DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
)


def initial_coordination_ledger(
    *,
    task: sqlite3.Row,
    package_rows: list[tuple[str, EngineeringTeamPackageSpec]],
    max_parallel_teams: int,
) -> dict[str, Any]:
    return {
        "parent_task_id": task["id"],
        "parent_title": task["title"],
        "parent_objective": task["goal"],
        "non_goals": [],
        "shared_invariants": _collect_unique_metadata_lists(package_rows, "coordination_risks"),
        "integration_plan": _collect_unique_metadata_lists(package_rows, "integration_notes"),
        "max_parallel_teams": max_parallel_teams,
        "worker_sizing_budget": {
            "max_worker_slices_per_package": DEFAULT_MAX_ESTIMATED_WORKER_SLICES_PER_TEAM_PACKAGE,
            "max_reads_per_worker_slice": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
            "max_writes_per_worker_slice": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
        },
        "packages": [
            {
                "package_id": package_id,
                "sequence": index,
                "title": spec.title,
                "status": "pending",
                "dependencies": spec.dependencies,
                "owned_paths": spec.owned_paths,
                "estimated_worker_slices": spec.metadata.get("estimated_worker_slices"),
                "max_estimated_reads_per_worker": spec.metadata.get("max_estimated_reads_per_worker"),
                "max_estimated_writes_per_worker": spec.metadata.get("max_estimated_writes_per_worker"),
                "split_reason": spec.metadata.get("split_reason"),
                "integration_notes": spec.metadata.get("integration_notes", []),
                "coordination_risks": spec.metadata.get("coordination_risks", []),
                "worker_team_id": None,
                "result_ref": None,
                "blocker": None,
            }
            for index, (package_id, spec) in enumerate(package_rows, start=1)
        ],
        "completed_evidence": [],
        "unresolved_blockers": [],
        "replanning_rule": (
            "Update this ledger after every package start, completion, blocker, or failure before scheduling "
            "additional related work."
        ),
    }


def update_coordination_ledger(
    conn: DatabaseConnection,
    plan_id: str,
    *,
    package_id: str,
    status: str,
    worker_team_id: str | None = None,
    result_ref: str | None = None,
    blocker: str | None = None,
) -> None:
    row = team_plan_repo.get_team_plan_metadata(conn, plan_id)
    if row is None:
        raise ValueError(f"engineering team plan not found: {plan_id}")
    metadata = json.loads(row["metadata"])
    ledger = metadata.setdefault("coordination_ledger", {"packages": []})
    packages = ledger.setdefault("packages", [])
    for package in packages:
        if package.get("package_id") != package_id:
            continue
        package["status"] = status
        if worker_team_id is not None:
            package["worker_team_id"] = worker_team_id
        if result_ref is not None:
            package["result_ref"] = result_ref
        package["blocker"] = blocker
        break
    ledger["completed_evidence"] = [
        {
            "package_id": package.get("package_id"),
            "title": package.get("title"),
            "result_ref": package.get("result_ref"),
        }
        for package in packages
        if package.get("status") == "succeeded" and package.get("result_ref")
    ]
    ledger["unresolved_blockers"] = [
        {
            "package_id": package.get("package_id"),
            "title": package.get("title"),
            "status": package.get("status"),
            "blocker": package.get("blocker"),
        }
        for package in packages
        if package.get("status") in {"blocked", "failed"}
    ]
    ledger["last_updated_at"] = now()
    team_plan_repo.update_team_plan_metadata(conn, plan_id=plan_id, metadata_json=json.dumps(metadata, sort_keys=True))


def _collect_unique_metadata_lists(package_rows: list[tuple[str, EngineeringTeamPackageSpec]], key: str) -> list[str]:
    values: list[str] = []
    for _, spec in package_rows:
        raw_values = spec.metadata.get(key, [])
        if not isinstance(raw_values, list):
            continue
        for value in raw_values:
            if isinstance(value, str) and value and value not in values:
                values.append(value)
    return values
