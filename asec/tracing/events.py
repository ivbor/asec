from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .context import TraceContext


@dataclass(frozen=True)
class TraceEventCreate:
    event_type: str
    actor: str
    source: str
    summary: str
    context: TraceContext = field(default_factory=TraceContext)
    target_type: str | None = None
    target_id: str | None = None
    status: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "TraceEventCreate":
        _require_text(self.event_type, "event_type")
        _require_text(self.actor, "actor")
        _require_text(self.source, "source")
        _require_text(self.summary, "summary")
        if not isinstance(self.metadata, dict):
            raise ValueError("metadata must be a dict")
        return self


def _require_text(value: str, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
