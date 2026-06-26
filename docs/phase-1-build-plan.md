# Phase 1 Build Plan

Phase 1 implements the PM interview and requirements gate.

## Scope

The goal is to turn vague project goals into structured requirements that can be approved before architecture work begins.

## Files to Add or Update

1. `asec/schema.sql`
   - Extend `requirements` with structured Phase 1 fields.
   - Add `pm_interview_turns`.
2. `asec/models.py`
   - Add requirement update and PM interview input models.
3. `asec/requirements.py`
   - Create, update, summarize, check completeness, approve, edit, and reject requirements.
4. `asec/pm.py`
   - Record interview questions and answers.
   - Generate deterministic next questions from missing requirement fields.
5. `asec/cli.py`
   - Add `requirements` and `pm` command groups.
6. `tests/test_requirements.py`
   - Cover vague-goal conversion, missing-field refusal, approval/edit/reject, and interview turn recording.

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
5. The PM prompt is a tested draft with a machine-checkable output contract.
