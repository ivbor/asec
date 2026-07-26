# Phase 4

Phase 4 hardens tool execution into a safe, auditable boundary for worker actions.

## Current Status

Phase 4 implementation is complete for the deterministic local executor scope.

Baseline already present from earlier phases:

1. Tool request and result tables.
2. Permission classifier.
3. Lock manager.
4. Audit event storage.
5. Approval ledger.
6. Local tool executor for dry runs, file reads, file listings, file writes, file edits, git status, and allowed pytest commands.
7. Result artifacts for stdout and stderr.

Implemented in Phase 4:

1. Per-tool argument validation before request persistence.
2. Executor lifecycle tests for approval-required and denied requests.
3. Explicit `tool.denied` audit events for denied requests.
4. Explicit `tool.waiting_for_lock` audit events for lock contention.
5. Explicit `tool.failed` audit events for failed executions.
6. Deterministic tool result error classes for success, validation, permission, ownership, command failure, timeout, and executor failures.
7. Task-scoped write/edit/test execution now checks task status, capability readiness, sprint approval context, and waiver state before execution.
8. Replayable tool request/result inspection helpers and `tool show` / `tool list` CLI commands.
9. Approved Phase 3 task to Phase 4 tool execution integration coverage, including request, result, and audit trace assertions.

Target deliverables:

1. Complete tool request schema validation. Done for current supported tools.
2. Harden permission classification. Done for current classifier scope.
3. Require approvals for risky but allowed tool classes. Done for current request/run guards and audit events.
4. Strengthen lock acquisition and release behavior. Done for current local executor paths.
5. Persist complete execution results and failure categories. Done for current local executor paths.
6. Add replayable audit views for tool requests and results. Done with helpers and CLI inspection commands.
7. Integrate task readiness, ownership, capability waivers, and tool execution. Implemented for current task-scoped local executor paths.

Documents:

1. `foundations.md` defines the executor boundary, lifecycle, and invariants.
2. `gap-analysis.md` tracks missing implementation pieces.
3. `open-questions.md` records decisions needed before implementation.
4. `risk-register.md` lists tool execution risks and mitigations.
5. `implementation-slice.md` proposes the smallest useful Phase 4 build.
6. `prompt-seeds.md` records prompt needs, if any, for executor review.
7. `build-plan.md` defines proposed modules, tests, build order, tool implementation reference, and tool examples.

Recommended next step:

Close Phase 4 after the final verification run, then begin Phase 5 code intelligence planning and implementation.
