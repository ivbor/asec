from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


PolicyOutcomeKind = Literal[
    "accept",
    "request_changes",
    "retryable_block",
    "hard_block",
    "needs_operator",
    "needs_pm",
    "needs_capability",
    "failed",
]


@dataclass(frozen=True)
class PolicyOutcome:
    kind: PolicyOutcomeKind
    owner: str
    retryable: bool
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "owner": self.owner,
            "retryable": self.retryable,
            "reason": self.reason,
        }


def make_policy_outcome(
    kind: PolicyOutcomeKind,
    *,
    owner: str,
    reason: str,
    retryable: bool | None = None,
) -> PolicyOutcome:
    return PolicyOutcome(
        kind=kind,
        owner=owner,
        retryable=_default_retryable(kind) if retryable is None else retryable,
        reason=reason,
    )


def policy_kind(policy_outcome: dict[str, Any] | PolicyOutcome | None) -> str | None:
    if isinstance(policy_outcome, PolicyOutcome):
        return policy_outcome.kind
    if isinstance(policy_outcome, dict):
        kind = policy_outcome.get("kind")
        return str(kind) if kind is not None else None
    return None


def policy_owner(policy_outcome: dict[str, Any] | PolicyOutcome | None) -> str | None:
    if isinstance(policy_outcome, PolicyOutcome):
        return policy_outcome.owner
    if isinstance(policy_outcome, dict):
        owner = policy_outcome.get("owner")
        return str(owner) if owner is not None else None
    return None


def policy_is_retryable(policy_outcome: dict[str, Any] | PolicyOutcome | None) -> bool:
    if isinstance(policy_outcome, PolicyOutcome):
        return policy_outcome.retryable
    if isinstance(policy_outcome, dict):
        return bool(policy_outcome.get("retryable"))
    return False


def _default_retryable(kind: PolicyOutcomeKind) -> bool:
    return kind in {"request_changes", "retryable_block", "needs_pm", "needs_capability"}
