# Phase 4 Build Plan

This plan defines the first implementation pass for tool executor hardening and replayable audit.

## Build Principles

1. Keep execution decisions deterministic.
2. Validate tool requests before persistence where possible.
3. Deny destructive actions by default.
4. Require explicit approval for risky but allowed actions.
5. Enforce task ownership and capability readiness before task-scoped execution.
6. Acquire locks before execution and release them after every terminal outcome.
7. Persist exact results as queryable metadata plus artifacts.
8. Emit audit events for every meaningful request lifecycle transition.
9. Reuse Phase 3 LLM error classes for model invocations; do not mix them into non-model tool failures.

## Proposed File Tree

```text
asec/
  tools/
    executor.py
    registry.py
    results.py
    permissions.py
    locks.py
  failures.py
  states.py
  models.py
  cli.py
  storage/schema.sql
tests/
  test_tool_executor.py
  test_permissions.py
  test_locks.py
  test_tasks.py
  tests/interfaces/test_tools_cli.py
```

Add new files only if the current modules become too broad, for example:

```text
asec/tools/schemas.py
asec/tools/audit_views.py
```

## Schema Review

Reuse `tool_requests`.

Required behavior:

1. Persist request identity, project, task, requester, tool name, arguments, working directory, permission class, validation status, lock keys, approval status, lifecycle status, and timestamps.
2. Reject unsupported tools.
3. Reject malformed arguments before execution.
4. Store denial state explicitly.

Reuse `tool_results`.

Required behavior:

1. Persist request ID.
2. Persist exit code.
3. Persist stdout and stderr artifact references.
4. Persist result summary.
5. Persist produced artifact references.
6. Persist error class.
7. Persist duration.
8. Persist token usage only for tools that produce it.

Reuse `locks`.

Required behavior:

1. Acquire locks atomically.
2. Release acquired locks on partial acquisition failure.
3. Expire stale locks.
4. Keep deterministic lock key derivation for write and workspace execution.

## Error Handling Plan

Non-model tool failures should use deterministic tool/failure classes. Start with these result `error_class` values:

| Error Class | Meaning | Default Resolution |
| --- | --- | --- |
| `none` | Tool completed successfully | continue |
| `validation_error` | Request or arguments failed schema validation | reformulate_task |
| `permission_denied` | Permission policy denied execution | ask_human |
| `approval_required` | Request requires approval before running | ask_human |
| `lock_unavailable` | Required lock is currently held | retry_same_task |
| `ownership_violation` | Request targets paths outside task ownership | reformulate_task |
| `capability_missing` | Task-scoped execution lacks available or waived capability | ask_human |
| `command_failed` | Command ran and returned nonzero exit code | retry_same_task |
| `timeout` | Command exceeded execution timeout | retry_same_task |
| `executor_error` | Executor raised an unexpected internal error | ask_human |

If a model invocation is involved, use the Phase 3 LLM taxonomy instead.

## Module Responsibilities

`asec/tools/executor.py`

1. Validate and persist tool requests.
2. Classify permission and approval state.
3. Derive lock keys.
4. Execute supported tools.
5. Persist tool results.
6. Record audit events for lifecycle transitions.
7. Enforce task readiness for task-scoped write/test execution.

`asec/tools/permissions.py`

1. Classify read-only, test, write, dependency, network, credential, git, deployment, and destructive requests.
2. Explain decisions with deterministic reasons.
3. Keep approval-required and denied classes centralized.

`asec/tools/locks.py`

1. Acquire and release single and multiple locks.
2. Expire stale locks.
3. Preserve all-or-nothing acquisition behavior.

`asec/failures.py`

1. Record task-scoped tool failures when they should drive retry, split, reformulation, or human escalation.
2. Reuse existing failure categories unless Phase 4 introduces a tested new category.

`asec/cli.py`

1. Expose request creation.
2. Expose approval.
3. Expose execution.
4. Expose request/result inspection.

## Tool Implementation Reference

Every new local tool should be built against this checklist so future workers have a stable reference instead of inferring executor rules from existing handlers.

1. Add the tool name to `asec/tools/registry.py`.
2. Add a per-tool argument validator.
   - Reject missing required arguments.
   - Reject unsupported arguments unless the tool explicitly accepts free-form metadata.
   - Normalize only where deterministic and lossless.
