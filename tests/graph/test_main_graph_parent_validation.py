from __future__ import annotations

import json
import sys

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task, get_task
from asec.monitoring.artifacts import read_artifact
from asec.monitoring.storage.repositories.artifacts import get_artifact
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_teams import (
    complete_worker_team,
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_tasks,
    list_worker_teams,
)
from tests.graph.test_main_graph_nodes import run_main_tick as _run_main_tick


def run_main_tick(*args, **kwargs):
    """These cover the retained legacy automatic parent-validation path."""
    kwargs.setdefault("automatic_team_recovery", True)
    return _run_main_tick(*args, **kwargs)


def test_main_tick_accepts_blocked_team_when_parent_validation_now_passes(conn, config):
    (config.root / ".asec").mkdir(exist_ok=True)
    (config.root / ".asec" / "parent-validation.json").write_text('{"ok": true}\n', encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Validation Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Finish stale parent",
            goal="Finish after a focused repair fixed the previous blocker.",
            owner_role="platform",
            owned_paths=["."],
            acceptance_criteria=["parent validation passes"],
            test_expectations=["python -m json.tool .asec/parent-validation.json"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Blocked validation slice",
                goal="Run stale validation.",
                owned_paths=["."],
                acceptance_criteria=["validation passes"],
                test_expectations=["python -m json.tool .asec/parent-validation.json"],
            )
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="blocked",
        blocker="old validation failure now fixed elsewhere",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")

    result = run_main_tick(conn, config, project_id=project_id)

    validation_action = next(action for action in result.actions if action.action_type == "parent_validation.reconcile")
    assert validation_action.status == "done"
    assert validation_action.metadata["passed"] is True
    apply_action = next(action for action in result.actions if action.action_type == "worker_team_review.apply")
    assert apply_action.metadata["decision"] == "accept"
    recommendations_action = next(
        action for action in result.actions if action.action_type == "task.post_review_recommendations.create"
    )
    assert recommendations_action.status == "done"
    assert recommendations_action.metadata["created"] is True
    assert get_task(conn, task_id)["status"] == "needs_review"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "succeeded"
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "accept"
    assert "pending_replan" not in team["metadata"]
    assert (
        team["metadata"]["post_review_recommendations"]["artifact_id"]
        == recommendations_action.metadata["artifact_id"]
    )
    artifact = get_artifact(conn, recommendations_action.metadata["artifact_id"])
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["completion"]["classification"] == "iteration"
    assert payload["completion"]["is_full_product_completion"] is False
    assert payload["validation_evidence"]["parent_validation_passed"] is True
    assert payload["validation_evidence"]["commands"] == ["python -m json.tool .asec/parent-validation.json"]
    assert payload["inactive_internal_slices"] == [
        {
            "worker_team_task_id": team_task_ids[0],
            "title": "Blocked validation slice",
            "previous_status": "blocked",
            "inactive_reason": "inactive_after_parent_validation_acceptance",
            "blocker": "old validation failure now fixed elsewhere",
            "owned_paths": ["."],
            "test_expectations": ["python -m json.tool .asec/parent-validation.json"],
        }
    ]
    assert 3 <= len(payload["next_suggested_tasks"]) <= 5
    assert payload["next_suggested_tasks"][0]["title"] == "Replace inactive slice: Blocked validation slice"


def test_main_tick_does_not_accept_result_contract_blocker_when_parent_validation_passes(conn, config):
    (config.root / ".asec").mkdir(exist_ok=True)
    (config.root / ".asec" / "parent-validation.json").write_text('{"ok": true}\n', encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Contract Blocker Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Audit product state",
            goal="Create a concrete audit report.",
            owner_role="platform",
            owned_paths=["."],
            acceptance_criteria=["audit report references concrete files"],
            test_expectations=["python -m json.tool .asec/parent-validation.json"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Audit current implementation",
                goal="Write the audit report.",
                owned_paths=["."],
                acceptance_criteria=["audit report references concrete files"],
                test_expectations=["python -m json.tool .asec/parent-validation.json"],
            )
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="failed",
        blocker=(
            "result_contract_error: deliverable D1 claimed satisfied docs_change without recorded changed files"
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    result = run_main_tick(conn, config, project_id=project_id)

    validation_action = next(action for action in result.actions if action.action_type == "parent_validation.reconcile")
    assert validation_action.status == "blocked"
    assert validation_action.metadata["passed"] is False
    assert validation_action.metadata["failure_records"][0]["error_class"] == "non_validation_retry_blocker"
    apply_action = next(action for action in result.actions if action.action_type == "worker_team_review.apply")
    assert apply_action.metadata["decision"] == "retry_all"
    assert get_task(conn, task_id)["status"] == "running"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert team["metadata"]["pending_replan"]["retry_internal_task_ids"] == team_task_ids
    assert "post_review_recommendations" not in team["metadata"]


def test_pending_replan_retry_loop_blocks_reused_continuation(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Validation Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Continue retryable implementation repair",
            goal="Finish retryable repair.",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["repair completes"],
            test_expectations=["python -m pytest specs"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Idempotent Order Reservation Hook continuation",
                goal="Repair order idempotency.",
                owned_paths=["pkg"],
                acceptance_criteria=["idempotent reservation works"],
                metadata={
                    "validation_scope": "deferred_parent",
                    "retry_mode": "implementation_repair",
                    "continued_from_worker_team_task_id": "original-slice",
                },
            )
        ],
    )[0]
    blocker = (
        "tool request failed (command_failed): stderr=ERROR: Wrong expression passed to '-k': "
        "order or reserve exactly once or reservation: at column 18: expected end of input; "
        "got identifier | stdout=collected 4 items\nno tests ran; exit_code=4"
    )
    review = {
        "worker_team_id": team_id,
        "schema_version": 5,
        "task_id": task_id,
        "project_id": project_id,
        "team_status": "blocked",
        "final_result_ref": None,
        "recommended_action": "retry_some",
        "reason": "retry concrete implementation repair",
        "policy_outcome": {"kind": "retryable_block", "owner": "worker_team", "retryable": True},
        "retry_internal_task_ids": [team_task_id],
        "retry_policies": {
            team_task_id: {
                "blocker_type": "validation_contract_error",
                "mode": "validation_only",
                "owner": "worker_team",
                "retryable": True,
            }
        },
        "accepted_internal_task_ids": [],
        "internal_tasks": [
            {
                "id": team_task_id,
                "sequence": 1,
                "title": "Idempotent Order Reservation Hook continuation",
                "status": "blocked",
                "worker_subloop_id": None,
                "result_ref": None,
                "blocker": blocker,
            }
        ],
    }
    history_item = {
        "decision": "retry_some",
        "review": review,
        "retry_internal_task_ids": [team_task_id],
    }
    conn.execute(
        "UPDATE worker_teams SET status = ?, metadata = ? WHERE id = ?",
        (
            "planning",
            json.dumps(
                {
                    "pending_replan": {
                        "retry_internal_task_ids": [team_task_id],
                        "review": review,
                        "requested_at": "2026-01-01T00:00:00+00:00",
                        "requested_by": "operator",
                    },
                    "parent_review_history": [history_item, history_item],
                },
                sort_keys=True,
            ),
            team_id,
        ),
    )
    conn.execute(
        "UPDATE worker_team_tasks SET status = ?, blocker = ? WHERE id = ?",
        ("blocked", blocker, team_task_id),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id, actor="test")
    assemble_task_context(conn, config, task_id, actor="test")
    conn.execute("UPDATE tasks SET status = ? WHERE id = ?", ("running", task_id))
    conn.commit()

    result = run_main_tick(conn, config, project_id=project_id)

    review_action = next(
        action
        for action in result.actions
        if action.action_type == "worker_team_review.apply"
        and action.metadata.get("decision") == "blocked_stale_retry_loop"
    )
    assert review_action.status == "blocked"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert "pending_replan" not in team["metadata"]
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "blocked_stale_retry_loop"


def test_main_tick_converges_already_applied_state_change_block_to_parent_blocked(conn, config):
    project_id = create_project(conn, config, ProjectCreate("State Change Block Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Repair owned-path contract",
            goal="Retry only after parent repair changes the slice contract.",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["owned-path contract is repaired"],
            test_expectations=["pytest specs"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Blocked ownership slice",
                goal="Repair ownership-sensitive slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["owned-path contract is repaired"],
                test_expectations=["pytest specs"],
            )
        ],
    )[0]
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_id,
        status="blocked",
        blocker="path expansion required before retry",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")
    review = {
        "worker_team_id": team_id,
        "schema_version": 5,
        "task_id": task_id,
        "project_id": project_id,
        "team_status": "blocked",
        "final_result_ref": None,
        "recommended_action": "retry_some",
        "reason": "state-changing repair is required before retry",
        "policy_outcome": {
            "kind": "retryable_block",
            "owner": "worker_team",
            "retryable": True,
            "reason": "state-changing repair is required before retry",
        },
        "retry_internal_task_ids": [team_task_id],
        "retry_policies": {},
        "failure_triages": {
            team_task_id: {
                "failure_class": "ownership_boundary",
                "reason_code": "ownership_boundary_requires_repair",
                "reason": "path expansion required before retry",
                "owner": "architect",
                "recommended_action": "expand_owned_paths_or_replan_slice_ownership",
                "retry_mode": "replan",
                "retryable": True,
                "same_slice_retry_allowed": False,
                "requires_state_change_before_retry": True,
                "repair_path": ["expand owned paths"],
                "retry_conditions": ["retry task owns the required path"],
                "evidence": {},
            }
        },
        "accepted_internal_task_ids": [],
        "internal_tasks": [
            {
                "id": team_task_id,
                "sequence": 1,
                "title": "Blocked ownership slice",
                "status": "blocked",
                "worker_subloop_id": None,
                "result_ref": None,
                "blocker": "path expansion required before retry",
            }
        ],
    }
    conn.execute(
        "UPDATE worker_teams SET metadata = ? WHERE id = ?",
        (
            json.dumps(
                {
                    "last_parent_review_decision": {
                        "decision": "blocked_state_change_required",
                        "review": review,
                        "retry_internal_task_ids": [team_task_id],
                        "policy_outcome": review["policy_outcome"],
                        "applied_at": "2026-01-01T00:00:00+00:00",
                        "actor": "orchestrator",
                    }
                },
                sort_keys=True,
            ),
            team_id,
        ),
    )
    conn.execute("UPDATE tasks SET status = ? WHERE id = ?", ("running", task_id))
    conn.commit()

    result = run_main_tick(conn, config, project_id=project_id)

    skip_action = next(
        action
        for action in result.actions
        if action.action_type == "worker_team_review.skip"
        and action.metadata.get("decision") == "blocked_state_change_required"
    )
    assert skip_action.status == "blocked"
    assert skip_action.metadata["parent_task_transitioned"] is True
    assert get_task(conn, task_id)["status"] == "blocked"


def test_main_tick_parent_validation_uses_external_repo_for_tool_policy(conn, config, tmp_path):
    target_repo = tmp_path / "target-repo"
    target_repo.mkdir()
    (target_repo / ".asec").mkdir()
    (target_repo / ".asec" / "parent-validation.json").write_text('{"ok": true}\n', encoding="utf-8")
    (target_repo / ".venv" / "bin").mkdir(parents=True)
    (target_repo / ".venv" / "bin" / "python").symlink_to(sys.executable)
    project_id = create_project(conn, config, ProjectCreate("External Validation Project", "Desc", str(target_repo)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Finish external stale parent",
            goal="Finish after external validation passes.",
            owner_role="platform",
            owned_paths=["."],
            acceptance_criteria=["external parent validation passes"],
            test_expectations=["python -m json.tool .asec/parent-validation.json"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Blocked external validation slice",
                goal="Run stale validation.",
                owned_paths=["."],
                acceptance_criteria=["validation passes"],
                test_expectations=["python -m json.tool .asec/parent-validation.json"],
            )
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="blocked",
        blocker="old external validation failure now fixed elsewhere",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")

    result = run_main_tick(conn, config, project_id=project_id)

    validation_action = next(action for action in result.actions if action.action_type == "parent_validation.reconcile")
    assert validation_action.status == "done"
    assert validation_action.metadata["passed"] is True
    apply_action = next(action for action in result.actions if action.action_type == "worker_team_review.apply")
    assert apply_action.metadata["decision"] == "accept"
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_blocks_retry_when_parent_validation_needs_allowlist(conn, config):
    (config.root / "validation.test.js").write_text(
        "const test = require('node:test');\n"
        "test('would pass if approved', () => {});\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Allowlist Validation Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Finish policy-blocked parent",
            goal="Do not retry workers when parent validation only needs allowlist approval.",
            owner_role="platform",
            owned_paths=["."],
            acceptance_criteria=["parent validation can run"],
            test_expectations=["npm start"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Blocked policy slice",
                goal="Run validation.",
                owned_paths=["."],
                acceptance_criteria=["validation passes"],
                test_expectations=["npm start"],
            )
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="blocked",
        blocker="validation command needs allowlist approval",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")

    result = run_main_tick(conn, config, project_id=project_id)

    validation_action = next(action for action in result.actions if action.action_type == "parent_validation.reconcile")
    assert validation_action.status == "blocked"
    assert validation_action.metadata["failure_records"][0]["error_class"] == "permission_denied"
    apply_action = next(action for action in result.actions if action.action_type == "worker_team_review.apply")
    assert apply_action.status == "blocked"
    assert apply_action.metadata["decision"] == "blocked_validation_policy"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "blocked"
    assert "pending_replan" not in team["metadata"]


def test_main_tick_accepts_reopened_pending_replan_when_parent_validation_now_passes(conn, config):
    (config.root / ".asec").mkdir(exist_ok=True)
    (config.root / ".asec" / "parent-validation.json").write_text('{"ok": true}\n', encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Reopened Validation Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Finish reopened stale parent",
            goal="Finish after validation proves the pending replan is stale.",
            owner_role="platform",
            owned_paths=["."],
            acceptance_criteria=["parent validation passes"],
            test_expectations=["python -m json.tool .asec/parent-validation.json"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Blocked stale slice",
                goal="Run stale validation.",
                owned_paths=["."],
                acceptance_criteria=["validation passes"],
            )
        ],
    )
    review = {
        "worker_team_id": team_id,
        "schema_version": 4,
        "task_id": task_id,
        "project_id": project_id,
        "team_status": "blocked",
        "final_result_ref": None,
        "recommended_action": "retry_all",
        "reason": "old validation failure",
        "policy_outcome": {"kind": "retryable_block", "owner": "worker_team", "retryable": True},
        "retry_internal_task_ids": [team_task_ids[0]],
        "retry_policies": {},
        "accepted_internal_task_ids": [],
        "internal_tasks": [
            {
                "id": team_task_ids[0],
                "sequence": 1,
                "title": "Blocked stale slice",
                "status": "blocked",
                "worker_subloop_id": None,
                "result_ref": None,
                "blocker": "old validation failure",
            }
        ],
    }
    conn.execute(
        "UPDATE worker_teams SET status = ?, metadata = ? WHERE id = ?",
        (
            "planning",
            json.dumps(
                {
                    "pending_replan": {
                        "retry_internal_task_ids": [team_task_ids[0]],
                        "review": review,
                        "requested_at": "2026-01-01T00:00:00+00:00",
                        "requested_by": "team_lead",
                    },
                    "last_parent_review_decision": {
                        "decision": "retry_all",
                        "review": review,
                        "retry_internal_task_ids": [team_task_ids[0]],
                    },
                },
                sort_keys=True,
            ),
            team_id,
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id, actor="test")
    assemble_task_context(conn, config, task_id, actor="test")
    conn.execute("UPDATE tasks SET status = ? WHERE id = ?", ("ready", task_id))
    conn.commit()

    result = run_main_tick(conn, config, project_id=project_id)

    validation_action = next(action for action in result.actions if action.action_type == "parent_validation.reconcile")
    assert validation_action.status == "done"
    assert validation_action.metadata["source"] == "pending_replan"
    apply_action = next(action for action in result.actions if action.action_type == "worker_team_review.apply")
    assert apply_action.metadata["decision"] == "accept"
    assert apply_action.metadata["source"] == "pending_replan"
    assert get_task(conn, task_id)["status"] == "needs_review"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "succeeded"
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "accept"
    assert "pending_replan" not in team["metadata"]


def test_main_tick_skips_pending_replan_validation_for_blocked_parent_task(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Blocked Replan Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Interrupted duplicate task",
            goal="This stale duplicate should not block unrelated planned work.",
            owner_role="platform",
            owned_paths=["."],
            acceptance_criteria=["stale work is isolated"],
            test_expectations=["python -m json.tool .asec/parent-validation.json"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Interrupted slice",
                goal="Was interrupted.",
                owned_paths=["."],
                acceptance_criteria=["retry later"],
            )
        ],
    )
    review = {
        "worker_team_id": team_id,
        "schema_version": 4,
        "task_id": task_id,
        "project_id": project_id,
        "team_status": "failed",
        "final_result_ref": None,
        "recommended_action": "retry_some",
        "reason": "interrupted duplicate",
        "policy_outcome": {"kind": "retryable_block", "owner": "worker_team", "retryable": True},
        "retry_internal_task_ids": [team_task_ids[0]],
        "retry_policies": {},
        "accepted_internal_task_ids": [],
        "internal_tasks": [
            {
                "id": team_task_ids[0],
                "sequence": 1,
                "title": "Interrupted slice",
                "status": "failed",
                "worker_subloop_id": None,
                "result_ref": None,
                "blocker": "worker model exited with code 130",
            }
        ],
    }
    conn.execute(
        "UPDATE worker_teams SET status = ?, metadata = ? WHERE id = ?",
        (
            "planning",
            json.dumps(
                {
                    "pending_replan": {
                        "retry_internal_task_ids": [team_task_ids[0]],
                        "review": review,
                        "requested_at": "2026-01-01T00:00:00+00:00",
                        "requested_by": "operator",
                    }
                },
                sort_keys=True,
            ),
            team_id,
        ),
    )
    conn.execute("UPDATE tasks SET status = ? WHERE id = ?", ("blocked", task_id))
    conn.commit()

    result = run_main_tick(conn, config, project_id=project_id)

    assert all(action.action_type != "parent_validation.reconcile" for action in result.actions)
    assert get_task(conn, task_id)["status"] == "blocked"


def test_main_tick_skips_pending_replan_validation_for_implementation_repair(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Repair Replan Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Repair implementation",
            goal="Repair a failed implementation after tests expose a bug.",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["implementation passes tests"],
            test_expectations=["python -m pytest specs"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Failed implementation slice",
                goal="Repair implementation.",
                owned_paths=["pkg"],
                acceptance_criteria=["tests pass"],
            )
        ],
    )
    review = {
        "worker_team_id": team_id,
        "schema_version": 4,
        "task_id": task_id,
        "project_id": project_id,
        "team_status": "failed",
        "final_result_ref": None,
        "recommended_action": "retry_all",
        "reason": "repair implementation contract",
        "policy_outcome": {"kind": "retryable_block", "owner": "worker_team", "retryable": True},
        "retry_internal_task_ids": [team_task_ids[0]],
        "retry_policies": {
            team_task_ids[0]: {
                "blocker_type": "implementation_repair",
                "mode": "implementation_repair",
                "owner": "worker_team",
                "retryable": True,
            }
        },
        "accepted_internal_task_ids": [],
        "internal_tasks": [
            {
                "id": team_task_ids[0],
                "sequence": 1,
                "title": "Failed implementation slice",
                "status": "failed",
                "worker_subloop_id": None,
                "result_ref": None,
                "blocker": "tool request failed: specs/spec_feature.py failed during pytest validation",
            }
        ],
    }
    conn.execute(
        "UPDATE worker_teams SET status = ?, metadata = ? WHERE id = ?",
        (
            "planning",
            json.dumps(
                {
                    "pending_replan": {
                        "retry_internal_task_ids": [team_task_ids[0]],
                        "review": review,
                        "requested_at": "2026-01-01T00:00:00+00:00",
                        "requested_by": "operator",
                    }
                },
                sort_keys=True,
            ),
            team_id,
        ),
    )
    conn.execute("UPDATE tasks SET status = ? WHERE id = ?", ("running", task_id))
    conn.commit()

    result = run_main_tick(conn, config, project_id=project_id)

    assert all(action.action_type != "parent_validation.reconcile" for action in result.actions)
    assert get_task(conn, task_id)["status"] == "running"


def test_main_tick_skips_pending_replan_validation_for_tool_loop_exhaustion(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Tool Loop Replan Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Repair incomplete implementation",
            goal="Continue implementation after the worker ran out of tool rounds.",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["implementation passes tests"],
            test_expectations=["python -m pytest specs"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Promotion repair continuation",
                goal="Finish the missing implementation.",
                owned_paths=["pkg"],
                acceptance_criteria=["tests pass"],
            )
        ],
    )
    live_blocker = (
        "blocker_type:other; worker tool loop reached max_tool_rounds before completion; "
        "Recorded prior failures: specs/spec_marketplace_ops.py::test_quote_order_fulfillment_and_report"
    )
    review = {
        "worker_team_id": team_id,
        "schema_version": 4,
        "task_id": task_id,
        "project_id": project_id,
        "team_status": "failed",
        "final_result_ref": None,
        "recommended_action": "retry_some",
        "reason": "retry the incomplete continuation",
        "policy_outcome": {"kind": "retryable_block", "owner": "worker_team", "retryable": True},
        "retry_internal_task_ids": [team_task_ids[0]],
        "retry_policies": {
            team_task_ids[0]: {
                "blocker_type": "unknown",
                "mode": "human_review",
                "owner": "operator",
                "retryable": False,
            }
        },
        "accepted_internal_task_ids": [],
        "internal_tasks": [
            {
                "id": team_task_ids[0],
                "sequence": 1,
                "title": "Promotion repair continuation",
                "status": "blocked",
                "worker_subloop_id": None,
                "result_ref": None,
                "blocker": live_blocker,
            }
        ],
    }
    conn.execute(
        "UPDATE worker_teams SET status = ?, metadata = ? WHERE id = ?",
        (
            "planning",
            json.dumps(
                {
                    "pending_replan": {
                        "retry_internal_task_ids": [team_task_ids[0]],
                        "review": review,
                        "requested_at": "2026-01-01T00:00:00+00:00",
                        "requested_by": "operator",
                    }
                },
                sort_keys=True,
            ),
            team_id,
        ),
    )
    conn.execute(
        "UPDATE worker_team_tasks SET status = ?, blocker = ? WHERE id = ?",
        ("blocked", live_blocker, team_task_ids[0]),
    )
    conn.execute("UPDATE tasks SET status = ? WHERE id = ?", ("running", task_id))
    conn.commit()

    result = run_main_tick(conn, config, project_id=project_id)

    assert all(action.action_type != "parent_validation.reconcile" for action in result.actions)
    assert get_task(conn, task_id)["status"] == "running"
