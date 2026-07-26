# Phase 4 Foundations and Constraints

Phase 4 turns tool use into a controlled execution boundary. Agents may request work, but deterministic code decides whether the request is valid, allowed, needs approval, needs a lock, or must be denied.

## Phase 4 Goal

Provide safe, replayable, auditable tool execution for supervised worker tasks.

## Core Invariants

1. A tool request must validate before execution.
2. Unsupported tools are rejected.
3. Dangerous tool classes are denied or require explicit approval.
4. Write tools must respect task-owned paths.
5. Execution must not start when required locks cannot be acquired.
6. Locks must be released after success, failure, or executor exception.
7. Tool results must store exit code, stdout/stderr artifacts, summary, error class, and duration.
8. Every request, approval, execution, and failure must be auditable.
9. Phase 4 must reuse Phase 3 LLM error classes for model invocations and introduce new error classes only with tests and docs.

## Tool Lifecycle

```text
requested
  -> validated
  -> waiting_for_approval
  -> approved
  -> waiting_for_lock
  -> running
  -> succeeded | failed | denied
```

Some transitions are skipped:

1. Read-only and test execution requests may move directly from validated to running.
2. Denied requests stop at denied.
3. Approval-required requests must receive approval before running.

## Permission Classes

Initial classes:

1. `read_only`
2. `test_execution`
3. `workspace_write`
4. `dependency_install`
5. `network_access`
6. `credential_access`
7. `git_branching`
8. `git_merge`
9. `deployment`
10. `destructive`

## Execution Scope

Phase 4 should harden local execution only.

In scope:

1. Local file reads and listings.
2. Workspace writes and exact text edits within owned paths.
3. `git status`.
4. Allowlisted test commands.
5. Audit and artifact persistence.
6. Approval and lock enforcement.

Out of scope:

1. Distributed executors.
2. Remote broker adapters.
3. Deployment automation.
4. Unsupervised merge.
5. Arbitrary shell execution.
6. Long-horizon semantic drift scoring.

## Storage

Reuse existing tables:

1. `tool_requests`
2. `tool_results`
3. `locks`
4. `approvals`
5. `audit_events`
6. `artifacts`
7. `tasks`
8. `capabilities`

Add schema only if the implementation exposes a concrete gap.
