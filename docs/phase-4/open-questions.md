# Phase 4 Open Questions

These questions should be resolved while implementing the deterministic tool-executor hardening slice.

## Tool Schema

1. Should tool argument schemas be centralized or kept next to executor handlers?
   - Proposed default: centralize validators in the executor module or a small `tool_schemas.py` module when duplication appears.

2. Should unsupported arguments be rejected or ignored?
   - Proposed default: reject unsupported arguments so tool calls remain replayable and predictable.

## Permissions

3. Which classes require approval in Phase 4?
   - Proposed default: dependency installs, network access, credential access, git branching, git merge, and deployment require approval.
   - Decision: dependency installs, network access, credential access, git branching, git merge, and deployment require approval.

4. Which classes are denied by default?
   - Proposed default: destructive commands are denied by default.

5. Should Phase 4 allow arbitrary shell commands after approval?
   - Proposed default: no. Keep allowlisted command execution only.

## Locks

6. Should lock acquisition be blocking or fail fast?
   - Proposed default: fail fast, mark the request as waiting for lock, and let an operator or scheduler retry.

7. Should lock TTL be configurable per request?
   - Proposed default: use the existing fixed TTL first; make it configurable only when long-running tasks need it.

## Results and Errors

8. Should tool execution errors use the Phase 3 LLM taxonomy?
   - Proposed default: no. Reuse generic task/tool failure categories for non-model tools; keep Phase 3 taxonomy for model invocations.

9. Should failed tool execution create `failures` rows immediately?
   - Proposed default: only for task-scoped execution failures. Non-task diagnostic tool failures should remain tool results plus audit events.

## Integration

10. Should task readiness be checked for every task-scoped tool request or only before worker dispatch?
   - Proposed default: check before task-scoped write/test execution to prevent bypassing the readiness gate.

11. Should external broker clients be added for tool events?
   - Proposed default: no. Use local audit and event paths until cross-process workers exist.
