from __future__ import annotations


def merge_configs(base: dict, override: dict) -> dict:
    merged = dict(base)
    merged.update(override)
    return merged
