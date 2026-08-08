# Phase 2 Prompt Seeds

Phase 2 uses the architecture and engineering-lead prompt seeds as source material, but deterministic architecture artifacts should come first.

## Inventory

| File | Candidate Role | Current Status | Phase 2 Use |
| --- | --- | --- | --- |
| `prompts/software_architect.md` | Software architect | Draft, static/replay/live-capable model-call tests passing | Draft architecture package and ADR proposals |
| `prompts/engineering_lead.md` | Engineering lead | Draft, static/replay/live-capable model-call tests passing | Critique architecture, testing strategy, risks, and boundaries |
| `prompts/project_manager.md` | Project manager | Draft, static tests passing | Review product constraints and unresolved requirements |

## Required Architect Output Contract

The architect output contract now includes:

1. Architecture package summary.
2. Stack direction.
3. Data model direction.
4. API boundaries.
5. Integration list.
6. Security assumptions.
7. Observability assumptions.
8. Testing strategy.
9. ADR candidates.
10. Known risks.
11. Team boundary candidates.

## Required Engineering-Lead Review Contract

The engineering-lead review contract now includes:

1. Verdict.
2. Findings.
3. Required changes.
4. Test strategy critique.
5. Security and reliability concerns.
6. Ownership/boundary concerns.
7. Sprint-planning readiness.

## Model-Call Test Coverage

1. Static prompt contract checks.
2. Replay fixtures for architect and engineering-lead outputs.
3. Live-capable model-call test runner with dry-run model client support.
4. Deterministic validation before accepting model output.
5. Human approval before sprint planning.
