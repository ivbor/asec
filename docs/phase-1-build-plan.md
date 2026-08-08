# Phase 1 Build Plan

Detailed Phase 1 documentation now lives in `docs/phase-1/`.

Phase 1 implements the deterministic PM interview and requirements gate.

## Current Status

The deterministic Phase 1 slice is implemented.

Implemented:

1. Structured requirements fields in `asec/storage/schema.sql`.
2. `pm_interview_turns` persistence.
3. Requirement create/update/summarize/check/approve/reject operations.
4. Deterministic PM next-question generation from missing checklist fields.
5. CLI command groups for `requirements` and `pm`.
6. PM prompt `pm-v1` with static contract checks.
7. Static, replay, and dry-run live PM prompt model-call testing fixtures.
8. Deterministic PM answers update matching requirements fields for checklist questions.
9. Structured requirements history with field-level before/after values and approval status transitions.
10. CLI inspection for requirements history.

Deferred Phase 1+ work:

1. Store approval artifacts with human decision context beyond current approval records where needed.
2. Add richer PM prompt output schema references in prompt registration.
3. Add live model model-call testing gates only after deterministic/replay failures are stable.

These are prompt/model-call testuation hardening items rather than blockers for the current requirements gate.

## Scope

The goal is to turn vague project goals into structured requirements that can be approved before architecture work begins.

## Implemented Files

1. `asec/storage/schema.sql`
   - Defines structured requirements fields, `pm_interview_turns`, and `requirements_history`.
2. `asec/planning/models.py`
   - Defines requirement update and PM interview input models.
3. `asec/requirements.py`
   - Creates, updates, summarizes, checks, approves, and rejects requirements.
4. `asec/pm.py`
   - Records interview questions and answers.
   - Generates deterministic next questions from missing requirement fields.
   - Applies answers from known checklist questions to requirements.
5. `asec/cli.py`
   - Exposes `requirements`, `requirements history`, and `pm` command groups.
6. `tests/test_requirements.py`
   - Covers vague-goal conversion, missing-field refusal, approval/edit/reject, requirements history, and interview turn recording.

## Deterministic Completeness Checklist

The requirements gate checks:

1. target users
2. core workflows
3. data model expectations
4. integrations
5. acceptance criteria
6. non-functional requirements
7. explicit assumptions

## Exit Criteria

1. A vague goal can become a structured requirements record.
2. The gate refuses to approve incomplete requirements.
3. The user can approve, edit, or reject requirements.
4. Interview questions and answers are persisted and audited.
5. Deterministic PM answers can update matching requirements fields.
6. Requirements changes and approval status changes are historically inspectable.
7. The PM prompt is a tested draft with a machine-checkable output contract.
