# Phase 1 Implementation Slice

This is the smallest useful deterministic implementation slice for Phase 1.

## Objective

Create a PM requirements loop that can turn a vague project goal into structured, inspectable, historically auditable requirements before architecture begins.

## Implemented Build

1. Structured requirements table fields.
2. PM interview turn records.
3. Deterministic missing-field question generation.
4. Deterministic answer-to-field mapping for known checklist questions.
5. Requirements update, summary, completeness, approve, and reject operations.
6. Requirements history records with field-level before/after values.
7. Approval ledger integration for requirements decisions.
8. CLI commands for requirements and PM operations.
9. PM prompt static validation and model-call test fixtures.

## CLI Commands

```text
asec requirements show
asec requirements update
asec requirements check
asec requirements summarize
asec requirements approve
asec requirements reject
asec requirements history
asec pm ask
asec pm record
asec pm answer
asec pm list
.venv/bin/pytest tests/model_calls/test_*_model_calls.py
.venv/bin/pytest tests/model_calls/test_*_model_calls.py
.venv/bin/pytest tests/model_calls/test_*_model_calls.py
```

## Acceptance Tests

1. A vague goal can become structured requirements.
2. Incomplete requirements cannot be approved.
3. Requirements can be approved, edited back to pending, and rejected.
4. PM questions and answers are persisted and audited.
5. PM answers for known checklist questions update matching requirements.
6. Requirements updates record structured history.
7. No-op requirements updates do not create history rows.
8. Approval and rejection record status transition history.
9. PM prompt static model-call test passes.

## Phase 1 Non-Goals

1. No architecture council implementation.
2. No sprint planning.
3. No worker execution.
4. No live model dependency for approval decisions.
5. No broad semantic requirements scoring.