3. Add or confirm permission classification.
   - Read-only tools should not require approval.
   - Workspace writes must be classified as `workspace_write`.
   - Dependency, network, credential, git branching, git merge, and deployment actions require approval.
   - Destructive actions remain denied by default.
4. Add deterministic lock-key derivation.
   - Path-writing tools lock exact normalized paths.
   - Workspace-wide commands lock the normalized workspace.
   - Pure read-only tools usually need no lock.
5. Add the executor handler.
   - Resolve paths relative to the project root.
   - Enforce root containment.
   - Enforce task ownership for task-scoped writes.
   - Return a `ToolExecutionResult`.
6. Map results to deterministic tool error classes.
   - Success uses `none`.
   - Command failures use `command_failed`.
   - Timeouts use `timeout`.
   - Ownership failures use `ownership_violation`.
   - Validation failures use `validation_error`.
7. Persist result artifacts and audit events.
   - `tool.executed` is always emitted after execution.
   - `tool.failed` is emitted for failed executions.
   - Approval, denied, and lock-wait transitions remain explicit events.
8. Add tests before treating the tool as available to workers.

## Tool Examples For Testing

These examples should be kept as regression fixtures for current and future tool implementations.

| Tool | Valid Example | Expected Class | Expected Result |
| --- | --- | --- | --- |
| `dry_run` | `{"x": 1}` | `read_only` | echoes sorted JSON with `error_class=none` |
| `read_file` | `{"path": "README.md"}` | `read_only` | reads a file under project root |
| `list_files` | `{"path": "."}` | `read_only` | lists files under project root |
| `git_status` | `{}` | `read_only` | runs safe `git status --short` |
| `test_command` | `{"command": ["python", "-m", "pytest", "--version"]}` | `test_execution` | locks workspace and records test output |
| `write_file` | `{"path": "src/example.txt", "content": "hello"}` | `workspace_write` | requires task readiness and owned path |
| `edit_file` | `{"path": "src/example.txt", "old": "alpha", "new": "beta"}` | `workspace_write` | requires task readiness, owned path, and exactly one match |

Negative examples:

1. `{"command": ["rm", "-rf", "."]}` must be denied as `destructive`.
2. `{"command": ["pip", "install", "requests"]}` must wait for approval as `dependency_install`.
3. `{"command": ["curl", "https://example.com"]}` must wait for approval as `network_access`.
4. `{"command": ["git", "checkout", "-b", "feature/x"]}` must wait for approval as `git_branching`.
5. A task-scoped write on a `planned` task must be blocked before execution.
6. A task-scoped write outside `owned_paths` must fail as `ownership_violation`.
7. A task-scoped write with stale missing capabilities must be blocked before execution.

## Build Order

1. Audit current tool schema, CLI commands, and tests. Done for the initial validator slice.
2. Add per-tool request validators and tests. Done.
3. Expand permission classifier tests for risky command shapes. Done for dependency, network, credential, deployment, git branching, git merge, and destructive classes.
4. Add denial and approval lifecycle audit events where missing. Approval events, denied-request events, lock-wait events, and failed-execution events are present.
5. Add lock-wait audit event and tests. Done.
6. Harden result `error_class` mapping for validation, permission, lock, ownership, command, timeout, and executor failures. Done for current executor result paths.
7. Add task readiness and capability gate checks before task-scoped execution. Done for current write/edit/test executor paths.
8. Add replayable request/result inspection helper or CLI coverage. Done.
9. Add integration tests covering approved Phase 3 task -> tool request -> execution result -> audit trail. Done.
10. Update docs after each implemented slice.

## Verification

Run:

```bash
python -m pytest --cov=asec --cov-report=term-missing
```

Coverage should continue to exclude prompt files.

## Exit Criteria

1. Tool requests validate deterministically. Done for current supported tools.
2. Approval-required requests cannot execute before approval. Done.
3. Denied requests cannot execute. Done.
4. Locks prevent concurrent conflicting execution. Done.
5. Locks are released after success, failure, and exceptions. Done.
6. Task-scoped write/test execution respects sprint approval, ownership, and capability readiness. Done for current write/edit/test executor paths.
7. Tool results are persisted with artifacts, duration, summary, and error class. Done for current executor result paths.
8. Tool request/result history is replayable through helpers or CLI. Done.
9. Phase 3 LLM error taxonomy remains the source of truth for model invocation failures. Done.
