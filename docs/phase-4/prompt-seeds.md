# Phase 4 Prompt Seeds

Phase 4 should be primarily deterministic. Tool execution safety should not depend on model judgment.

## Prompt Candidates

| File | Candidate Role | Current Status | Phase 4 Use |
| --- | --- | --- | --- |
| none | none | Not planned | No prompt needed for initial executor hardening |

## Prompt Rules

1. Permission, schema, lock, ownership, and capability decisions must be deterministic.
2. A future model-assisted review prompt may summarize tool histories, but it must not authorize execution.
3. Any future Phase 4 prompt must include static and replay fixtures in the same implementation pass.
4. Model invocation failures must reuse the Phase 3 LLM taxonomy unless a new failure mode is introduced with tests and documentation.
