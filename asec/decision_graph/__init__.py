"""Small, deterministic choice catalogue for serial development cases."""

from .catalogue import CaseSnapshot, Choice, ChoiceProposal, ChoiceValidation, Verification, available_choices, validate_choice
from .runtime import SerialStep, execute_proposed_choice
from .verification import VerificationEvidence, record_verification_evidence, run_declared_verification
from .worker_adapter import WorkerChoiceEvidence, execute_worker_choice
from .projection import get_case_projection, validate_case_choice
from .runner import SerialChoiceResult, execute_case_choice, record_case_stop

__all__ = [
    "CaseSnapshot",
    "Choice",
    "ChoiceProposal",
    "ChoiceValidation",
    "Verification",
    "available_choices",
    "validate_choice",
    "SerialStep",
    "execute_proposed_choice",
    "VerificationEvidence",
    "run_declared_verification",
    "record_verification_evidence",
    "WorkerChoiceEvidence",
    "execute_worker_choice",
    "get_case_projection",
    "validate_case_choice",
    "SerialChoiceResult",
    "execute_case_choice",
    "record_case_stop",
]
