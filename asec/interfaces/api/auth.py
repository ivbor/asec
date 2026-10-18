from __future__ import annotations

import hmac
import os
from collections.abc import Mapping

from asec.runtime.app import AppContext

from .errors import Unauthorized


API_AUTH_TOKEN_ENV = "ASEC_API_AUTH_TOKEN"


def enforce_api_authorization(
    app: AppContext,
    *,
    method: str,
    path_parts: list[str],
    headers: Mapping[str, str],
    local_control_route: bool = False,
) -> None:
    token = configured_api_auth_token(app)
    if token is None or not route_requires_api_auth(method, path_parts, local_control_route=local_control_route):
        return
    supplied = _request_token(headers)
    if supplied is None or not hmac.compare_digest(supplied, token):
        raise Unauthorized("API authorization token is required for this route")


def configured_api_auth_token(app: AppContext) -> str | None:
    if app.api_auth_token is not None and app.api_auth_token.strip():
        return app.api_auth_token.strip()
    env_token = os.environ.get(API_AUTH_TOKEN_ENV, "").strip()
    if env_token:
        return env_token
    configured = app.config.section("api").get("auth_token")
    if isinstance(configured, str) and configured.strip():
        return configured.strip()
    return None


def route_requires_api_auth(method: str, path_parts: list[str], *, local_control_route: bool = False) -> bool:
    if method.upper() not in {"POST", "PUT", "PATCH", "DELETE"}:
        return False
    if local_control_route:
        return True
    if not path_parts:
        return False
    return path_parts[0] in {"control-plane", "debug"}


def _request_token(headers: Mapping[str, str]) -> str | None:
    normalized = {key.lower(): value for key, value in headers.items()}
    direct = normalized.get("x-asec-api-token", "").strip()
    if direct:
        return direct
    authorization = normalized.get("authorization", "").strip()
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    return None
