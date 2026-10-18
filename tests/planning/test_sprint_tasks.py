import json

import pytest

from asec.planning.architecture_versions import create_architecture_package_revision
from asec.monitoring.audit import list_events
from asec.control.capabilities import upsert_capability
from asec.control.capability_reports import create_capability_check_report
from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import CapabilityCheckReportCreate
from asec.planning.models import ArchitecturePackageRevisionCreate, SprintTaskCandidateCreate, TeamBoundaryCreate
from asec.planning.sprint_plans import approve_sprint_plan, create_sprint_plan, get_sprint_plan
from asec.planning.sprint_tasks import (
    create_sprint_task_candidate,
    get_sprint_task_candidate,
    list_sprint_task_candidates,
    promote_sprint_task_candidates,
)
from asec.control.states import transition_task, validate_worker_dispatch_readiness
from asec.control.tasks import get_task
from asec.planning.team_boundaries import create_team_boundary
from tests.planning.test_architecture_versions import make_approved_package, make_approved_package_for_project
from tests.planning.test_sprint_plans import sprint_plan_create


def make_sprint_plan(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(
        conn,
        config,
        sprint_plan_create(project_id, package_id, revision_id),
    )
    return project_id, package_id, plan_id


def assemble_context_for_task(conn, config, project_id, task_id):
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)


def sprint_task_candidate_create(
    sprint_plan_id: str,
    project_id: str,
    *,
    team_boundary_id: str | None = None,
    **overrides,
) -> SprintTaskCandidateCreate:
    data = {
        "sprint_plan_id": sprint_plan_id,
        "project_id": project_id,
        "title": "Add sprint task persistence",
        "goal": "Store task candidates with ownership and verification criteria",
        "owner_role": "platform",
        "owned_paths": ["asec/sprint_tasks.py"],
        "acceptance_criteria": ["candidate can be persisted and listed"],
        "test_expectations": ["pytest tests/test_sprint_tasks.py"],
        "team_boundary_id": team_boundary_id,
        "dependencies": [],
        "required_capabilities": ["sqlite"],
        "risk_notes": ["plan task id list can drift"],
    }
    data.update(overrides)
    return SprintTaskCandidateCreate(**data)


def make_team_boundary(conn, config, package_id: str) -> str:
    return create_team_boundary(
        conn,
        config,
        TeamBoundaryCreate(
            architecture_package_id=package_id,
            name="Platform",
            responsibilities=["Persistence"],
            owned_paths=["asec"],
            interfaces=["SQLite"],
        ),
    )


def test_sprint_task_candidate_can_be_created_and_listed(conn, config):
    project_id, package_id, plan_id = make_sprint_plan(conn, config)
    boundary_id = make_team_boundary(conn, config, package_id)

    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id, team_boundary_id=boundary_id),
        actor="planner",
    )

    row = get_sprint_task_candidate(conn, candidate_id)
    assert row["sprint_plan_id"] == plan_id
    assert row["project_id"] == project_id
    assert row["team_boundary_id"] == boundary_id
    assert row["status"] == "draft"
    assert json.loads(row["owned_paths"]) == ["asec/sprint_tasks.py"]
    assert json.loads(row["dependencies"]) == []
    assert json.loads(row["required_capabilities"]) == ["sqlite"]
    assert json.loads(row["acceptance_criteria"]) == ["candidate can be persisted and listed"]
    assert json.loads(row["test_expectations"]) == ["pytest tests/test_sprint_tasks.py"]
    assert json.loads(row["risk_notes"]) == ["plan task id list can drift"]
    assert list_sprint_task_candidates(conn, sprint_plan_id=plan_id)[0]["id"] == candidate_id
    assert list_sprint_task_candidates(conn, project_id=project_id)[0]["id"] == candidate_id
    assert list_sprint_task_candidates(conn, team_boundary_id=boundary_id)[0]["id"] == candidate_id
    assert json.loads(get_sprint_plan(conn, plan_id)["task_candidate_ids"]) == [candidate_id]
    event = next(
        event for event in list_events(conn, limit=5)
        if event["event_type"] == "sprint_task_candidate.created"
    )
    assert json.loads(event["metadata"])["sprint_plan_id"] == plan_id


def test_sprint_task_candidate_requires_existing_plan(conn, config):
    with pytest.raises(ValueError, match="sprint plan not found"):
        create_sprint_task_candidate(
            conn,
            config,
            sprint_task_candidate_create("missing", "project-1"),
        )


