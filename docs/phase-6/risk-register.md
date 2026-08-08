# Phase 6 Risk Register

| ID | Risk | Severity | Early Signal | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| P6-R001 | Worker bypasses task boundaries | High | Tool requests touch paths outside `owned_paths` | Reuse Phase 4 ownership checks and fail closed | Platform |
| P6-R002 | Worker starts without usable context | High | Tool use begins without `context_bundle_id` | Require Phase 5 context bundle before worker run execution | Platform |
| P6-R003 | Worker output is accepted without review | High | Task completes without engineering-lead review evidence | Gate completion on review and operator decision | Engineering Lead |
| P6-R004 | Engineering-lead role remains too narrow | Medium | Reviews only architecture and not implementation results | Mitigated with worker-result review, result-summary, code-audit, and follow-up prompt/model-call test coverage | Product |
| P6-R005 | Code audit becomes noisy cleanup churn | Medium | Audit generates many low-value follow-up tasks | Use trigger thresholds, severity, and operator approval for follow-ups | Engineering Lead |
| P6-R006 | Model-assisted worker invents changes outside task intent | High | Plan/tool actions do not map to acceptance criteria | Store plan artifacts, require context bundle, and review result package | Engineering Lead |
| P6-R007 | Tool failures are not visible at worker level | Medium | Worker run says failed without traceable tool result | Link worker results to tool traces and error classes | Platform |
| P6-R008 | Review recommendations are treated as final authority | Medium | Operator decision is skipped | Keep operator approval/rejection as the final default gate | Operator |
| P6-R009 | Audit deletes code based on weak evidence | High | Dead-code recommendation directly triggers deletion | Convert audit findings into proposed tasks requiring tests and approval | Engineering Lead |
| P6-R010 | New model failures bypass Phase 3 taxonomy | Medium | Worker/review model calls store raw failures only | Reuse existing model error classes or add new classes with tests/docs | Platform |
| P6-R011 | Worker run lifecycle duplicates task lifecycle confusingly | Medium | Task and worker run states diverge without meaning | Keep worker states attempt-scoped and task states outcome-scoped | Platform |
| P6-R012 | Context ranking is over-trusted and hides relevant files | Medium | Worker ignores in-scope files not ranked highly | Phase 6 consumes ranking as guidance, not pruning, unless measured limits require pruning | Engineering Lead |

## Immediate Rules

1. No worker run starts without an existing task.
2. No worker execution starts without an assembled context bundle or explicit waiver.
3. No worker tool call bypasses Phase 4 request/result handling.
4. No task completion without engineering-lead review evidence and operator decision.
5. No code audit finding directly edits code; it proposes reviewed follow-up work.
6. All Phase 6 model calls reuse existing model error handling unless a new class is justified, documented, and tested in the same pass.
