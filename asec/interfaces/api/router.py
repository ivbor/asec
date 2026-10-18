from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from asec.runtime.app import AppContext

from .types import ApiResponse


RouteHandler = Callable[
    [AppContext, dict[str, list[str]], dict[str, Any], dict[str, str]],
    ApiResponse | Awaitable[ApiResponse],
]


@dataclass(frozen=True)
class RouteDefinition:
    method: str
    path: str
    handler: RouteHandler

    def match(self, method: str, path_parts: list[str]) -> dict[str, str] | None:
        if self.method != method:
            return None
        pattern_parts = split_path(self.path)
        if len(pattern_parts) != len(path_parts):
            return None
        params: dict[str, str] = {}
        for pattern, actual in zip(pattern_parts, path_parts, strict=True):
            if pattern.startswith("<") and pattern.endswith(">"):
                params[pattern[1:-1]] = actual
                continue
            if pattern != actual:
                return None
        return params


def split_path(path: str) -> list[str]:
    return [part for part in path.split("/") if part]


async def dispatch_route(
    routes: tuple[RouteDefinition, ...],
    app: AppContext,
    method: str,
    path_parts: list[str],
    query: dict[str, list[str]],
    body: dict[str, Any],
) -> ApiResponse | None:
    for route in routes:
        params = route.match(method, path_parts)
        if params is not None:
            response = route.handler(app, query, body, params)
            if hasattr(response, "__await__"):
                response = await response
            return response
    return None
