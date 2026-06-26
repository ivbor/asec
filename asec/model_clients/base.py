from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ModelRequest:
    prompt: str
    system_prompt: str | None = None
    working_directory: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ModelResponse:
    content: str
    exit_code: int
    stderr: str = ""
    model: str | None = None
    token_usage: dict[str, int] | None = None


class ModelClient(Protocol):
    def complete(self, request: ModelRequest) -> ModelResponse:
        ...

