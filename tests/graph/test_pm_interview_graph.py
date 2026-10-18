from __future__ import annotations

import asyncio

from asec.control.models import ProjectCreate
from asec.control.projects import create_project
from asec.graph import run_graph
from asec.graph.main import run_main_tick_async
from asec.graph.main.nodes.pm_interview import pm_interview_node
from asec.tracing import TraceContext
from asec.graph.subgraphs.pm_interview import build_pm_interview_graph
from asec.planning.models import RequirementsUpdate
from asec.planning.pm import answer_interview_turn, list_interview_turns
from asec.planning.requirements import approve_requirements, get_requirements, update_requirements
from asec.planning.storage.repositories import requirements as requirements_repo


def run_main_tick(*args, **kwargs):
    return asyncio.run(run_main_tick_async(*args, **kwargs))


def test_pm_interview_subgraph_asks_questions_for_incomplete_requirements(conn, config):
    project_id = _project(conn, config)

    result = asyncio.run(
        run_graph(
            conn,
            build_pm_interview_graph(),
            state={"config": config, "project_id": project_id, "actor": "pm"},
        )
    )

    assert result.visited_nodes == ["requirements_completeness_check", "ask_client_questions"]
    assert result.final_result.status == "blocked"
    actions = result.state["pm_interview_actions"]
    assert actions[0]["action_type"] == "pm_interview.ask_client_questions"
    assert len(actions[0]["metadata"]["questions"]) == 3
    assert len(list_interview_turns(conn, project_id)) == 3


def test_main_pm_node_scopes_product_validation_questions_to_target_repository(conn, config):
    project_id = create_project(
        conn,
        config,
        ProjectCreate("ASEC validation", "Validate ASEC against a target repository.", ".", project_kind="product_validation"),
    )

    result = asyncio.run(
        pm_interview_node(
            conn,
            TraceContext(project_id=project_id),
            {"config": config, "project_id": project_id, "actor": "orchestrator", "actions": []},
        )
    )

    assert result.output["actions"][0]["action_type"] == "pm_interview.ask_client_questions"
    assert all("validation run" in turn["question"] for turn in list_interview_turns(conn, project_id))


def test_pm_interview_subgraph_waits_for_unanswered_turns_without_duplicates(conn, config):
    project_id = _project(conn, config)
    asyncio.run(run_graph(conn, build_pm_interview_graph(), state={"config": config, "project_id": project_id, "actor": "pm"}))

    result = asyncio.run(
        run_graph(
            conn,
            build_pm_interview_graph(),
            state={"config": config, "project_id": project_id, "actor": "pm"},
        )
    )

    assert result.visited_nodes == ["requirements_completeness_check", "receive_client_answer"]
    actions = result.state["pm_interview_actions"]
    assert actions[0]["action_type"] == "pm_interview.receive_client_answer"
    assert len(actions[0]["metadata"]["pending_turn_ids"]) == 3
    assert len(list_interview_turns(conn, project_id)) == 3


def test_pm_interview_answers_update_requirements_and_next_missing_questions(conn, config):
    project_id = _project(conn, config)
    asyncio.run(run_graph(conn, build_pm_interview_graph(), state={"config": config, "project_id": project_id, "actor": "pm"}))
    turns = list_interview_turns(conn, project_id)
    answer_interview_turn(conn, config, turns[0]["id"], "Developers", actor="operator")
    answer_interview_turn(conn, config, turns[1]["id"], "Audit code and refactor files", actor="operator")
    answer_interview_turn(conn, config, turns[2]["id"], "Projects and tasks", actor="operator")

    result = asyncio.run(
        run_graph(
            conn,
            build_pm_interview_graph(),
            state={"config": config, "project_id": project_id, "actor": "pm"},
        )
    )

    requirements = get_requirements(conn, project_id)
    assert "Developers" in requirements["target_users"]
    assert "Audit code and refactor files" in requirements["core_workflows"]
    assert "Projects and tasks" in requirements["data_model_expectations"]
    assert result.visited_nodes == ["requirements_completeness_check", "ask_client_questions"]
    assert len(list_interview_turns(conn, project_id)) == 6


def test_pm_interview_waits_for_approval_when_complete_requirements_are_already_summarized(conn, config):
    project_id = _project(conn, config)
    _complete_requirements(conn, config, project_id)

    result = asyncio.run(
        run_graph(
            conn,
            build_pm_interview_graph(),
            state={"config": config, "project_id": project_id, "actor": "pm"},
        )
    )

    assert result.visited_nodes == [
        "requirements_completeness_check",
        "wait_for_requirements_approval",
    ]
    assert [action["action_type"] for action in result.state["pm_interview_actions"]] == ["requirements.approval.wait"]
    assert "Target users" in get_requirements(conn, project_id)["summary"]


def test_pm_interview_summarizes_complete_requirements_when_summary_is_missing(conn, config):
    project_id = _project(conn, config)
    _complete_requirements(conn, config, project_id)
    requirements_repo.update_requirements_summary(conn, project_id=project_id, summary="")

    result = asyncio.run(
        run_graph(
            conn,
            build_pm_interview_graph(),
            state={"config": config, "project_id": project_id, "actor": "pm"},
        )
    )

    assert result.visited_nodes == [
        "requirements_completeness_check",
        "summarize_requirements",
        "wait_for_requirements_approval",
    ]
    assert [action["action_type"] for action in result.state["pm_interview_actions"]] == [
        "requirements.summarize",
        "requirements.approval.wait",
    ]
    assert "Target users" in get_requirements(conn, project_id)["summary"]


def test_pm_interview_approved_requirements_pass_through_to_next_main_graph_step(conn, config):
    project_id = _project(conn, config)
    _complete_requirements(conn, config, project_id)
    approve_requirements(conn, config, project_id)

    result = run_main_tick(conn, config, project_id=project_id)

    assert "pm_interview.ask_client_questions" not in [action.action_type for action in result.actions]
    assert "requirements.approval.wait" not in [action.action_type for action in result.actions]
    assert "code_map.scan" in [action.action_type for action in result.actions]


def _project(conn, config) -> str:
    return create_project(conn, config, ProjectCreate("PM Loop", "Need a clarified product", "."))


def _complete_requirements(conn, config, project_id: str) -> None:
    update_requirements(
        conn,
        config,
        RequirementsUpdate(
            project_id=project_id,
            target_users=["developers"],
            core_workflows=["audit and refactor"],
            data_model_expectations=["projects and tasks"],
            integrations=["codex cli"],
            assumptions=["single repo"],
            acceptance_criteria=["requirements can be approved"],
            non_functional_requirements=["auditable"],
        ),
    )
