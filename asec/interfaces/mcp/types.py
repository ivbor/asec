from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from asec.ports.contracts import JsonObject, JsonValue

McpHandler = Callable[[Mapping[str, JsonValue]], JsonObject | Awaitable[JsonObject]]


@dataclass(frozen=True)
class McpResourceSpec:
    uri: str
    name: str
    mime_type: str
    text: str

    def as_mcp_resource(self) -> JsonObject:
        return {
            "uri": self.uri,
            "name": self.name,
            "mimeType": self.mime_type,
        }

    def as_mcp_content(self) -> JsonObject:
        return {
            "uri": self.uri,
            "mimeType": self.mime_type,
            "text": self.text,
        }


@dataclass(frozen=True)
class McpToolSpec:
    name: str
    description: str
    input_schema: JsonObject
    handler: McpHandler

    def as_mcp_tool(self) -> JsonObject:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }
