from __future__ import annotations

from collections.abc import Mapping
import json

from asec.application import AsecApplication
from asec.interfaces.json_rpc import JsonRpcInvalidParams
from asec.ports import LockHandle
from asec.ports.contracts import JsonObject, JsonValue


def tool_result(payload: JsonObject) -> JsonObject:
    return {"content": [{"type": "text", "text": json.dumps(payload, sort_keys=True)}]}


def tool_error(message: str, *, error_class: str = "ValueError") -> JsonObject:
    payload = {"error": {"class": error_class, "message": message}}
    return {"content": [{"type": "text", "text": json.dumps(payload, sort_keys=True)}], "isError": True}


def object_schema(properties: Mapping[str, str], *, required: list[str]) -> JsonObject:
    return {
        "type": "object",
        "properties": {name: {"type": kind} for name, kind in properties.items()},
        "required": required,
        "additionalProperties": False,
    }


def required_str(args: Mapping[str, JsonValue], name: str) -> str:
    value = args.get(name)
    if not isinstance(value, str) or not value.strip():
        raise JsonRpcInvalidParams(f"{name} is required")
    return value


def optional_str(args: Mapping[str, JsonValue], name: str) -> str | None:
    value = args.get(name)
    return value if isinstance(value, str) and value.strip() else None


def optional_int(args: Mapping[str, JsonValue], name: str) -> int | None:
    value = args.get(name)
    if value is None:
        return None
    if not isinstance(value, int):
        raise JsonRpcInvalidParams(f"{name} must be an integer")
    return value


def mapping(value: object) -> JsonObject:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise JsonRpcInvalidParams("expected object arguments")
    return dict(value)


def string_list(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("expected string list")
    return [item for item in value if isinstance(item, str) and item.strip()]


def string_list_or_default(value: object, default: list[str]) -> list[str]:
    items = string_list(value)
    return items or default


def json_string_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return string_list(value)
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            return []
        if isinstance(decoded, list):
            return string_list(decoded)
    return []


def json_mapping(value: object) -> JsonObject:
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items() if is_json_value(item)}
    if not isinstance(value, str) or not value.strip():
        return {}
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError:
        return {}
    if not isinstance(decoded, Mapping):
        return {}
    return {str(key): item for key, item in decoded.items() if is_json_value(item)}


def is_json_value(value: object) -> bool:
    if value is None or isinstance(value, (bool, int, float, str)):
        return True
    if isinstance(value, list):
        return all(is_json_value(item) for item in value)
    if isinstance(value, Mapping):
        return all(isinstance(key, str) and is_json_value(item) for key, item in value.items())
    return False


def now_iso(app: AsecApplication) -> str:
    value = app.now()
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def lock_dict(handle: LockHandle) -> JsonObject:
    return {"name": handle.name, "token": handle.token, "metadata": handle.metadata}
