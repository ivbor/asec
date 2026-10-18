import json

import pytest

from asec.monitoring.audit import list_events
from asec.control.approvals import list_approvals
from asec.monitoring.artifacts import read_artifact
from asec.control.models import ProjectCreate
from asec.planning.models import InterviewTurnCreate, RequirementsUpdate
from asec.planning.pm import answer_interview_turn, ask_next_questions, create_interview_turn, list_interview_turns
from asec.planning.pm_clarifications import create_pm_clarification_turn
from asec.control.workflow_gates import list_workflow_gates
from asec.control.projects import create_project
from asec.planning.requirements import (
    approve_requirements,
    check_completeness,
    get_requirements,
    reject_requirements,
    summarize_requirements,
    update_requirements,
)
from asec.planning.requirements_history import list_requirements_history


def make_project(conn, config):
    return create_project(conn, config, ProjectCreate("Phase 1", "Vague goal", "."))


def test_vague_goal_can_become_structured_requirements(conn, config):
    project_id = make_project(conn, config)
    update_requirements(
        conn,
        config,
        RequirementsUpdate(
            project_id=project_id,
            target_users=["technical founder"],
            core_workflows=["create project", "clarify requirements"],
            data_model_expectations=["projects", "requirements", "interview turns"],
            integrations=["codex cli"],
            confirmed_requirements=["supervised PM loop"],
            assumptions=["single active client per launch"],
            acceptance_criteria=["incomplete requirements cannot be approved"],
            non_functional_requirements=["auditable state transitions"],
        ),
    )
    row = get_requirements(conn, project_id)
    assert "technical founder" in row["target_users"]
    assert check_completeness(conn, project_id)["complete"] is True
    summary = summarize_requirements(conn, config, project_id)
    assert "Target users" in summary
    assert "Acceptance criteria" in summary


def test_requirements_gate_refuses_incomplete_requirements(conn, config):
    project_id = make_project(conn, config)
    update_requirements(
        conn,
        config,
        RequirementsUpdate(project_id=project_id, target_users=["operator"]),
    )
    status = check_completeness(conn, project_id)
    assert status["complete"] is False
    assert "core_workflows" in status["missing"]
    with pytest.raises(ValueError, match="incomplete"):
        approve_requirements(conn, config, project_id)


def test_requirements_gate_refuses_unresolved_open_questions(conn, config):
    project_id = make_project(conn, config)
    update_requirements(
        conn,
        config,
        RequirementsUpdate(
            project_id=project_id,
            target_users=["operator"],
            core_workflows=["interview"],
            data_model_expectations=["requirements"],
            integrations=["none"],
            assumptions=["supervised"],
            acceptance_criteria=["requirements approval is blocked while questions remain"],
            non_functional_requirements=["local first"],
            open_questions=["Which workflow should launch first?"],
        ),
    )

    status = check_completeness(conn, project_id)

    assert status["complete"] is False
    assert "open_questions" in status["missing"]
    with pytest.raises(ValueError, match="open_questions"):
        approve_requirements(conn, config, project_id)


def test_user_can_approve_edit_and_reject_requirements(conn, config):
    project_id = make_project(conn, config)
    update_requirements(
        conn,
        config,
        RequirementsUpdate(
            project_id=project_id,
            target_users=["operator"],
            core_workflows=["interview"],
            data_model_expectations=["requirements"],
            integrations=["none"],
            assumptions=["supervised"],
            acceptance_criteria=["approval works"],
            non_functional_requirements=["local first"],
        ),
    )
    approve_requirements(conn, config, project_id)
    assert get_requirements(conn, project_id)["approval_status"] == "approved"
    approvals = list_approvals(conn, target_type="requirements", target_id=project_id)
    assert [(row["decision"], row["actor"]) for row in approvals] == [("approved", "operator")]
    update_requirements(conn, config, RequirementsUpdate(project_id=project_id, open_questions=["new issue"]))
    assert get_requirements(conn, project_id)["approval_status"] == "pending"
    reject_requirements(conn, config, project_id)
    assert get_requirements(conn, project_id)["approval_status"] == "rejected"
    approvals = list_approvals(conn, target_type="requirements", target_id=project_id)
    assert [row["decision"] for row in approvals] == ["approved", "rejected"]


