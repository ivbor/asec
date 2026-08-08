# Phase 4 Gap Analysis

This document tracks missing pieces before Phase 4 implementation.

## Existing Baseline

| Area | Current State | Phase 4 Need |
| --- | --- | --- |
| Tool request schema | Per-tool argument validation implemented before request persistence | Continue with lifecycle and integration hardening |
| Permission classifier | Present | Expand tests for risky command shapes and denied classes |
| Approval ledger | Approval-required requests cannot run before approval and denied requests cannot be approved or run | Add lifecycle audit improvements |
| Lock manager | Present | Verify contention, release on failure, and expired locks |
| Tool executor | Deterministic result error classes, task-scoped readiness/capability checks, replayable request/result inspection, and approved-task integration coverage are implemented for current local executor paths | Extend when new tools are introduced |
| Audit events | Explicit request, approval, execution, denial, lock-wait, and failed-execution events are present; request traces join request, result, approvals, and events | Extend views only when orchestration needs richer aggregation |
| Artifacts | Present | Ensure stdout, stderr, and relevant payloads are stored consistently |

## Missing Technical Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| Tool argument validation is mostly model-level and executor-level | Implemented for current supported tools with deterministic tests | Extend validators when new tools are added |
| Approval-required classes need stronger classifier tests | Implemented for dependency, network, credential, deployment, git branching, git merge, and destructive classes; executor lifecycle tests verify approval-required requests cannot run before approval; denied, lock-wait, and failed requests emit explicit audit events | Add replayable joined views |
| Lock wait path has limited operator visibility | Implemented with explicit `tool.waiting_for_lock` audit events containing lock keys and request owner | Add retry/scheduler behavior only when worker orchestration needs it |
| Executor exceptions are stored as generic failures | Implemented with deterministic tool result error classes and tests for validation, ownership, command failure, timeout, and success paths | Extend mappings only when new tool failure modes appear |
| Capability waiver integration is not fully tied to tool execution | Implemented for task-scoped write/edit/test execution using readiness, capability, sprint approval, promoted-candidate, and waiver checks | Extend only when new task-scoped tool types are introduced |
| Replayable tool audit view is incomplete | Implemented with request trace helpers, request summary helpers, `tool show` / `tool list` CLI commands, and approved-task integration coverage | Extend when new result consumers appear |

## Missing Prompt/Model-Call Test Infrastructure

Phase 4 should not require model prompts for the executor itself. If later review prompts inspect tool usage, they should be introduced with deterministic fixtures in the same phase that needs them.

## Build Readiness

Phase 4 can close for the deterministic local executor scope after the verification run. Future tool additions should follow the Phase 4 tool implementation reference and add their own schemas, permission checks, locks, result persistence, audit events, and tests.
