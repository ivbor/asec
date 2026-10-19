from __future__ import annotations

import json
import sqlite3
from typing import Any

from asec.planning.team_plan_specs import EngineeringTeamPackageSpec
from asec.worker.task_intent import task_intent_metadata
from asec.worker.team_specs import (
    DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
    DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
    DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
)


DEFAULT_MAX_ESTIMATED_WORKER_SLICES_PER_TEAM_PACKAGE = DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS

ENGINEERING_LEAD_SYSTEM_PROMPT = (
    "You are an engineering lead. Decide how many worker teams are needed for one broad task, "
    "define package boundaries, dependencies, owned paths, and acceptance evidence. Return only valid JSON."
)


def team_plan_prompt(task: sqlite3.Row, *, max_parallel_teams: int) -> str:
    return json.dumps(
        {
            "instruction": (
                "Split this parent task into worker-team packages. A package is assigned to one team lead, "
                "and that team lead will decompose it further into worker slices. Use multiple packages when "
                "the parent task spans distinct responsibilities or path groups. Keep package owned_paths "
                "inside the parent owned_paths. Add dependencies only when packages cannot run in parallel. "
                "Keep the parent objective coherent by defining shared invariants and integration notes. "
                "Prefer more small packages over one broad package when path ownership, dependencies, and "
                "integration risk allow parallel execution."
            ),
            "coordination_contract": {
                "parent_objective": "preserve the parent task goal across all packages",
                "shared_invariants": [
                    "repo-wide behavior or contracts every package must preserve",
                ],
                "integration_plan": [
                    "how package results should be checked and stitched back into the parent objective",
                ],
                "replanning_rule": (
                    "After package completion or blocker, update the compact coordination ledger before "
                    "starting or suggesting more work."
                ),
            },
            "worker_sizing_budget": {
                "max_worker_slices_per_package": DEFAULT_MAX_ESTIMATED_WORKER_SLICES_PER_TEAM_PACKAGE,
                "max_reads_per_worker_slice": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                "max_writes_per_worker_slice": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                "guidance": (
                    "Estimate how many worker slices the package should need. If one package would force "
                    "a worker slice above the read/write budget, split the package or explain the true "
                    "dependency that prevents splitting."
                ),
            },
            "output_contract": {
                "oversized_response": {
                    "status": "requires_further_parent_split",
                    "reason": "why the parent task cannot fit within max_parallel_teams and worker sizing budgets",
                    "suggested_parent_tasks": [
                        {
                            "title": "bounded parent task title",
                            "goal": "concrete parent-level outcome",
                            "owned_paths": ["path/from/parent"],
                            "acceptance_criteria": ["observable behavior this child parent owns"],
                            "test_expectations": ["executable command or concrete evidence required before completion"],
                            "dependencies": ["optional prior suggested parent task title"],
                            "owner_role": "optional role for this child parent task",
                        }
                    ],
                },
                "rationale": "why this number of teams is appropriate",
                "shared_invariants": ["repo-wide constraints all packages must preserve"],
                "integration_plan": ["how completed packages combine into the parent deliverable"],
                "team_packages": [
                    {
                        "title": "short team package title",
                        "goal": "bounded team-level outcome",
                        "owned_paths": ["path/from/parent"],
                        "acceptance_criteria": ["package-level criterion"],
                        "parent_acceptance_owned_ids": ["AC1"],
                        "parent_acceptance_owned": ["exact parent criterion covered by this package"],
                        "test_expectations": ["optional command or evidence"],
                        "dependencies": ["optional prior team package title"],
                        "team_lead_role": "team_lead",
                        "estimated_worker_slices": 2,
                        "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                        "split_reason": "why this package is small enough for one team lead to coordinate",
                        "integration_notes": ["how this package contributes to the parent objective"],
                        "coordination_risks": ["shared contract or sequencing risk"],
                    }
                ],
            },
            "max_parallel_teams": max_parallel_teams,
            "parent_task": {
                "id": task["id"],
                "title": task["title"],
                "goal": task["goal"],
                "owner_role": task["owner_role"],
                "owned_paths": json.loads(task["owned_paths"]),
                "acceptance_criteria": json.loads(task["acceptance_criteria"]),
                "test_expectations": json.loads(task["test_expectations"]),
            },
            "parent_acceptance_contract": _acceptance_contract(json.loads(task["acceptance_criteria"])),
        },
        indent=2,
        sort_keys=True,
    )


