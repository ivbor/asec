# Phase 4 Implementation Slice

This is the smallest useful deterministic implementation slice for Phase 4.

## Objective

Harden local tool execution so worker tasks can safely request bounded reads, writes, test commands, and diagnostics with approval, locks, artifacts, and audit evidence.

## Suggested First Build

1. Inventory existing tool request/result schema and tests.
2. Add per-tool argument validators before request persistence. Done.
3. Expand permission classifier coverage for approval-required and denied classes. Done for classifier unit coverage.
4. Add explicit audit events for denied requests and lock-wait transitions. Done.
5. Verify locks are released after command failure and executor exceptions.
6. Tie task-scoped write/test execution to worker dispatch readiness. Done for current write/edit/test executor paths.
7. Persist deterministic tool error classes or mapped failure categories. Done for current executor result paths.
8. Add request/result show helpers for replayable inspection. Done.
9. Add CLI coverage for approval, run, show, and result inspection if missing. Done for `tool show` and `tool list`.
10. Add approved Phase 3 task to Phase 4 tool execution integration coverage. Done.

## Minimal CLI Commands

```text
asec tool request create
asec tool request approve
asec tool request run
asec tool request show
asec tool request list
asec tool result show
```

The exact command names should follow the current `asec` CLI structure.

## Storage Recommendation

Continue using SQLite plus artifacts.

Reuse:

1. `tool_requests`
2. `tool_results`
3. `locks`
4. `approvals`
5. `audit_events`
6. `artifacts`
7. `tasks`
8. `capabilities`

## First Acceptance Tests

1. Unsupported tools are rejected before persistence. Done.
2. Malformed arguments are rejected before persistence. Done.
3. Read-only tools do not require approval.
4. Approval-required classes cannot run before approval. Done.
5. Destructive actions are denied and cannot be approved into execution. Done.
6. Write/edit tools require a task and owned path.
7. Lock contention marks requests as waiting for lock and records audit context. Done.
8. Locks are released after success, command failure, and executor exceptions.
9. Tool results persist stdout/stderr artifact refs, exit code, duration, summary, and error class. Done for current executor result paths.
10. Task-scoped write/test tools require sprint approval and capability readiness or explicit waiver handling. Done for current write/edit/test executor paths.

Additional audit acceptance:

1. Failed executions emit `tool.failed` audit events with exit code, error class, summary, and result artifact references. Done.

## Tool Reference Acceptance

1. Phase 4 documentation includes a tool implementation checklist for future workers.
2. Phase 4 documentation includes valid and negative tool examples that future worker/tool implementations can reuse as fixtures.
3. New tools must not be considered worker-available until registry, schema validation, permission classification, lock behavior, execution behavior, result persistence, audit events, and tests are in place.

## Phase 4 Non-Goals

1. No arbitrary shell execution.
2. No remote worker execution.
3. No external broker client.
4. No merge/reconciliation automation.
5. No deployment automation.
6. No full lifecycle semantic drift scoring.
