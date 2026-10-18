from __future__ import annotations

import asyncio

from asec.control.models import ProjectCreate
from asec.control.projects import create_project
from asec.graph import run_graph
from asec.graph.subgraphs.architecture_council import build_architecture_council_graph
from asec.graph.subgraphs.sprint_planning import build_sprint_planning_graph
from asec.planning.pm import list_interview_turns


def test_architecture_council_graph_matches_plan_topology(conn):
    graph = build_architecture_council_graph()

    assert graph.start_node == "pm_context_summary"
    assert list(graph.nodes) == [
        "pm_context_summary",
        "engineering_lead_analysis",
        "software_architect_proposal",
        "pm_constraints_review",
        "architecture_debate",
        "architecture_decision_record",
        "architecture_approval_gate",
    ]
    assert [edge.name for edge in graph.edges] == [
        "pm_context_to_engineering_lead",
        "engineering_lead_to_architect",
        "architect_to_pm_constraints",
        "pm_constraints_to_debate",
        "debate_to_decision_record",
        "decision_record_to_approval_gate",
        "approval_gate_to_debate",
    ]

    result = asyncio.run(run_graph(conn, graph))

    assert result.visited_nodes == [
        "pm_context_summary",
        "engineering_lead_analysis",
        "software_architect_proposal",
        "pm_constraints_review",
        "architecture_debate",
        "architecture_decision_record",
        "architecture_approval_gate",
    ]


def test_architecture_council_routes_pm_ambiguity_to_pm_interview(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Architecture PM", "Needs architecture", "."))
    graph = build_architecture_council_graph()

    result = asyncio.run(
        run_graph(
            conn,
            graph,
            state={
                "config": config,
                "project_id": project_id,
                "architecture_questions_for_pm": [
                    "What data retention requirement should the architecture satisfy?",
                    "Is offline operation in scope for the first release?",
                ],
            },
        )
    )

    assert result.visited_nodes == [
        "pm_context_summary",
        "engineering_lead_analysis",
        "software_architect_proposal",
        "pm_constraints_review",
    ]
    assert result.final_result.status == "blocked"
    turns = list_interview_turns(conn, project_id)
    assert [turn["question"] for turn in turns] == [
        "What data retention requirement should the architecture satisfy?",
        "Is offline operation in scope for the first release?",
    ]
    assert [turn["source"] for turn in turns] == [
        f"architecture_council:{project_id}:1",
        f"architecture_council:{project_id}:2",
    ]


def test_architecture_council_pm_clarification_is_idempotent(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Architecture PM", "Needs architecture", "."))
    state = {
        "config": config,
        "project_id": project_id,
        "architecture_questions_for_pm": ["Which security boundary must the architecture enforce?"],
    }

    first = asyncio.run(run_graph(conn, build_architecture_council_graph(), state=dict(state)))
    second = asyncio.run(run_graph(conn, build_architecture_council_graph(), state=dict(state)))

    assert first.state["architecture_pm_clarification_turn_ids"] == second.state["architecture_pm_clarification_turn_ids"]
    assert len(list_interview_turns(conn, project_id)) == 1


def test_sprint_planning_graph_matches_plan_topology(conn):
    graph = build_sprint_planning_graph()

    assert graph.start_node == "review_project_goal"
    assert list(graph.nodes) == [
        "review_project_goal",
        "review_architecture",
        "review_previous_sprint_results",
        "engineering_lead_generates_candidate_tasks",
        "pm_reviews_scope",
        "estimate_sprint_capacity",
        "assign_owners",
        "capability_requirement_extraction",
        "sprint_plan_approval",
    ]
    assert [edge.name for edge in graph.edges] == [
        "goal_to_architecture",
        "architecture_to_previous_sprint",
        "previous_sprint_to_candidate_tasks",
        "candidate_tasks_to_pm_scope",
        "pm_scope_to_capacity",
        "capacity_to_assign_owners",
        "assign_owners_to_capabilities",
        "capabilities_to_approval",
        "approval_to_candidate_tasks",
    ]

    result = asyncio.run(run_graph(conn, graph))

    assert result.visited_nodes == [
        "review_project_goal",
        "review_architecture",
        "review_previous_sprint_results",
        "engineering_lead_generates_candidate_tasks",
        "pm_reviews_scope",
        "estimate_sprint_capacity",
        "assign_owners",
        "capability_requirement_extraction",
        "sprint_plan_approval",
    ]


def test_sprint_planning_routes_scope_ambiguity_to_pm_interview(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Sprint PM", "Needs sprint planning", "."))
    graph = build_sprint_planning_graph()

    result = asyncio.run(
        run_graph(
            conn,
            graph,
            state={
                "config": config,
                "project_id": project_id,
                "sprint_questions_for_pm": [
                    "Should migration tooling be included in this sprint or deferred?",
                    "Which workflow is the primary acceptance path for the first sprint?",
                ],
            },
        )
    )

    assert result.visited_nodes == [
        "review_project_goal",
        "review_architecture",
        "review_previous_sprint_results",
        "engineering_lead_generates_candidate_tasks",
        "pm_reviews_scope",
    ]
    assert result.final_result.status == "blocked"
    turns = list_interview_turns(conn, project_id)
    assert [turn["question"] for turn in turns] == [
        "Should migration tooling be included in this sprint or deferred?",
        "Which workflow is the primary acceptance path for the first sprint?",
    ]
    assert [turn["source"] for turn in turns] == [
        f"sprint_planning:{project_id}:1",
        f"sprint_planning:{project_id}:2",
    ]


def test_sprint_planning_pm_clarification_is_idempotent(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Sprint PM", "Needs sprint planning", "."))
    state = {
        "config": config,
        "project_id": project_id,
        "sprint_questions_for_pm": ["Should code-audit hardening fit into the current sprint?"],
    }

    first = asyncio.run(run_graph(conn, build_sprint_planning_graph(), state=dict(state)))
    second = asyncio.run(run_graph(conn, build_sprint_planning_graph(), state=dict(state)))

    assert first.state["sprint_pm_clarification_turn_ids"] == second.state["sprint_pm_clarification_turn_ids"]
    assert len(list_interview_turns(conn, project_id)) == 1
