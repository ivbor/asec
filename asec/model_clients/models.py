from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from asec.model_validation import require_text


@dataclass(frozen=True)
class ModelInvocationResultCreate:
    role: str
    exit_code: int
    error_class: str
    retryable: bool
    resolution_strategy: str
    prompt: str | dict[str, Any] | list[Any] | None = None
    output: str | dict[str, Any] | list[Any] | None = None
    stderr: str | dict[str, Any] | list[Any] | None = None
    project_id: str | None = None
    task_id: str | None = None
    prompt_definition_id: str | None = None
    model: str | None = None
    provider_error_code: str | None = None
    token_usage: dict[str, int] | None = None
    duration_ms: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "ModelInvocationResultCreate":
        require_text(self.role, "role")
        require_text(self.error_class, "error_class")
        require_text(self.resolution_strategy, "resolution_strategy")
        if self.exit_code < 0:
            raise ValueError("exit_code must be non-negative")
        if self.duration_ms is not None and self.duration_ms < 0:
            raise ValueError("duration_ms must not be negative")
        return self
