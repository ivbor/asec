from __future__ import annotations

from asec.graph import GraphDefinition, GraphEdge

from .nodes.execute_worker_subloop import execute_worker_subloop_node
from .nodes.prepare_team_task import prepare_team_task_node
from .nodes.record_team_result import record_team_result_node


def build_worker_team_task_graph() -> GraphDefinition:
    return GraphDefinition(
        name="worker_team_task",
        start_node="prepare_team_task",
        nodes={
            "prepare_team_task": prepare_team_task_node,
            "execute_worker_subloop": execute_worker_subloop_node,
            "record_team_result": record_team_result_node,
        },
        edges=(
            GraphEdge("prepare_to_execute", "prepare_team_task", "execute_worker_subloop"),
            GraphEdge("execute_to_record", "execute_worker_subloop", "record_team_result", stop_statuses=set()),
        ),
    )


def build_prepared_worker_team_task_graph() -> GraphDefinition:
    return GraphDefinition(
        name="worker_team_task",
        start_node="execute_worker_subloop",
        nodes={
            "execute_worker_subloop": execute_worker_subloop_node,
            "record_team_result": record_team_result_node,
        },
        edges=(
            GraphEdge("execute_to_record", "execute_worker_subloop", "record_team_result", stop_statuses=set()),
        ),
    )
