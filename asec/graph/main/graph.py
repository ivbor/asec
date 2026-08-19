from __future__ import annotations

from asec.graph import GraphDefinition

from .edges import MAIN_TICK_EDGES
from .nodes.assemble_task_contexts import assemble_task_contexts_node
from .nodes.dispatch_workers import dispatch_workers_node
from .nodes.escalate_subloops import escalate_subloops_node
from .nodes.finalize_subloops import finalize_subloops_node
from .nodes.gate_code_audits import gate_code_audits_node
from .nodes.planning_subgraphs import planning_subgraphs_node
from .nodes.pm_interview import pm_interview_node
from .nodes.promote_ready_tasks import promote_ready_tasks_node
from .nodes.review_worker_results import review_worker_results_node
from .nodes.scan_code_maps import scan_code_maps_node


def build_main_tick_graph() -> GraphDefinition:
    return GraphDefinition(
        name="main_tick",
        start_node="pm_interview",
        nodes={
            "pm_interview": pm_interview_node,
            "planning_subgraphs": planning_subgraphs_node,
            "scan_code_maps": scan_code_maps_node,
            "assemble_task_contexts": assemble_task_contexts_node,
            "promote_ready_tasks": promote_ready_tasks_node,
            "review_worker_results": review_worker_results_node,
            "finalize_subloops": finalize_subloops_node,
            "escalate_subloops": escalate_subloops_node,
            "gate_code_audits": gate_code_audits_node,
            "dispatch_workers": dispatch_workers_node,
        },
        edges=MAIN_TICK_EDGES,
    )
