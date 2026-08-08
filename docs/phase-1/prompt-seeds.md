# Phase 1 Prompt Seeds

Phase 1 focuses on the project manager prompt.

## PM Prompt Status

| File | Role | Version | Status | Model-Call Testing |
| --- | --- | --- | --- | --- |
| `prompts/project_manager.md` | Project manager | `pm-v1` | Draft | Static tests passing |

## Required PM Behavior

The PM prompt must:

1. Separate confirmed facts, assumptions, unknowns, and recommendations.
2. Ask concise questions that close checklist gaps.
3. Use the deterministic completeness checklist.
4. Refuse to mark requirements complete while fields are missing.
5. Return machine-checkable JSON.
6. Preserve human approval before architecture.
7. Avoid architecture, implementation, estimates, and code changes unless explicitly asked by the workflow.

## Model-Call Testing Modes

1. Static prompt contract checks.
2. Replay scoring of saved outputs.
3. Dry-run live mode by default.
4. Real live mode only with `--execute`.

## Deferred Hardening

1. Store explicit input and output schema artifact references.
2. Add more fixtures for evolving requirements.
3. Add fixtures for safety-sensitive requirements.
4. Add fixtures for engineering-lead questions.
5. Introduce live gates only after replay results are stable.
