from __future__ import annotations

import uuid
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class TraceContext:
    graph_run_id: str | None = None
    subgraph_run_id: str | None = None
    node_run_id: str | None = None
    edge_run_id: str | None = None
    model_invocation_id: str | None = None
    tool_execution_id: str | None = None
    lock_id: str | None = None
    parent_event_id: str | None = None
    project_id: str | None = None
    task_id: str | None = None
    worker_run_id: str | None = None
    worker_team_id: str | None = None
    worker_team_task_id: str | None = None

    @classmethod
    def new_graph_run(cls, *, project_id: str | None = None, task_id: str | None = None) -> "TraceContext":
        return cls(graph_run_id=_new_id(), project_id=project_id, task_id=task_id)

    def enter_subgraph(self) -> "TraceContext":
        return replace(self, subgraph_run_id=_new_id(), node_run_id=None, edge_run_id=None)

    def enter_node(self) -> "TraceContext":
        return replace(self, node_run_id=_new_id(), edge_run_id=None)

    def enter_edge(self) -> "TraceContext":
        return replace(self, edge_run_id=_new_id())

    def with_parent_event(self, event_id: str) -> "TraceContext":
        return replace(self, parent_event_id=event_id)

    def with_model_invocation(self, model_invocation_id: str | None = None) -> "TraceContext":
        return replace(self, model_invocation_id=model_invocation_id or _new_id())

    def with_tool_execution(self, tool_execution_id: str | None = None) -> "TraceContext":
        return replace(self, tool_execution_id=tool_execution_id or _new_id())

    def with_lock(self, lock_id: str | None = None) -> "TraceContext":
        return replace(self, lock_id=lock_id or _new_id())

    def with_task(self, task_id: str, *, project_id: str | None = None) -> "TraceContext":
        return replace(self, task_id=task_id, project_id=project_id or self.project_id)

    def with_worker_run(self, worker_run_id: str) -> "TraceContext":
        return replace(self, worker_run_id=worker_run_id)

    def with_worker_team(
        self,
        *,
        worker_team_id: str | None = None,
        worker_team_task_id: str | None = None,
    ) -> "TraceContext":
        return replace(
            self,
            worker_team_id=worker_team_id or self.worker_team_id,
            worker_team_task_id=worker_team_task_id or self.worker_team_task_id,
        )

    def to_dict(self) -> dict[str, str | None]:
        return {
            "graph_run_id": self.graph_run_id,
            "subgraph_run_id": self.subgraph_run_id,
            "node_run_id": self.node_run_id,
            "edge_run_id": self.edge_run_id,
            "model_invocation_id": self.model_invocation_id,
            "tool_execution_id": self.tool_execution_id,
            "lock_id": self.lock_id,
            "parent_event_id": self.parent_event_id,
            "project_id": self.project_id,
            "task_id": self.task_id,
            "worker_run_id": self.worker_run_id,
            "worker_team_id": self.worker_team_id,
            "worker_team_task_id": self.worker_team_task_id,
        }


def _new_id() -> str:
    return str(uuid.uuid4())