def test_sprint_task_candidate_rejects_project_mismatch(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)

    with pytest.raises(ValueError, match="project must match sprint plan"):
        create_sprint_task_candidate(
            conn,
            config,
            sprint_task_candidate_create(plan_id, f"{project_id}-other"),
        )


def test_sprint_task_candidate_requires_matching_team_boundary(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    other_package_id = make_approved_package_for_project(conn, config, project_id)
    other_boundary_id = make_team_boundary(conn, config, other_package_id)

    with pytest.raises(ValueError, match="team boundary must match"):
        create_sprint_task_candidate(
            conn,
            config,
            sprint_task_candidate_create(plan_id, project_id, team_boundary_id=other_boundary_id),
        )


def test_sprint_task_candidate_rejects_missing_team_boundary(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)

    with pytest.raises(ValueError, match="team boundary not found"):
        create_sprint_task_candidate(
            conn,
            config,
            sprint_task_candidate_create(plan_id, project_id, team_boundary_id="missing"),
        )


def test_sprint_task_candidate_rejects_vague_parent_acceptance(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)

    with pytest.raises(ValueError, match="parent contract is incomplete"):
        create_sprint_task_candidate(
            conn,
            config,
            sprint_task_candidate_create(plan_id, project_id, acceptance_criteria=["done"]),
        )


def test_sprint_task_candidate_rejects_validation_unrelated_to_acceptance(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)

    with pytest.raises(ValueError, match="test_expectations must either be executable commands"):
        create_sprint_task_candidate(
            conn,
            config,
            sprint_task_candidate_create(
                plan_id,
                project_id,
                acceptance_criteria=["candidate can be persisted and listed"],
                test_expectations=["manual review confirms unrelated billing screens"],
            ),
        )


def approve_plan_for_promotion(conn, config, project_id: str, plan_id: str) -> None:
    upsert_capability(
        conn,
        project_id=project_id,
        name="sqlite",
        kind="database",
        status="available",
    )
    create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id),
    )
    approve_sprint_plan(conn, config, plan_id, actor="lead")


def test_sprint_task_candidates_promote_to_executable_tasks_after_approval(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)

    task_ids = promote_sprint_task_candidates(conn, config, plan_id, actor="planner")

    assert len(task_ids) == 1
    task = get_task(conn, task_ids[0])
    assert task["project_id"] == project_id
    assert task["sprint_id"] == plan_id
    assert task["title"] == "Add sprint task persistence"
    assert task["goal"] == "Store task candidates with ownership and verification criteria"
    assert task["owner_role"] == "platform"
    assert task["status"] == "planned"
    assert json.loads(task["owned_paths"]) == ["asec/sprint_tasks.py"]
    assert json.loads(task["dependencies"]) == []
    assert json.loads(task["required_capabilities"]) == ["sqlite"]
    assert json.loads(task["acceptance_criteria"]) == ["candidate can be persisted and listed"]
    assert json.loads(task["test_expectations"]) == ["pytest tests/test_sprint_tasks.py"]
    candidate = get_sprint_task_candidate(conn, candidate_id)
    assert candidate["status"] == "promoted"
    assert candidate["promoted_task_id"] == task_ids[0]
    event_types = [event["event_type"] for event in list_events(conn, limit=10)]
    assert "task.created" in event_types
    assert "sprint_task_candidate.promoted" in event_types


def test_sprint_task_promotion_resolves_candidate_title_dependencies(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(
            plan_id,
            project_id,
            title="Prepare code intelligence",
            owned_paths=["asec/code_intelligence"],
            dependencies=[],
        ),
    )
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(
            plan_id,
            project_id,
            title="Assess backend parser",
            owned_paths=["asec/backend"],
            dependencies=["Prepare code intelligence", "Mounted /target_repo availability"],
        ),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)

    first_task_id, second_task_id = promote_sprint_task_candidates(conn, config, plan_id, actor="planner")

    assert json.loads(get_task(conn, first_task_id)["dependencies"]) == []
    assert json.loads(get_task(conn, second_task_id)["dependencies"]) == [first_task_id]


def test_sprint_task_promotion_rejects_unresolved_parent_dependency(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(
            plan_id,
            project_id,
            dependencies=["Prepare missing API"],
        ),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)

    with pytest.raises(ValueError, match="dependency must reference"):
        promote_sprint_task_candidates(conn, config, plan_id, actor="planner")