def parse_team_plan(
    content: str,
    *,
    parent_task: sqlite3.Row,
    max_parallel_teams: int,
) -> tuple[list[EngineeringTeamPackageSpec] | None, str, str | None]:
    try:
        payload = _load_team_plan_json(content)
    except json.JSONDecodeError as exc:
        return None, "", f"invalid JSON: {exc.msg}"
    if not isinstance(payload, dict):
        return None, "", "engineering team plan output must be a JSON object"
    oversized_response = payload.get("oversized_response")
    if (
        isinstance(oversized_response, dict)
        and oversized_response.get("status") == "requires_further_parent_split"
        and isinstance(oversized_response.get("suggested_parent_tasks"), list)
        and oversized_response["suggested_parent_tasks"]
    ):
        if payload.get("status") == "requires_further_parent_split" or payload.get("team_packages"):
            return None, "", "contradictory engineering team plan: parent split cannot be combined with team_packages"
        payload = oversized_response
    if payload.get("status") == "requires_further_parent_split":
        reason = _string_field(payload, "reason", fallback="engineering lead reported that the task exceeds team-planning limits")
        return None, "", f"requires_further_parent_split: {reason}"
    raw_packages = payload.get("team_packages")
    if not isinstance(raw_packages, list) or not raw_packages:
        return None, "", "team_packages must be a non-empty list"
    if len(raw_packages) > max_parallel_teams:
        return None, "", "team package count exceeds max_parallel_teams"
    parent_owned_paths = json.loads(parent_task["owned_paths"])
    parent_acceptance = json.loads(parent_task["acceptance_criteria"])
    parent_acceptance_ids = _acceptance_id_map(parent_acceptance)
    parent_tests = json.loads(parent_task["test_expectations"])
    specs: list[EngineeringTeamPackageSpec] = []
    seen_titles: set[str] = set()
    assigned_parent_acceptance: set[str] = set()
    declares_parent_acceptance_ownership = False
    for index, item in enumerate(raw_packages):
        if not isinstance(item, dict):
            return None, "", f"team_packages[{index}] must be an object"
        title = _string_field(item, "title", fallback=parent_task["title"])
        goal = _string_field(item, "goal")
        if goal is None:
            return None, "", f"team_packages[{index}].goal is required"
        owned_paths = _string_list_field(item, "owned_paths", fallback=parent_owned_paths)
        if not owned_paths:
            return None, "", f"team_packages[{index}].owned_paths must not be empty"
        if not all(_path_is_within_any(path, parent_owned_paths) for path in owned_paths):
            return None, "", f"team_packages[{index}].owned_paths must stay inside parent owned_paths"
        acceptance = _string_list_field(item, "acceptance_criteria", fallback=parent_acceptance)
        parent_acceptance_owned = _parent_acceptance_owned(
            item,
            acceptance=acceptance,
            parent_acceptance=parent_acceptance,
            parent_acceptance_ids=parent_acceptance_ids,
        )
        unknown_owned = [criterion for criterion in parent_acceptance_owned if criterion not in parent_acceptance]
        if unknown_owned:
            return None, "", (
                f"team_packages[{index}].parent_acceptance_owned references criteria outside parent acceptance: "
                + ", ".join(unknown_owned)
            )
        # Legacy plans predate explicit ownership.  Once a plan uses the
        # contract fields, however, its declared ownership is authoritative
        # and must cover the whole parent contract before dispatch.
        if item.get("parent_acceptance_owned") or item.get("parent_acceptance_owned_ids"):
            declares_parent_acceptance_ownership = True
            assigned_parent_acceptance.update(parent_acceptance_owned)
        tests = _string_list_field(item, "test_expectations", fallback=parent_tests)
        dependencies = _string_list_field(item, "dependencies", fallback=[])
        for dependency in dependencies:
            if dependency not in seen_titles:
                return None, "", f"team_packages[{index}].dependencies must reference prior package titles"
        team_lead_role = _string_field(item, "team_lead_role", fallback="team_lead") or "team_lead"
        estimated_worker_slices = _int_field(item, "estimated_worker_slices", fallback=1)
        if estimated_worker_slices is None or estimated_worker_slices < 1:
            return None, "", f"team_packages[{index}].estimated_worker_slices must be a positive integer"
        if estimated_worker_slices > DEFAULT_MAX_ESTIMATED_WORKER_SLICES_PER_TEAM_PACKAGE:
            return None, "", (
                f"team_packages[{index}].estimated_worker_slices exceeds max_worker_slices_per_package; "
                "split this package further"
            )
        max_reads = _int_field(
            item,
            "max_estimated_reads_per_worker",
            fallback=DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
        )
        max_writes = _int_field(
            item,
            "max_estimated_writes_per_worker",
            fallback=DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
        )
        if max_reads is None or max_reads < 0:
            return None, "", f"team_packages[{index}].max_estimated_reads_per_worker must be a non-negative integer"
        if max_writes is None or max_writes < 0:
            return None, "", f"team_packages[{index}].max_estimated_writes_per_worker must be a non-negative integer"
        split_reason = _string_field(item, "split_reason", fallback="bounded package for one team lead")
        integration_notes = _string_list_field(item, "integration_notes", fallback=[])
        coordination_risks = _string_list_field(item, "coordination_risks", fallback=[])
        assert title is not None
        if title in seen_titles:
            return None, "", f"team package title must be unique: {title}"
        seen_titles.add(title)
        specs.append(
            EngineeringTeamPackageSpec(
                title=title,
                goal=goal,
                owned_paths=owned_paths,
                acceptance_criteria=acceptance,
                test_expectations=tests,
                dependencies=dependencies,
                team_lead_role=team_lead_role,
                metadata={
                    "model_planned": True,
                    "model_sequence": index + 1,
                    "estimated_worker_slices": estimated_worker_slices,
                    "max_estimated_reads_per_worker": max_reads,
                    "max_estimated_writes_per_worker": max_writes,
                    "implementation_pressure": max_writes > 0,
                    "task_intent": task_intent_metadata(
                        task_kind="implementation" if max_writes > 0 else "analysis",
                        deliverable_types=[],
                        estimated_writes=max_writes,
                        requires_code_change=max_writes > 0,
                        allows_no_change=False,
                        requires_discovery=True,
                        scope_kind="implementation_slice" if max_writes > 0 else "analysis_slice",
                    ),
                    "split_reason": split_reason,
                    "integration_notes": integration_notes,
                    "coordination_risks": coordination_risks,
                    "parent_acceptance_owned": parent_acceptance_owned,
                    "parent_acceptance_owned_ids": [
                        parent_acceptance_ids[criterion]
                        for criterion in parent_acceptance_owned
                        if criterion in parent_acceptance_ids
                    ],
                    "parent_acceptance_id_map": dict(parent_acceptance_ids),
                },
            )
        )
    if declares_parent_acceptance_ownership:
        missing_parent_acceptance = [
            criterion for criterion in parent_acceptance if criterion not in assigned_parent_acceptance
        ]
        if missing_parent_acceptance:
            return None, "", (
                "engineering team plan leaves parent acceptance criteria unassigned: "
                + "; ".join(missing_parent_acceptance)
            )
    return specs, _string_field(payload, "rationale", fallback="engineering lead split task into worker teams") or "", None


