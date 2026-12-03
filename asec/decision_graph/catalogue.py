"""Pure decision catalogue for the first serial development loop.

This module deliberately owns no persistence, model client, scheduler, or
tool execution.  It maps observed evidence to choices and validates a model's
proposal against that map.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Choice(StrEnum):
    INSPECT = "inspect"
    IMPLEMENT = "implement"
    VERIFY = "verify"
    REPAIR = "repair"
    REQUEST_INPUT = "request_input"
    STOP = "stop"


class Verification(StrEnum):
    ABSENT = "absent"
    PASSED = "passed"
    FAILED = "failed"


@dataclass(frozen=True)
class CaseSnapshot:
    """Only facts observed by the runtime are inputs to the graph."""

    has_context: bool
    has_writable_scope: bool
    has_changed_files: bool
    verification: Verification = Verification.ABSENT
    repairable_failure: bool = False
    missing_external_prerequisite: bool = False
    stopped: bool = False


@dataclass(frozen=True)
class ChoiceProposal:
    """A model-proposed next action; it has no authority by itself."""

    choice_id: str
    reason: str = ""


@dataclass(frozen=True)
class ChoiceValidation:
    accepted: bool
    choice: Choice | None
    allowed_choices: tuple[Choice, ...]
    reason: str | None = None


def available_choices(snapshot: CaseSnapshot) -> tuple[Choice, ...]:
    """Return every valid next action in a stable order.

    Precedence is intentional: explicit stop and missing external input cannot
    be bypassed by a model choosing implementation, while a captured verifier
    failure always leads to repair rather than a generic retry state.
    """
    if snapshot.stopped:
        return (Choice.STOP,)
    if snapshot.missing_external_prerequisite:
        return (Choice.REQUEST_INPUT,)
    if not snapshot.has_context:
        return (Choice.INSPECT,)
    if snapshot.repairable_failure:
        return (Choice.REPAIR,)
    if snapshot.verification is Verification.FAILED:
        return (Choice.REPAIR,)
    if snapshot.verification is Verification.PASSED:
        return (Choice.STOP,)
    if snapshot.has_changed_files:
        return (Choice.VERIFY,)
    if snapshot.has_writable_scope:
        return (Choice.IMPLEMENT,)
    return (Choice.INSPECT,)


def validate_choice(snapshot: CaseSnapshot, proposal: ChoiceProposal) -> ChoiceValidation:
    """Accept only an enumerated choice that is available for observed facts."""
    allowed = available_choices(snapshot)
    try:
        choice = Choice(proposal.choice_id)
    except ValueError:
        return ChoiceValidation(
            accepted=False,
            choice=None,
            allowed_choices=allowed,
            reason="unknown choice",
        )
    if choice not in allowed:
        return ChoiceValidation(
            accepted=False,
            choice=choice,
            allowed_choices=allowed,
            reason="choice is not available for the observed evidence",
        )
    return ChoiceValidation(accepted=True, choice=choice, allowed_choices=allowed)
