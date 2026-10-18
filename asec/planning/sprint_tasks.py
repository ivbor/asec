from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from pathlib import Path

from asec.control.approvals import create_approval
from asec.control.models import ApprovalCreate
from asec.control.ownership import normalize_relative
from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.control.models import TaskCreate
from asec.control.storage.repositories.projects import get_project
from asec.planning.models import SprintTaskCandidateCreate
from .parent_task_contract import validate_parent_task_contract
from .storage.repositories import sprint_work as sprint_work_repo
from .task_packaging import validate_split_task_fallback
from ..control.tasks import create_task


def create_sprint_task_candidate(
    conn: DatabaseConnection,
    config: Config,
    candidate: SprintTaskCandidateCreate,
    *,
    actor: str = "operator",
) -> str:
    candidate.validate()
    contract = validate_parent_task_contract(
        title=candidate.title,
        goal=candidate.goal,
        owned_paths=candidate.owned_paths,
        acceptance_criteria=candidate.acceptance_criteria,
        test_expectations=candidate.test_expectations,
    )
    if not contract.passed:
        raise ValueError("sprint task candidate parent contract is incomplete: " + "; ".join(contract.issues))
    plan = _require_sprint_plan(conn, candidate.sprint_plan_id)
    if plan["project_id"] != candidate.project_id:
        raise ValueError("sprint task candidate project must match sprint plan project")
    if candidate.team_boundary_id is not None:
        _require_matching_team_boundary(
            conn,
            team_boundary_id=candidate.team_boundary_id,
            architecture_package_id=plan["architecture_package_id"],
    )
    candidate_id = str(uuid.uuid4())
    timestamp = now()
    sprint_work_repo.insert_sprint_task_candidate(
        conn,
        candidate_id=candidate_id,
        sprint_plan_id=candidate.sprint_plan_id,
        project_id=candidate.project_id,
        team_boundary_id=candidate.team_boundary_id,
        title=candidate.title,
        goal=candidate.goal,
        owner_role=candidate.owner_role,
        owned_paths_json=json.dumps(candidate.owned_paths),
        dependencies_json=json.dumps(candidate.dependencies),
        required_capabilities_json=json.dumps(candidate.required_capabilities),
        acceptance_criteria_json=json.dumps(candidate.acceptance_criteria),
        test_expectations_json=json.dumps(candidate.test_expectations),
        risk_notes_json=json.dumps(candidate.risk_notes),
        status="draft",
        created_at=timestamp,
        updated_at=timestamp,
    )
    _append_task_candidate_id(conn, candidate.sprint_plan_id, candidate_id, timestamp)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="sprint_task_candidate.created",
        target_type="sprint_task_candidate",
        target_id=candidate_id,
        metadata={
            "sprint_plan_id": candidate.sprint_plan_id,
            "project_id": candidate.project_id,
            "team_boundary_id": candidate.team_boundary_id,
            "status": "draft",
        },
    )
    return candidate_id


def get_sprint_task_candidate(conn: DatabaseConnection, candidate_id: str) -> sqlite3.Row:
    row = sprint_work_repo.get_sprint_task_candidate(conn, candidate_id)
    if row is None:
        raise ValueError(f"sprint task candidate not found: {candidate_id}")
    return row


def list_sprint_task_candidates(
    conn: DatabaseConnection,
    *,
    sprint_plan_id: str | None = None,
    project_id: str | None = None,
    team_boundary_id: str | None = None,
) -> list[sqlite3.Row]:
    return sprint_work_repo.list_sprint_task_candidates(
        conn,
        sprint_plan_id=sprint_plan_id,
        project_id=project_id,
        team_boundary_id=team_boundary_id,
    )


