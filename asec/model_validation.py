from __future__ import annotations


def require_text(value: str, field_name: str) -> str:
    if not value or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def require_list(values: list[str], field_name: str) -> list[str]:
    if not values:
        raise ValueError(f"{field_name} must not be empty")
    return values


def require_string_list(values: list[str], field_name: str, *, allow_empty: bool = False) -> list[str]:
    if not isinstance(values, list):
        raise ValueError(f"{field_name} must be a list")
    if not allow_empty and not values:
        raise ValueError(f"{field_name} must not be empty")
    for index, value in enumerate(values):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name}[{index}] must be a non-empty string")
    return values


def require_choice(value: str, field_name: str, allowed: set[str], *, message: str | None = None) -> str:
    require_text(value, field_name)
    if value not in allowed:
        if message is not None:
            raise ValueError(message)
        raise ValueError(f"{field_name} must be one of: {', '.join(sorted(allowed))}")
    return value
