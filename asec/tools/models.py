from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from asec.model_validation import require_text


@dataclass(frozen=True)
class ToolRequestCreate:
    requesting_agent: str
    tool_name: str
    arguments: dict[str, Any]
    working_directory: str
    project_id: str | None = None
    task_id: str | None = None

    def validate(self) -> "ToolRequestCreate":
        require_text(self.requesting_agent, "requesting_agent")
        require_text(self.tool_name, "tool_name")
        require_text(self.working_directory, "working_directory")
        return self
