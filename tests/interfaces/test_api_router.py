from __future__ import annotations

import asyncio

from asec.interfaces.api.router import RouteDefinition, dispatch_route, split_path
from asec.interfaces.api.types import ApiResponse
from asec.runtime.app import AppContext


def test_route_definition_matches_parameterized_paths(config):
    route = RouteDefinition(
        "GET",
        "/control-plane/tasks/<task_id>",
        lambda app, query, body, params: ApiResponse(200, params),
    )

    assert route.match("GET", split_path("/control-plane/tasks/task-1")) == {"task_id": "task-1"}
    assert route.match("POST", split_path("/control-plane/tasks/task-1")) is None
    assert route.match("GET", split_path("/control-plane/tasks")) is None


def test_dispatch_route_returns_first_matching_response(config):
    route = RouteDefinition(
        "GET",
        "/control-plane/tasks/<task_id>",
        lambda app, query, body, params: ApiResponse(200, {"task_id": params["task_id"]}),
    )

    response = asyncio.run(
        dispatch_route(
            (route,),
            AppContext(config),
            "GET",
            split_path("/control-plane/tasks/task-1"),
            {},
            {},
        )
    )

    assert response == ApiResponse(200, {"task_id": "task-1"})
    assert asyncio.run(dispatch_route((route,), AppContext(config), "GET", split_path("/missing"), {}, {})) is None
