"""Model tier and reasoning-effort suggestions from task text."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping


EFFORT_LEVELS = {"low", "medium", "high"}
MODEL_TIERS = {"fast", "balanced", "deep"}


@dataclass(frozen=True)
class ModelSelection:
    model_tier: str
    reasoning_effort: str
    model: str | None = None
    confidence: float = 0.5
    reasons: list[str] = field(default_factory=list)
    signal_score: int = 0


LOW_EFFORT_PATTERNS = (
    ("typo", r"\btypo\b"),
    ("readme", r"\breadme\b"),
    ("docs", r"\bdocs?\b"),
    ("comment", r"\bcomment\b"),
    ("rename", r"\brename\b"),
    ("one-line", r"\bone[- ]?line\b"),
    ("small-copy", r"\bsmall copy\b"),
)

HIGH_EFFORT_PATTERNS = (
    ("from-scratch", r"\bfrom scratch\b"),
    ("greenfield", r"\bgreenfield\b"),
    ("architecture", r"\barchitecture\b"),
    ("refactor", r"\brefactor\b"),
    ("migration", r"\bmigration\b"),
    ("concurrency", r"\bconcurrency\b"),
    ("distributed", r"\bdistributed\b"),
    ("security", r"\bsecurity\b"),
    ("auth", r"\bauth\b"),
    ("rbac", r"\brbac\b"),
    ("performance", r"\bperformance\b"),
    ("benchmark", r"\bbenchmark\b"),
    ("plugin", r"\bplugin\b"),
    ("sdk", r"\bsdk\b"),
    ("api", r"\bapi\b"),
    ("storage", r"\bstorage\b"),
    ("sqlite", r"\bsqlite\b"),
    ("database", r"\bdatabase\b"),
    ("visual", r"\bvisual\b"),
    ("frontend", r"\bfrontend\b"),
    ("pixel", r"\bpixel\b"),
    ("image", r"\bimage\b"),
)

MEDIUM_EFFORT_PATTERNS = (
    ("bug", r"\bbug\b"),
    ("fix", r"\bfix\b"),
    ("test", r"\btest\b"),
    ("cli", r"\bcli\b"),
    ("gui", r"\bgui\b"),
    ("worker", r"\bworker\b"),
    ("tool", r"\btool\b"),
)


def suggest_model_selection(
    task_description: str,
    *,
    available_models: Mapping[str, str] | None = None,
    default_tier: str = "balanced",
) -> ModelSelection:
    """Suggest a model tier and reasoning effort from a task description.

    The selector returns a tier even when no concrete model catalog is supplied.
    Callers can pass mappings such as {"fast": "...", "balanced": "...",
    "deep": "..."} to enable actual model switching.
    """

    text = _normalized(task_description)
    low_matches = _matches(text, LOW_EFFORT_PATTERNS)
    medium_matches = _matches(text, MEDIUM_EFFORT_PATTERNS)
    high_matches = _matches(text, HIGH_EFFORT_PATTERNS)
    breadth_score = _breadth_score(text)
    score = len(medium_matches) + (2 * len(high_matches)) + breadth_score - len(low_matches)
    if high_matches and breadth_score:
        score += 1
    tier = _tier_for_score(score, default_tier=default_tier)
    effort = _effort_for_tier(tier)
    reasons = _reasons(low_matches, medium_matches, high_matches, breadth_score)
    models = {str(key): str(value) for key, value in dict(available_models or {}).items() if str(value).strip()}
    return ModelSelection(
        model_tier=tier,
        reasoning_effort=effort,
        model=models.get(tier),
        confidence=_confidence(score, reasons),
        reasons=reasons or ["defaulted to balanced because no strong task-complexity signals were found"],
        signal_score=score,
    )


def _normalized(value: str) -> str:
    return " ".join(value.lower().split())


def _matches(text: str, patterns: tuple[tuple[str, str], ...]) -> list[str]:
    return [label for label, pattern in patterns if re.search(pattern, text)]


def _breadth_score(text: str) -> int:
    score = 0
    if re.search(r"\bmultiple\b|\bmany\b|\bseveral\b|\bend[- ]?to[- ]?end\b", text):
        score += 1
    if re.search(r"\btests?\b.*\bdocs?\b|\bcli\b.*\bapi\b|\bfrontend\b.*\bbackend\b", text):
        score += 1
    if len(text) > 700:
        score += 1
    return score


def _tier_for_score(score: int, *, default_tier: str) -> str:
    if score <= 0:
        return "fast"
    if score >= 5:
        return "deep"
    if default_tier in MODEL_TIERS and score == 1:
        return default_tier
    return "balanced"


def _effort_for_tier(tier: str) -> str:
    if tier == "fast":
        return "low"
    if tier == "deep":
        return "high"
    return "medium"


def _confidence(score: int, reasons: list[str]) -> float:
    if not reasons:
        return 0.45
    return min(0.9, 0.55 + (abs(score) * 0.05) + (len(reasons) * 0.03))


def _reasons(
    low_matches: list[str],
    medium_matches: list[str],
    high_matches: list[str],
    breadth_score: int,
) -> list[str]:
    reasons = []
    if high_matches:
        reasons.append(f"high-complexity signals: {', '.join(sorted(high_matches)[:5])}")
    if medium_matches:
        reasons.append(f"implementation signals: {', '.join(sorted(medium_matches)[:5])}")
    if low_matches:
        reasons.append(f"small-task signals: {', '.join(sorted(low_matches)[:5])}")
    if breadth_score:
        reasons.append(f"breadth score: {breadth_score}")
    return reasons
