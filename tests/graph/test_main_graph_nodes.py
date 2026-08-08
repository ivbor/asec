from __future__ import annotations

import shutil

from asec.graph import run_graph
from asec.graph.main.edges import MAIN_TICK_EDGES
from asec.graph.main import build_main_tick_graph, run_main_tick
from asec.control.tasks import get_task
from asec.tracing import list_trace_events
from tests.integration.test_main_tick import _planned_task


def test_main_tick_graph_topology_is_declared_in_edges_module():
    graph = build_main_tick_graph()

    assert graph.edges == MAIN_TICK_EDGES
    assert [edge.name for edge in MAIN_TICK_EDGES] == [
        "scan_to_context",
        "context_to_ready",
        "ready_to_review",
        "review_to_finalize",
        "finalize_to_escalate",
        "escalate_to_code_audit_gate",
        "code_audit_gate_to_dispatch",
    ]
    assert [edge.source for edge in MAIN_TICK_EDGES] == [
        "scan_code_maps",
        "assemble_task_contexts",
        "promote_ready_tasks",
        "review_worker_results",
        "finalize_subloops",
        "escalate_subloops",
        "gate_code_audits",
    ]


def test_main_tick_graph_runs_basic_actions(conn, config):
    project_id, task_id = _planned_task(conn, config)

    result = run_graph(
        conn,
        build_main_tick_graph(),
        state={"config": config, "project_id": project_id, "actor": "orchestrator"},
    )

    assert result.visited_nodes == [
        "scan_code_maps",
        "assemble_task_contexts",
        "promote_ready_tasks",
        "review_worker_results",
        "finalize_subloops",
        "escalate_subloops",
        "gate_code_audits",
    ]
    assert [action["action_type"] for action in result.state["actions"]] == [
        "code_map.scan",
        "task_context.assemble",
        "task.ready",
    ]
    task = get_task(conn, task_id)
    assert task["status"] == "ready"
    assert task["context_bundle_id"] is not None

    events = list_trace_events(conn, graph_run_id=result.trace_context.graph_run_id)
    assert "node.started" in [event["event_type"] for event in events]
    assert [event["source"] for event in events if event["event_type"] == "node.started"] == [
        "main_tick.scan_code_maps",
        "main_tick.assemble_task_contexts",
        "main_tick.promote_ready_tasks",
        "main_tick.review_worker_results",
        "main_tick.finalize_subloops",
        "main_tick.escalate_subloops",
        "main_tick.gate_code_audits",
    ]


def test_main_tick_graph_skips_dispatch_without_dispatch_flag(conn, config):
    project_id, _ = _planned_task(conn, config)

    result = run_graph(conn, build_main_tick_graph(), state={"config": config, "project_id": project_id})

    assert "dispatch_workers" not in result.visited_nodes
    assert "code_audit_gate_to_dispatch" not in result.selected_edges


def test_main_tick_graph_action_order_matches_tick_entrypoint_for_basic_case(conn, config):
    graph_project_id, _ = _planned_task(conn, config)
    graph_result = run_graph(
        conn,
        build_main_tick_graph(),
        state={"config": config, "project_id": graph_project_id, "actor": "orchestrator"},
    )

    shutil.rmtree(config.root / "pkg")
    tick_project_id, _ = _planned_task(conn, config)
    tick_result = run_main_tick(conn, config, project_id=tick_project_id)

    assert [action["action_type"] for action in graph_result.state["actions"]] == [
        action.action_type for action in tick_result.actions
    ]
