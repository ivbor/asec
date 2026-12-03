"""Discovery contract for externally packaged local tool plugins.

Discovery is deliberately separate from enablement: callers must register and
approve a discovered descriptor through the existing custom-tool lifecycle.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib.metadata import entry_points
from typing import Any, Protocol


ENTRY_POINT_GROUP = "asec.tool_plugins"


@dataclass(frozen=True)
class ToolPluginDescriptor:
    name: str
    version: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    required_capabilities: tuple[str, ...] = ()
    risk_class: str = "standard"

    def validate(self) -> "ToolPluginDescriptor":
        if not self.name or any(character not in "abcdefghijklmnopqrstuvwxyz0123456789_-" for character in self.name):
            raise ValueError("plugin name must contain lowercase letters, digits, underscores, or hyphens")
        if not self.version:
            raise ValueError("plugin version is required")
        if not isinstance(self.input_schema, dict) or not isinstance(self.output_schema, dict):
            raise ValueError("plugin schemas must be objects")
        return self


class ToolPlugin(Protocol):
    def descriptor(self) -> ToolPluginDescriptor: ...


def discover_tool_plugins() -> list[ToolPluginDescriptor]:
    """Read installed plugin descriptors; do not execute tool handlers."""
    discovered: list[ToolPluginDescriptor] = []
    points = entry_points()
    selected = points.select(group=ENTRY_POINT_GROUP) if hasattr(points, "select") else points.get(ENTRY_POINT_GROUP, [])
    for point in selected:
        plugin = point.load()
        candidate = plugin() if isinstance(plugin, type) else plugin
        descriptor = candidate.descriptor()
        if not isinstance(descriptor, ToolPluginDescriptor):
            raise TypeError(f"plugin {point.name} returned an invalid descriptor")
        discovered.append(descriptor.validate())
    return sorted(discovered, key=lambda descriptor: descriptor.name)