def test_sprint_task_promotion_rejects_placeholder_owned_paths(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(
            plan_id,
            project_id,
            owned_paths=["/target_repo backend paths discovered during code intelligence"],
            dependencies=[],
        ),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)

    with pytest.raises(ValueError, match="owned path is not concrete"):
        promote_sprint_task_candidates(conn, config, plan_id, actor="planner")


@pytest.mark.parametrize(
    ("owned_path", "message"),
    [
        ("/tmp/outside.py", "owned path must be repo-relative"),
        ("../outside.py", "path is outside project root"),
        (".", "owned path must not target the whole repo"),
    ],
)
def test_sprint_task_promotion_rejects_invalid_owned_path_scope(conn, config, owned_path, message):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(
            plan_id,
            project_id,
            owned_paths=[owned_path],
            dependencies=[],
        ),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)

    with pytest.raises(ValueError, match=message):
        promote_sprint_task_candidates(conn, config, plan_id, actor="planner")


def test_sprint_task_candidate_rejects_empty_owned_path_at_parent_contract_gate(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)

    with pytest.raises(ValueError, match="owned_paths must identify"):
        create_sprint_task_candidate(
            conn,
            config,
            sprint_task_candidate_create(
                plan_id,
                project_id,
                owned_paths=[""],
                dependencies=[],
            ),
        )


def test_sprint_task_candidate_promotion_requires_approved_plan(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )

    with pytest.raises(ValueError, match="approved sprint plan"):
        promote_sprint_task_candidates(conn, config, plan_id)


def test_sprint_task_promotion_blocks_groupable_candidates_without_split_rationale(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id, dependencies=[]),
    )
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(
            plan_id,
            project_id,
            dependencies=[],
        ),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)

    with pytest.raises(ValueError, match="packaging requires consolidation or split rationale"):
        promote_sprint_task_candidates(conn, config, plan_id)


def test_sprint_task_promotion_allows_groupable_candidates_with_split_rationale(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(
            plan_id,
            project_id,
            dependencies=[],
            risk_notes=["Split rationale: keep persistence and validation review separate."],
        ),
    )
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id, dependencies=[]),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)

    task_ids = promote_sprint_task_candidates(conn, config, plan_id)

    assert len(task_ids) == 2


def test_sprint_task_candidate_promotion_is_idempotent(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)

    first = promote_sprint_task_candidates(conn, config, plan_id)
    second = promote_sprint_task_candidates(conn, config, plan_id)

    assert second == first
    rows = conn.execute("SELECT id FROM tasks WHERE sprint_id = ?", (plan_id,)).fetchall()
    assert [row["id"] for row in rows] == first


def test_promoted_sprint_task_can_dispatch_after_sprint_approval(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)
    task_id = promote_sprint_task_candidates(conn, config, plan_id)[0]

    assemble_context_for_task(conn, config, project_id, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    readiness = validate_worker_dispatch_readiness(conn, task_id)
    transition_task(conn, config, task_id=task_id, new_status="running")

    assert readiness["task_id"] == task_id
    assert readiness["project_id"] == project_id
    assert readiness["sprint_plan_id"] == plan_id
    assert readiness["sprint_approval_id"] is not None
    assert readiness["sprint_task_candidate_id"] == candidate_id
    assert readiness["ready"] is True
    assert readiness["warnings"] == []
    assert get_task(conn, task_id)["status"] == "running"


def test_sprint_task_dispatch_requires_approval_ledger_evidence(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)
    task_id = promote_sprint_task_candidates(conn, config, plan_id)[0]
    conn.execute("DELETE FROM approvals WHERE target_type = 'sprint_plan' AND target_id = ?", (plan_id,))

    assemble_context_for_task(conn, config, project_id, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")

    with pytest.raises(ValueError, match="sprint approval ledger evidence"):
        transition_task(conn, config, task_id=task_id, new_status="running")


def test_sprint_task_dispatch_requires_promoted_candidate_link(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    approve_plan_for_promotion(conn, config, project_id, plan_id)
    task_id = promote_sprint_task_candidates(conn, config, plan_id)[0]
    conn.execute("UPDATE sprint_task_candidates SET promoted_task_id = NULL WHERE sprint_plan_id = ?", (plan_id,))

    assemble_context_for_task(conn, config, project_id, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")

    with pytest.raises(ValueError, match="promoted sprint task candidate"):
        transition_task(conn, config, task_id=task_id, new_status="running")
