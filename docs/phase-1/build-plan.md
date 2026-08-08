# Phase 1 Build Plan

This plan records the implemented deterministic PM interview and requirements gate.

## Build Principles

1. Keep requirements state structured and queryable.
2. Prefer deterministic checklist gates before model judgment.
3. Keep PM outputs out of architecture and implementation decisions.
4. Make approval and rejection auditable.
5. Preserve meaningful requirements history.
6. Keep live model model-call testing optional.

## Implemented File Tree

```text
asec/
  cli.py
  models.py
  pm.py
  prompt_checks.py
  prompts.py
  requirements.py
  requirements_history.py
  storage/schema.sql
  tests/model_calls/fixtures/
    pm_runner.py
    pm_scoring.py
tests/model_calls/fixtures/
  pm/
    README.md
    fixtures/
tests/
  fixtures/
  tests/interfaces/test_requirements_cli.py
  tests/model_calls/test_pm_model_calls.py
  test_pm_prompt.py
  test_requirements.py
```

## Module Responsibilities

`asec/requirements.py`

1. Ensure requirements rows exist.
2. Apply updates.
3. Summarize requirements.
4. Check completeness.
5. Approve and reject requirements.
6. Invalidate approval after meaningful edits.

`asec/requirements_history.py`

1. Record meaningful requirements changes.
2. Store changed fields.
3. Store before/after field values.
4. Store approval status transitions.
5. Write history artifacts.
6. List history rows.

`asec/pm.py`

1. Generate deterministic missing-field questions.
2. Persist interview turns.
3. Answer interview turns.
4. Apply answers to known checklist fields.

`tests/prompt_contracts/checks.py`

1. Validate PM prompt markers.
2. Validate PM output shape.

`tests/model_calls/pm_runner.py` and `tests/model_calls/pm_scoring.py`

1. Load fixtures.
2. Run static, replay, and live-capable model-call test modes.
3. Score PM JSON outputs.

## Build Order Used

1. Add structured requirements fields.
2. Add requirements operations.
3. Add PM interview turns.
4. Add deterministic question generation.
5. Add PM prompt contract.
6. Add PM model-call test fixtures.
7. Add answer-to-requirements mapping.
8. Add approval records.
9. Add requirements history.
10. Add CLI inspection.

## Verification

Run:

```bash
python -m pytest
.venv/bin/pytest tests/model_calls/test_*_model_calls.py
```

## Follow-Up Work

1. Add prompt schema artifact references.
2. Add more PM model-call test fixtures after Phase 2 artifacts exist.
3. Add optional requirements package export for human review.
