import json

import pytest

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import TaskCreate
from asec.control.states import transition_task
from asec.control.tasks import create_task
from asec.monitoring.audit import list_events
from asec.planning.architecture_versions import create_architecture_package_revision
from asec.planning.models import ArchitecturePackageRevisionCreate
from asec.planning.sprint_plans import create_sprint_plan
from asec.planning.sprint_tasks import get_sprint_task_candidate, list_sprint_task_candidates
from asec.worker.models import WorkerResultCreate, WorkerReviewCreate, WorkerRunCreate
from asec.worker.workers import (
    create_follow_up_task_candidate_from_worker_blocker,
    create_follow_up_task_candidates_from_worker_review,
    create_worker_review,
    create_worker_run,
    list_worker_reviews,
    submit_worker_result,
)
from tests.planning.test_architecture_versions import make_approved_package
from tests.planning.test_sprint_plans import sprint_plan_create


def test_worker_review_required_changes_create_draft_sprint_task_candidates(conn, config):
    project_id, task_id, run_id, plan_id = reviewed_worker_run_with_sprint_plan(
        conn,
        config,
        required_changes=["Add regression coverage for the worker module"],
    )

    candidate_ids = create_follow_up_task_candidates_from_worker_review(
        conn,
        config,
        worker_run_id=run_id,
        sprint_plan_id=plan_id,
    )
    repeated_ids = create_follow_up_task_candidates_from_worker_review(
        conn,
        config,
        worker_run_id=run_id,
        sprint_plan_id=plan_id,
    )

    assert repeated_ids == candidate_ids
    candidates = list_sprint_task_candidates(conn, sprint_plan_id=plan_id)
    assert [candidate["id"] for candidate in candidates] == candidate_ids
    candidate = candidates[0]
    assert candidate["project_id"] == project_id
    assert candidate["title"] == "Address worker review change: Add regression coverage for the worker module"
    assert candidate["status"] == "draft"
    assert json.loads(candidate["owned_paths"]) == ["pkg"]
    assert json.loads(candidate["acceptance_criteria"]) == [
        "required change addressed: Add regression coverage for the worker module"
    ]
    assert json.loads(candidate["test_expectations"]) == ["manual review verifies required change"]
    assert json.loads(candidate["dependencies"]) == [f"source_task:{task_id}"]
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert json.loads(candidate["risk_notes"]) == [
        f"source:worker_run:{run_id}",
        f"source:worker_review:{review['id']}",
        "required_change_index:0",
    ]
    link = conn.execute(
        "SELECT * FROM worker_review_follow_up_task_candidates WHERE worker_review_id = ?",
        (review["id"],),
    ).fetchone()
    assert link["sprint_task_candidate_id"] == candidate_ids[0]
    event = next(
        event
        for event in list_events(conn, limit=20)
        if event["event_type"] == "worker_review.follow_up_task_candidates_created"
    )
    assert json.loads(event["metadata"])["candidate_ids"] == candidate_ids


def test_worker_blocker_report_creates_draft_sprint_task_candidate(conn, config):
    project_id, task_id, run_id, plan_id = blocker_worker_run_with_sprint_plan(conn, config)

    candidate_id = create_follow_up_task_candidate_from_worker_blocker(
        conn,
        config,
        worker_run_id=run_id,
        sprint_plan_id=plan_id,
    )
    repeated_id = create_follow_up_task_candidate_from_worker_blocker(
        conn,
        config,
        worker_run_id=run_id,
        sprint_plan_id=plan_id,
    )

    assert repeated_id == candidate_id
    candidates = list_sprint_task_candidates(conn, sprint_plan_id=plan_id)
    assert [candidate["id"] for candidate in candidates] == [candidate_id]
    candidate = candidates[0]
    assert candidate["project_id"] == project_id
    assert candidate["title"] == "Add missing owned path for worker repair"
    assert candidate["status"] == "draft"
    assert json.loads(candidate["owned_paths"]) == ["asec/new_module.py"]
    assert json.loads(candidate["acceptance_criteria"]) == ["repair module path is represented in task scope"]
    assert json.loads(candidate["test_expectations"]) == ["pytest tests/test_workers.py"]
    assert json.loads(candidate["dependencies"]) == [f"source_task:{task_id}"]
    assert json.loads(candidate["required_capabilities"]) == ["filesystem_write"]
    assert json.loads(candidate["risk_notes"]) == [
        "scope expansion requires review",
        f"source:worker_run:{run_id}",
        "blocker_type:missing_owned_path",
    ]
    link = conn.execute(
        "SELECT * FROM worker_blocker_follow_up_task_candidates WHERE worker_run_id = ?",
        (run_id,),
    ).fetchone()
    assert link["sprint_task_candidate_id"] == candidate_id
    event = next(
        event
        for event in list_events(conn, limit=20)
        if event["event_type"] == "worker_blocker.follow_up_task_candidate_created"
    )
    assert json.loads(event["metadata"])["candidate_id"] == candidate_id