def promote_sprint_task_candidates(
    conn: DatabaseConnection,
    config: Config,
    sprint_plan_id: str,
    *,
    actor: str = "operator",
) -> list[str]:
    plan = _require_sprint_plan(conn, sprint_plan_id)
    if plan["status"] != "approved":
        raise ValueError("sprint task candidates can only be promoted from an approved sprint plan")
    candidates = list_sprint_task_candidates(conn, sprint_plan_id=sprint_plan_id)
    if not candidates:
        raise ValueError("sprint task promotion requires at least one task candidate")
    _validate_task_packaging_before_promotion(candidates)
    task_ids = []
    promoted_task_by_candidate_title = _promoted_task_ids_by_candidate_title(candidates)
    waived_capabilities = _latest_waived_capabilities(conn, sprint_plan_id)
    timestamp = now()
    for candidate in candidates:
        if candidate["status"] == "promoted" and candidate["promoted_task_id"]:
            task_ids.append(candidate["promoted_task_id"])
            continue
        project = get_project(conn, candidate["project_id"])
        if project is None:
            raise ValueError(f"project not found: {candidate['project_id']}")
        _validate_concrete_owned_paths(Path(project["repo_path"]), json.loads(candidate["owned_paths"]))
        raw_dependencies = json.loads(candidate["dependencies"])
        contract = validate_parent_task_contract(
            title=candidate["title"],
            goal=candidate["goal"],
            owned_paths=json.loads(candidate["owned_paths"]),
            acceptance_criteria=json.loads(candidate["acceptance_criteria"]),
            test_expectations=json.loads(candidate["test_expectations"]),
            dependencies=raw_dependencies,
            prior_dependency_titles=set(promoted_task_by_candidate_title),
            allow_external_dependencies=True,
        )
        if not contract.passed:
            raise ValueError("sprint task candidate parent contract is incomplete: " + "; ".join(contract.issues))
        dependencies = _executable_task_dependencies(
            raw_dependencies,
            promoted_task_by_candidate_title=promoted_task_by_candidate_title,
        )
        task_id = create_task(
            conn,
            config,
            TaskCreate(
                project_id=candidate["project_id"],
                sprint_id=sprint_plan_id,
                title=candidate["title"],
                goal=candidate["goal"],
                owner_role=candidate["owner_role"],
                owned_paths=json.loads(candidate["owned_paths"]),
                acceptance_criteria=json.loads(candidate["acceptance_criteria"]),
                dependencies=dependencies,
                required_capabilities=json.loads(candidate["required_capabilities"]),
                test_expectations=json.loads(candidate["test_expectations"]),
            ),
            actor=actor,
            enforce_parent_contract=True,
        )
        _create_task_capability_waivers(
            conn,
            config,
            task_id=task_id,
            project_id=candidate["project_id"],
            required_capabilities=json.loads(candidate["required_capabilities"]),
            waived_capabilities=waived_capabilities,
            actor=actor,
        )
        promoted_task_by_candidate_title[candidate["title"]] = task_id
        sprint_work_repo.mark_sprint_task_candidate_promoted(
            conn,
            candidate_id=candidate["id"],
            promoted_task_id=task_id,
            updated_at=timestamp,
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="sprint_task_candidate.promoted",
            target_type="sprint_task_candidate",
            target_id=candidate["id"],
            metadata={"sprint_plan_id": sprint_plan_id, "task_id": task_id},
        )
        task_ids.append(task_id)
    return task_ids


def _latest_waived_capabilities(conn: DatabaseConnection, sprint_plan_id: str) -> set[str]:
    report = sprint_work_repo.get_latest_capability_report(conn, sprint_plan_id)
    if report is None:
        return set()
    return set(json.loads(report["waived_capabilities"]))


def _create_task_capability_waivers(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    project_id: str,
    required_capabilities: list[str],
    waived_capabilities: set[str],
    actor: str,
) -> None:
    for capability in sorted(set(required_capabilities) & waived_capabilities):
        create_approval(
            conn,
            config,
            ApprovalCreate(
                target_type="capability_waiver",
                target_id=task_id,
                project_id=project_id,
                task_id=task_id,
                decision="approved",
                actor=actor,
                reason=(
                    "Sprint capability waiver copied to task execution; worker must implement the missing "
                    "capability or analyze alternatives according to task scope."
                ),
                metadata={"capability": capability, "action": "implement_missing_capability"},
            ),
        )


