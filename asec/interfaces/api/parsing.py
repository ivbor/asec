from __future__ import annotations

import json
from typing import Any

from .errors import InvalidRequest


def json_body(body: bytes) -> dict[str, Any]:
    if not body:
        return {}
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise InvalidRequest("request body must be a JSON object")
    return payload


def query_one(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    return values[0]


def required_query_string(query: dict[str, list[str]], key: str) -> str:
    value = query_one(query, key)
    if not value:
        raise InvalidRequest(f"{key} is required")
    return value


def body_string(body: dict[str, Any], key: str) -> str | None:
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidRequest(f"{key} must be a string")
    return value


def required_body_string(body: dict[str, Any], key: str) -> str:
    value = body_string(body, key)
    if not value:
        raise InvalidRequest(f"{key} is required")
    return value


def body_list(body: dict[str, Any], key: str) -> list[str]:
    value = body.get(key, [])
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise InvalidRequest(f"{key} must be a list of strings")
    return value


def body_list_required(body: dict[str, Any], key: str) -> list[str]:
    value = body_list(body, key)
    if not value:
        raise InvalidRequest(f"{key} is required")
    return value


def body_int(body: dict[str, Any], key: str) -> int | None:
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise InvalidRequest(f"{key} must be an integer")
    return value


def required_body_int(body: dict[str, Any], key: str) -> int:
    value = body_int(body, key)
    if value is None:
        raise InvalidRequest(f"{key} is required")
    return value


def body_float(body: dict[str, Any], key: str) -> float | None:
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise InvalidRequest(f"{key} must be a number")
    return float(value)


def body_bool(body: dict[str, Any], key: str) -> bool:
    value = body.get(key, False)
    if not isinstance(value, bool):
        raise InvalidRequest(f"{key} must be a boolean")
    return value


def limit(query: dict[str, list[str]]) -> int:
    raw_limit = query_one(query, "limit")
    try:
        parsed = int(raw_limit or "50")
    except ValueError as exc:
        raise InvalidRequest("limit must be an integer") from exc
    if not 1 <= parsed <= 200:
        raise InvalidRequest("limit must be between 1 and 200")
    return parsed


def offset(query: dict[str, list[str]]) -> int:
    raw_offset = query_one(query, "offset")
    try:
        parsed = int(raw_offset or "0")
    except ValueError as exc:
        raise InvalidRequest("offset must be an integer") from exc
    if parsed < 0:
        raise InvalidRequest("offset must be non-negative")
    return parsed


def status_filter(query: dict[str, list[str]], key: str, allowed: set[str]) -> str | None:
    value = query_one(query, key)
    if value is not None and value not in allowed:
        raise InvalidRequest(f"{key} is invalid")
    return value
