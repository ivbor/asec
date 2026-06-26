import pytest

from asec.audit import list_events
from asec.models import InterviewTurnCreate, ProjectCreate, RequirementsUpdate
from asec.pm import answer_interview_turn, ask_next_questions, create_interview_turn, list_interview_turns
from asec.projects import create_project
from asec.requirements import (
    approve_requirements,
    check_completeness,
    get_requirements,
    reject_requirements,
    summarize_requirements,
    update_requirements,
)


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
    update_requirements(conn, config, RequirementsUpdate(project_id=project_id, open_questions=["new issue"]))
    assert get_requirements(conn, project_id)["approval_status"] == "pending"
    reject_requirements(conn, config, project_id)
    assert get_requirements(conn, project_id)["approval_status"] == "rejected"


def test_pm_questions_and_answers_are_persisted_and_audited(conn, config):
    project_id = make_project(conn, config)
    questions = ask_next_questions(conn, config, project_id, limit=2)
    assert len(questions) == 2
    turns = list_interview_turns(conn, project_id)
    assert len(turns) == 2
    answer_interview_turn(conn, config, turns[0]["id"], "Developers and technical founders")
    updated = list_interview_turns(conn, project_id)[0]
    assert updated["answer"] == "Developers and technical founders"
    turn_id = create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(project_id=project_id, question="What is out of scope?", answer="Deployment"),
    )
    assert turn_id
    event_types = [event["event_type"] for event in list_events(conn, limit=10)]
    assert "pm_interview.turn_created" in event_types
    assert "pm_interview.answered" in event_types