def _load_team_plan_json(content: str) -> Any:
    try:
        return json.loads(content)
    except json.JSONDecodeError as exc:
        if exc.msg != "Extra data":
            raise
        stripped = content.lstrip()
        payload, end = json.JSONDecoder().raw_decode(stripped)
        trailing = stripped[end:]
        if trailing and all(character.isspace() or character == "}" for character in trailing):
            return payload
        raise exc


def _string_field(item: dict[str, Any], name: str, *, fallback: str | None = None) -> str | None:
    value = item.get(name, fallback)
    if not isinstance(value, str) or not value.strip():
        return fallback
    return value.strip()


def _string_list_field(item: dict[str, Any], name: str, *, fallback: list[str]) -> list[str]:
    value = item.get(name, fallback)
    if not isinstance(value, list):
        return fallback
    return [str(entry).strip() for entry in value if str(entry).strip()]


def _int_field(item: dict[str, Any], name: str, *, fallback: int) -> int | None:
    value = item.get(name, fallback)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


def _path_is_within_any(path: str, parents: list[str]) -> bool:
    normalized = _normalize_owned_path(path)
    if normalized is None:
        return False
    for parent in parents:
        normalized_parent = _normalize_owned_path(parent)
        if normalized_parent is None:
            continue
        if normalized_parent == ".":
            return True
        if normalized == normalized_parent or normalized.startswith(f"{normalized_parent}/"):
            return True
    return False


def _normalize_owned_path(path: str) -> str | None:
    raw = path.strip().replace("\\", "/")
    if not raw or raw.startswith("/"):
        return None
    parts = [part for part in raw.split("/") if part and part != "."]
    if any(part == ".." for part in parts):
        return None
    return "/".join(parts) or "."


def _acceptance_contract(acceptance_criteria: list[str]) -> list[dict[str, str]]:
    return [
        {"id": f"AC{index}", "text": criterion}
        for index, criterion in enumerate(acceptance_criteria, start=1)
        if isinstance(criterion, str) and criterion.strip()
    ]


def _acceptance_id_map(parent_acceptance: list[str]) -> dict[str, str]:
    return {criterion: f"AC{index}" for index, criterion in enumerate(parent_acceptance, start=1) if criterion}


def _parent_acceptance_owned(
    item: dict[str, Any],
    *,
    acceptance: list[str],
    parent_acceptance: list[str],
    parent_acceptance_ids: dict[str, str],
) -> list[str]:
    explicit_ids = _string_list_field(item, "parent_acceptance_owned_ids", fallback=[])
    if explicit_ids:
        id_to_criterion = {value: key for key, value in parent_acceptance_ids.items()}
        return [id_to_criterion[criterion_id] for criterion_id in explicit_ids if criterion_id in id_to_criterion]
    explicit = _string_list_field(item, "parent_acceptance_owned", fallback=[])
    if explicit:
        return _normalize_acceptance_references(explicit, parent_acceptance=parent_acceptance, parent_acceptance_ids=parent_acceptance_ids)
    return [criterion for criterion in acceptance if criterion in parent_acceptance]


def _normalize_acceptance_references(
    references: list[str],
    *,
    parent_acceptance: list[str],
    parent_acceptance_ids: dict[str, str],
) -> list[str]:
    id_to_criterion = {value.upper(): key for key, value in parent_acceptance_ids.items()}
    lower_to_criterion = {criterion.lower(): criterion for criterion in parent_acceptance}
    normalized: list[str] = []
    for reference in references:
        key = reference.strip()
        mapped = id_to_criterion.get(key.upper()) or lower_to_criterion.get(key.lower()) or key
        if mapped not in normalized:
            normalized.append(mapped)
    return normalized