def _promoted_task_ids_by_candidate_title(candidates: list[sqlite3.Row]) -> dict[str, str]:
    return {
        candidate["title"]: candidate["promoted_task_id"]
        for candidate in candidates
        if candidate["status"] == "promoted" and candidate["promoted_task_id"]
    }


def _executable_task_dependencies(
    dependencies: list[str],
    *,
    promoted_task_by_candidate_title: dict[str, str],
) -> list[str]:
    executable_dependencies = []
    for dependency in dependencies:
        if dependency.startswith(("source_task:", "source:task:", "source_worker_run:", "source:worker_run:")):
            executable_dependencies.append(dependency)
            continue
        task_id = promoted_task_by_candidate_title.get(dependency)
        if task_id is not None:
            executable_dependencies.append(task_id)
    return executable_dependencies


def _validate_concrete_owned_paths(project_root: Path, owned_paths: list[str]) -> None:
    placeholder_fragments = [
        "discovered during code intelligence",
        "outside /target_repo",
        "ASEC workflow",
        "ASEC proposal",
    ]
    for path in owned_paths:
        if not isinstance(path, str) or not path.strip():
            raise ValueError("sprint task candidate owned path must be a non-empty string")
        if any(fragment in path for fragment in placeholder_fragments):
            raise ValueError(f"sprint task candidate owned path is not concrete: {path}")
        if Path(path).is_absolute():
            raise ValueError(f"sprint task candidate owned path must be repo-relative: {path}")
        relative = normalize_relative(project_root, path)
        if str(relative) in {"", "."}:
            raise ValueError("sprint task candidate owned path must not target the whole repo")
        target = project_root / relative
        if not target.exists() and "/" not in path and Path(path).suffix == "":
            raise ValueError(f"sprint task candidate owned path is not a concrete repository path: {path}")


def _validate_task_packaging_before_promotion(candidates: list[sqlite3.Row]) -> None:
    draft_candidates = [
        candidate
        for candidate in candidates
        if not (candidate["status"] == "promoted" and candidate["promoted_task_id"])
    ]
    issues = validate_split_task_fallback(draft_candidates)
    if issues:
        issue = issues[0]
        raise ValueError(
            "sprint task candidate packaging requires consolidation or split rationale: "
            f"candidate {issue.left_index} and candidate {issue.right_index}; "
            + "; ".join(issue.reasons)
        )


def _require_sprint_plan(conn: DatabaseConnection, sprint_plan_id: str) -> sqlite3.Row:
    row = sprint_work_repo.get_sprint_plan(conn, sprint_plan_id)
    if row is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    return row


def _require_matching_team_boundary(
    conn: DatabaseConnection,
    *,
    team_boundary_id: str,
    architecture_package_id: str,
) -> sqlite3.Row:
    row = sprint_work_repo.get_team_boundary(conn, team_boundary_id)
    if row is None:
        raise ValueError(f"team boundary not found: {team_boundary_id}")
    if row["architecture_package_id"] != architecture_package_id:
        raise ValueError("sprint task candidate team boundary must match sprint plan architecture package")
    return row


def _append_task_candidate_id(
    conn: DatabaseConnection,
    sprint_plan_id: str,
    candidate_id: str,
    updated_at: str,
) -> None:
    row = sprint_work_repo.get_sprint_plan_task_candidate_ids(conn, sprint_plan_id)
    task_candidate_ids = json.loads(row["task_candidate_ids"])
    task_candidate_ids.append(candidate_id)
    sprint_work_repo.update_sprint_plan_task_candidate_ids(
        conn,
        sprint_plan_id=sprint_plan_id,
        task_candidate_ids_json=json.dumps(task_candidate_ids),
        updated_at=updated_at,
    )
