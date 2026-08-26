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
    duration_ms: int | None = None


class ModelClient(Protocol):
    def complete(self, request: ModelRequest) -> ModelResponse:
        ...


class AsyncModelClient(Protocol):
    async def complete_async(self, request: ModelRequest) -> ModelResponse:
        ...


async def complete_model_async(client: ModelClient | AsyncModelClient, request: ModelRequest) -> ModelResponse:
    """Run a model request through an async client when available.

    Most of the runtime is still sync. This adapter lets the async dispatch
    migration call model clients without forcing every test fixture and dry-run
    client to grow an async method in the same pass.
    """

    complete_async = getattr(client, "complete_async", None)
    if complete_async is not None:
        return await complete_async(request)
    return client.complete(request)