def test_requirements_update_records_structured_history(conn, config):
    project_id = make_project(conn, config)
    update_requirements(conn, config, RequirementsUpdate(project_id=project_id, target_users=["operator"]))
    history = list_requirements_history(conn, project_id)
    assert len(history) == 1
    row = history[0]
    assert row["change_type"] == "update"
    assert json.loads(row["changed_fields"]) == ["target_users"]
    assert json.loads(row["before_values"]) == {"target_users": []}
    assert json.loads(row["after_values"]) == {"target_users": ["operator"]}
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (row["artifact_id"],)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["project_id"] == project_id
    assert payload["changed_fields"] == ["target_users"]


def test_requirements_noop_update_skips_history(conn, config):
    project_id = make_project(conn, config)
    update_requirements(conn, config, RequirementsUpdate(project_id=project_id, target_users=["operator"]))
    update_requirements(conn, config, RequirementsUpdate(project_id=project_id, target_users=["operator"]))
    assert len(list_requirements_history(conn, project_id)) == 1


def test_editing_approved_requirements_records_approval_invalidation(conn, config):
    project_id = make_project(conn, config)
    update_requirements(
        conn,
        config,
        RequirementsUpdate(
            project_id=project_id,
            target_users=["operator"],
            core_workflows=["interview"],
            data_model_expectations=["requirements"],
            integrations=["none"],
            assumptions=["supervised"],
            acceptance_criteria=["approval works"],
            non_functional_requirements=["local first"],
        ),
    )
    approve_requirements(conn, config, project_id)
    update_requirements(conn, config, RequirementsUpdate(project_id=project_id, open_questions=["new issue"]))
    row = list_requirements_history(conn, project_id)[-1]
    assert row["change_type"] == "update"
    assert row["approval_status_before"] == "approved"
    assert row["approval_status_after"] == "pending"


def test_approval_and_rejection_record_status_history(conn, config):
    project_id = make_project(conn, config)
    update_requirements(
        conn,
        config,
        RequirementsUpdate(
            project_id=project_id,
            target_users=["operator"],
            core_workflows=["interview"],
            data_model_expectations=["requirements"],
            integrations=["none"],
            assumptions=["supervised"],
            acceptance_criteria=["approval works"],
            non_functional_requirements=["local first"],
        ),
    )
    approve_requirements(conn, config, project_id)
    reject_requirements(conn, config, project_id)
    history = list_requirements_history(conn, project_id)
    assert [row["change_type"] for row in history[-2:]] == ["approve", "reject"]
    assert history[-2]["approval_status_before"] == "pending"
    assert history[-2]["approval_status_after"] == "approved"
    assert history[-1]["approval_status_before"] == "approved"
    assert history[-1]["approval_status_after"] == "rejected"


def test_pm_questions_and_answers_are_persisted_and_audited(conn, config):
    project_id = make_project(conn, config)
    questions = ask_next_questions(conn, config, project_id, limit=2)
    assert len(questions) == 2
    turns = list_interview_turns(conn, project_id)
    assert len(turns) == 2
    answer_interview_turn(conn, config, turns[0]["id"], "Developers and technical founders")
    updated = list_interview_turns(conn, project_id)[0]
    assert updated["answer"] == "Developers and technical founders"
    requirements = get_requirements(conn, project_id)
    assert "Developers and technical founders" in requirements["target_users"]
    turn_id = create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(project_id=project_id, question="What is out of scope?", answer="Deployment"),
    )
    assert turn_id
    event_types = [event["event_type"] for event in list_events(conn, limit=10)]
    assert "pm_interview.turn_created" in event_types
    assert "pm_interview.answered" in event_types


def test_pm_clarification_turns_open_and_resolve_workflow_gates(conn, config):
    project_id = make_project(conn, config)
    turn_id = create_pm_clarification_turn(
        conn,
        config,
        project_id=project_id,
        question="Which retention policy should architecture assume?",
        source=f"architecture_council:{project_id}:1",
        metadata={"origin": "architecture_council", "question_index": 1},
    )

    turn = list_interview_turns(conn, project_id)[0]
    assert turn["id"] == turn_id
    assert turn["origin"] == "architecture_council"
    assert turn["purpose"] == "clarification"
    assert json.loads(turn["metadata"])["question_index"] == 1
    gates = list_workflow_gates(conn, project_id=project_id)
    assert len(gates) == 1
    assert gates[0]["gate_type"] == "architecture_clarification"
    assert gates[0]["target_id"] == turn_id
    assert gates[0]["allowed_actions"] == ["answer_pm_turn"]

    answer_interview_turn(conn, config, turn_id, "Use compact normalized records.")

    assert list_workflow_gates(conn, project_id=project_id) == []
    resolved = list_workflow_gates(conn, project_id=project_id, status="resolved")
    assert resolved[0]["resolution"] == "answered"
