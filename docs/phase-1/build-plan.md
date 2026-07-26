# Phase 1 Build Plan

This plan records the implemented deterministic PM interview and requirements gate.

## Build Principles

1. Keep requirements state structured and queryable.
2. Prefer deterministic checklist gates before model judgment.
3. Keep PM outputs out of architecture and implementation decisions.
4. Make approval and rejection auditable.
5. Preserve meaningful requirements history.
6. Keep live model evaluation optional.

## Implemented File Tree

```text
asec/
  cli.py
  models.py
  pm.py
  prompt_eval.py
  prompts.py
  requirements.py
  requirements_history.py
  schema.sql
  evals/
    pm_runner.py
    pm_scoring.py
evals/
  pm/
    README.md
    fixtures/
tests/
  fixtures/
  test_cli.py
  test_pm_evals.py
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

`asec/prompt_eval.py`

1. Validate PM prompt markers.
2. Validate PM output shape.

`asec/evals/pm_runner.py` and `asec/evals/pm_scoring.py`

1. Load fixtures.
2. Run static, replay, and live-capable eval modes.
3. Score PM JSON outputs.

## Build Order Used

1. Add structured requirements fields.
2. Add requirements operations.
3. Add PM interview turns.
4. Add deterministic question generation.
5. Add PM prompt contract.
6. Add PM eval fixtures.
7. Add answer-to-requirements mapping.
8. Add approval records.
9. Add requirements history.
10. Add CLI inspection.

## Verification

Run:

```bash
python -m pytest
python -m asec eval pm static
```

## Follow-Up Work

1. Add prompt schema artifact references.
2. Add more PM eval fixtures after Phase 2 artifacts exist.
3. Add optional requirements package export for human review.
