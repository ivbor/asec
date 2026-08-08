# Phase 1 PM Prompt Hardening Plan

Detailed Phase 1 documentation now lives in `docs/phase-1/`.

The project manager prompt is promoted from a supervised seed into a structured draft prompt.

## Goals

1. Keep the PM role focused on requirements clarification.
2. Make outputs machine-checkable.
3. Prevent the PM from inventing facts.
4. Require assumptions to be explicit.
5. Require the deterministic completeness checklist before architecture.
6. Support concise client-facing questions.
7. Support engineering-lead question answering without opening unnecessary scope.

## Required PM Behaviors

The prompt must instruct the PM to:

1. Separate confirmed facts, assumptions, unknowns, and recommendations.
2. Ask only high-value questions needed to close requirements gaps.
3. Use the Phase 1 completeness checklist:
   - target users
   - core workflows
   - data model expectations
   - integrations
   - acceptance criteria
   - non-functional requirements
   - explicit assumptions
4. Prefer concise answers that close issues.
5. Refuse to mark requirements complete while checklist fields are missing.
6. Produce structured JSON output.
7. Preserve human approval before architecture.
8. Avoid implementation, architecture, estimates, or code changes unless explicitly asked.

## Required Output Shape

The PM output should be JSON with these top-level keys:

1. `mode`
2. `client_response`
3. `requirements_update`
4. `questions`
5. `assumptions`
6. `open_questions`
7. `acceptance_criteria`
8. `non_functional_requirements`
9. `completeness`
10. `risks`
11. `next_action`

## Model-Call Testing Strategy

Phase 1 does not evaluate live model quality yet. It evaluates:

1. Prompt contract completeness.
2. Required checklist coverage.
3. Required output schema coverage.
4. Sample PM output validation.
5. Prohibited behavior instructions.

## Current Status

`prompts/project_manager.md` is now `pm-v1`.

It is registered as:

1. role: `project_manager`
2. version: `pm-v1`
3. status: `draft`

Prompt validation is handled by prompt-contract and model-call tests, not by runtime prompt registration.

The current tests verify:

1. Required prompt contract markers are present.
2. Required completeness checklist fields are present.
3. Required JSON output keys are present.
4. Valid sample PM output passes schema validation.
5. Incomplete sample PM output fails schema validation.
