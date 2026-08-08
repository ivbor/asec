from __future__ import annotations


def require_text(value: str, field_name: str) -> str:
    if not value or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def require_list(values: list[str], field_name: str) -> list[str]:
    if not values:
        raise ValueError(f"{field_name} must not be empty")
    return values