def test_worker_blocker_follow_up_normalizes_target_repo_owned_paths(conn, config):
    _, _, run_id, plan_id = blocker_worker_run_with_sprint_plan(
        conn,
        config,
        suggested_owned_paths=["/target_repo/excel_parcer/excel_parcer/migrations/0001_initial.py"],
    )

    candidate_id = create_follow_up_task_candidate_from_worker_blocker(
        conn,
        config,
        worker_run_id=run_id,
        sprint_plan_id=plan_id,
    )

    candidate = get_sprint_task_candidate(conn, candidate_id)
    assert json.loads(candidate["owned_paths"]) == ["excel_parcer/excel_parcer/migrations/0001_initial.py"]


def test_worker_blocker_follow_up_requires_blocker_report(conn, config):
    _, _, run_id, plan_id = reviewed_worker_run_with_sprint_plan(conn, config, required_changes=[])

    with pytest.raises(ValueError, match="no blocker report"):
        create_follow_up_task_candidate_from_worker_blocker(
            conn,
            config,
            worker_run_id=run_id,
            sprint_plan_id=plan_id,
        )


def test_worker_blocker_follow_up_rejects_empty_suggested_task_candidate(conn, config):
    _, _, run_id, plan_id = blocker_worker_run_with_sprint_plan(conn, config)
    worker_run = conn.execute("SELECT result_ref FROM worker_runs WHERE id = ?", (run_id,)).fetchone()
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (worker_run["result_ref"],)).fetchone()
    payload_path = config.root / artifact["content_ref"]
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["blocker_report"]["suggested_task_candidate"] = {
        "title": "",
        "goal": "",
        "owner_role": "",
        "owned_paths": [],
        "acceptance_criteria": [],
        "test_expectations": [],
        "dependencies": [],
        "required_capabilities": [],
        "risk_notes": [],
    }
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="suggested task candidate is empty"):
        create_follow_up_task_candidate_from_worker_blocker(
            conn,
            config,
            worker_run_id=run_id,
            sprint_plan_id=plan_id,
        )

    assert conn.execute("SELECT COUNT(*) AS count FROM sprint_task_candidates").fetchone()["count"] == 0


def test_worker_review_follow_up_requires_required_changes(conn, config):
    _, _, run_id, plan_id = reviewed_worker_run_with_sprint_plan(conn, config, required_changes=[])

    with pytest.raises(ValueError, match="no required changes"):
        create_follow_up_task_candidates_from_worker_review(
            conn,
            config,
            worker_run_id=run_id,
            sprint_plan_id=plan_id,
        )



def reviewed_worker_run_with_sprint_plan(conn, config, *, required_changes: list[str]):
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update worker module",
            goal="Change worker module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["worker module is updated"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(worker_run_id=run_id, changed_files=["pkg/module.py"]),
    )
    create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="request_changes" if required_changes else "approve",
            required_changes=required_changes,
        ),
    )
    return project_id, task_id, run_id, plan_id


def blocker_worker_run_with_sprint_plan(conn, config, suggested_owned_paths=None):
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update worker module",
            goal="Change worker module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["worker module is updated"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=["missing owned path"],
            blocker_report={
                "blocker_type": "missing_owned_path",
                "blocked_on": "asec/new_module.py",
                "evidence": ["tool request would be out of scope"],
                "why_worker_cannot_continue": "The current task owns only pkg.",
                "recommended_repair": "Create a scoped follow-up task.",
                "suggested_task_candidate": {
                    "title": "Add missing owned path for worker repair",
                    "goal": "Allow the repair module to be created safely.",
                    "owner_role": "platform",
                    "owned_paths": suggested_owned_paths or ["asec/new_module.py"],
                    "acceptance_criteria": ["repair module path is represented in task scope"],
                    "test_expectations": ["pytest tests/test_workers.py"],
                    "dependencies": [f"source_task:{task_id}"],
                    "required_capabilities": ["filesystem_write"],
                    "risk_notes": ["scope expansion requires review"],
                },
            },
        ),
    )
    return project_id, task_id, run_id, plan_id
