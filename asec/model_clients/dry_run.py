from __future__ import annotations

from dataclasses import dataclass

from .base import ModelRequest, ModelResponse


@dataclass
class DryRunModelClient:
    model_name: str = "dry-run"

    def complete(self, request: ModelRequest) -> ModelResponse:
        return ModelResponse(
            content=f"[dry-run model request]\n{request.prompt}",
            exit_code=0,
            model=self.model_name,
        )

    async def complete_async(self, request: ModelRequest) -> ModelResponse:
        return self.complete(request)
