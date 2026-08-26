"""Deterministic token-usage estimates for model invocation records.

Provider usage is preferred when a client supplies it. When it does not, this
module estimates tokens from the UTF-8 payload size using four bytes per token.
The estimate is intended for trend and budget statistics, not billing.
"""

from __future__ import annotations

import json
import math
from typing import Any


def estimate_token_usage(prompt: Any, output: Any) -> dict[str, int]:
    """Estimate input, output, and total tokens for serialized payloads."""
    prompt_tokens = _estimate_payload(prompt)
    completion_tokens = _estimate_payload(output)
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }


def token_usage_or_estimate(
    token_usage: dict[str, int] | None,
    *,
    prompt: Any,
    output: Any,
) -> tuple[dict[str, int], str]:
    """Return provider usage when present, otherwise a clearly labelled estimate."""
    if token_usage is not None:
        return token_usage, "provider"
    return estimate_token_usage(prompt, output), "estimated"


def _estimate_payload(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, str):
        serialized = value
    else:
        serialized = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    if not serialized:
        return 0
    return math.ceil(len(serialized.encode("utf-8")) / 4)
