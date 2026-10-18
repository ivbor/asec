from __future__ import annotations

from dataclasses import dataclass
from typing import Any


SATISFIED_STATUSES = {"available", "approved", "inferred", "not_required"}


@dataclass(frozen=True)
class DependencyNode:
    name: str
    required: bool
    description: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "required": self.required,
            "description": self.description,
        }


@dataclass(frozen=True)
class DependencyEdge:
    source: str
    target: str
    relationship: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "relationship": self.relationship,
        }


@dataclass(frozen=True)
class DependencyGraph:
    root: str
    nodes: tuple[DependencyNode, ...]
    edges: tuple[DependencyEdge, ...]

    def required_nodes(self) -> list[DependencyNode]:
        required_names = {
            edge.target
            for edge in self.edges
            if edge.source == self.root and edge.relationship == "requires"
        }
        return [node for node in self.nodes if node.name in required_names]

    def providers_for(self, node_name: str) -> list[str]:
        return [
            edge.target
            for edge in self.edges
            if edge.source == node_name and edge.relationship == "satisfied_by"
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "nodes": [node.to_dict() for node in self.nodes],
            "edges": [edge.to_dict() for edge in self.edges],
        }


TOOL_DEPENDENCY_GRAPHS: dict[str, DependencyGraph] = {
    "browser_automation": DependencyGraph(
        root="browser_automation",
        nodes=(
            DependencyNode(
                "browser_automation",
                True,
                "Approved browser automation tool execution.",
            ),
            DependencyNode(
                "local_server",
                True,
                "The target GUI route must be served locally before a browser can capture it.",
            ),
            DependencyNode(
                "browser_automation_runtime",
                True,
                "A browser runner must be available to capture screenshots, heatmaps, overlays, and metrics.",
            ),
            DependencyNode(
                "container_runtime",
                False,
                "Optional provider for running the local server in an isolated container.",
            ),
            DependencyNode(
                "local_process_server",
                False,
                "Optional provider for running the local server directly on the host.",
            ),
        ),
        edges=(
            DependencyEdge("browser_automation", "local_server", "requires"),
            DependencyEdge("browser_automation", "browser_automation_runtime", "requires"),
            DependencyEdge("local_server", "local_process_server", "satisfied_by"),
            DependencyEdge("local_server", "container_runtime", "satisfied_by"),
        ),
    ),
}


def tool_dependency_graph(tool_name: str) -> dict[str, Any]:
    graph = TOOL_DEPENDENCY_GRAPHS.get(tool_name)
    return graph.to_dict() if graph is not None else {"root": tool_name, "nodes": [], "edges": []}


def tool_dependencies(tool_name: str) -> list[dict[str, Any]]:
    graph = TOOL_DEPENDENCY_GRAPHS.get(tool_name)
    if graph is None:
        return []
    dependency_names = {node.name for node in graph.required_nodes()}
    for name in tuple(dependency_names):
        dependency_names.update(graph.providers_for(name))
    return [
        {
            **node.to_dict(),
            "satisfied_by": graph.providers_for(node.name),
        }
        for node in graph.nodes
        if node.name in dependency_names
    ]


def resolve_tool_dependencies(
    tool_name: str,
    reported_dependencies: list[dict[str, Any]] | None,
    *,
    inferred_available: set[str] | None = None,
) -> dict[str, Any]:
    graph = TOOL_DEPENDENCY_GRAPHS.get(tool_name)
    if graph is None:
        return {
            "graph": tool_dependency_graph(tool_name),
            "dependencies": [],
            "blocked_dependencies": [],
            "satisfied": True,
        }
    reported = {
        str(item.get("name")): item
        for item in reported_dependencies or []
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    }
    inferred_available = inferred_available or set()
    dependency_results = [
        _resolve_node(graph, node, reported, inferred_available=inferred_available)
        for node in _reported_order(graph)
    ]
    blocked = [
        item["name"]
        for item in dependency_results
        if item["required"] and item["status"] not in SATISFIED_STATUSES
    ]
    return {
        "graph": graph.to_dict(),
        "dependencies": dependency_results,
        "blocked_dependencies": blocked,
        "satisfied": not blocked,
    }


def _reported_order(graph: DependencyGraph) -> list[DependencyNode]:
    names = {node.name for node in graph.required_nodes()}
    for name in tuple(names):
        names.update(graph.providers_for(name))
    return [node for node in graph.nodes if node.name in names]


def _resolve_node(
    graph: DependencyGraph,
    node: DependencyNode,
    reported: dict[str, dict[str, Any]],
    *,
    inferred_available: set[str],
) -> dict[str, Any]:
    reported_item = reported.get(node.name, {})
    status = reported_item.get("status")
    provider = reported_item.get("provider")
    details = reported_item.get("details")
    if status is None and node.name in inferred_available:
        status = "inferred"
    provider_names = graph.providers_for(node.name)
    provider_result = _available_provider(provider_names, reported)
    if (status is None or status in {"not_reported", "unavailable"}) and provider_result is not None:
        status = "available"
        provider = provider_result["name"]
        details = details or f"satisfied by {provider_result['name']}"
    if status is None:
        status = "not_reported"
    return {
        **node.to_dict(),
        "satisfied_by": provider_names,
        "status": status,
        "provider": provider,
        "details": details,
    }


def _available_provider(provider_names: list[str], reported: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    for name in provider_names:
        item = reported.get(name)
        if item is not None and item.get("status") in SATISFIED_STATUSES:
            return {"name": name, **item}
    return None
