"""Serial executor seam for the minimal decision graph.

Persistence and actual model/tool adapters remain outside this module.  The
seam ensures that an executor can only run a choice accepted by the pure
catalogue and that the next choices are derived from runtime-observed facts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable

from .catalogue import CaseSnapshot, Choice, ChoiceProposal, ChoiceValidation, available_choices, validate_choice


ChoiceExecutor = Callable[[Choice], Awaitable[CaseSnapshot]]


@dataclass(frozen=True)
class SerialStep:
    before: CaseSnapshot
    validation: ChoiceValidation
    after: CaseSnapshot | None
    next_choices: tuple[Choice, ...]


async def execute_proposed_choice(
    snapshot: CaseSnapshot,
    proposal: ChoiceProposal,
    *,
    executor: ChoiceExecutor,
) -> SerialStep:
    """Validate then execute exactly one choice; reject proposals side-effect free."""
    validation = validate_choice(snapshot, proposal)
    if not validation.accepted or validation.choice is None:
        return SerialStep(snapshot, validation, None, validation.allowed_choices)
    after = await executor(validation.choice)
    return SerialStep(snapshot, validation, after, available_choices(after))
