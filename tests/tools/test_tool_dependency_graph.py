from __future__ import annotations

from asec.tools.dependency_graph import resolve_tool_dependencies, tool_dependency_graph


def test_browser_automation_dependency_graph_declares_required_runtime_edges():
    graph = tool_dependency_graph("browser_automation")

    assert graph["root"] == "browser_automation"
    assert {
        (edge["source"], edge["target"], edge["relationship"])
        for edge in graph["edges"]
    } >= {
        ("browser_automation", "local_server", "requires"),
        ("browser_automation", "browser_automation_runtime", "requires"),
        ("local_server", "local_process_server", "satisfied_by"),
        ("local_server", "container_runtime", "satisfied_by"),
    }


def test_dependency_resolution_blocks_missing_required_dependency():
    resolution = resolve_tool_dependencies(
        "browser_automation",
        [{"name": "browser_automation_runtime", "status": "available"}],
    )

    assert resolution["satisfied"] is False
    assert resolution["blocked_dependencies"] == ["local_server"]
    assert _dependency(resolution, "local_server")["status"] == "not_reported"


def test_dependency_resolution_accepts_provider_for_required_dependency():
    resolution = resolve_tool_dependencies(
        "browser_automation",
        [
            {"name": "container_runtime", "status": "available", "provider": "docker"},
            {"name": "browser_automation_runtime", "status": "available", "provider": "playwright"},
        ],
    )

    local_server = _dependency(resolution, "local_server")
    assert resolution["satisfied"] is True
    assert resolution["blocked_dependencies"] == []
    assert local_server["status"] == "available"
    assert local_server["provider"] == "container_runtime"
    assert local_server["details"] == "satisfied by container_runtime"


def test_dependency_resolution_blocks_dependency_waiting_for_approval():
    resolution = resolve_tool_dependencies(
        "browser_automation",
        [
            {"name": "local_server", "status": "approval_required"},
            {"name": "browser_automation_runtime", "status": "available"},
        ],
    )

    assert resolution["satisfied"] is False
    assert resolution["blocked_dependencies"] == ["local_server"]


def test_dependency_resolution_accepts_approved_dependency():
    resolution = resolve_tool_dependencies(
        "browser_automation",
        [
            {"name": "local_server", "status": "approved"},
            {"name": "browser_automation_runtime", "status": "available"},
        ],
    )

    assert resolution["satisfied"] is True
    assert resolution["blocked_dependencies"] == []


def _dependency(resolution: dict[str, object], name: str) -> dict[str, object]:
    dependencies = resolution["dependencies"]
    assert isinstance(dependencies, list)
    return next(item for item in dependencies if isinstance(item, dict) and item["name"] == name)
