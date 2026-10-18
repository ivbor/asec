from __future__ import annotations

import asyncio
import inspect

from asec.model_clients.base import ModelClient, ModelRequest, ModelResponse


def complete_client(client: ModelClient, request: ModelRequest) -> ModelResponse:
    response = client.complete(request)
    if inspect.isawaitable(response):
        return asyncio.run(response)
    return response
