# Phase 4 Risk Register

| ID | Risk | Severity | Early Signal | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| P4-R001 | Tool schema accepts malformed arguments | High | Requests persist but fail unpredictably at execution time | Add per-tool validation before persistence | Platform |
| P4-R002 | Risky commands bypass approval | High | Dependency, network, credential, deployment, or git operations run without approval evidence | Expand permission tests and enforce approval status in executor | Platform |
| P4-R003 | Destructive actions are misclassified | High | `rm`, reset, truncate, or similar actions are treated as safe | Keep destructive class denied by default and test tokenization edge cases | Security |
| P4-R004 | Concurrent writes corrupt workspace state | High | Two requests modify overlapping paths | Use path/workspace locks and verify release behavior | Platform |
| P4-R005 | Locks are leaked after executor failure | Medium | Later requests remain stuck waiting for expired or orphaned locks | Release locks in finally blocks and test exception paths | Platform |
| P4-R006 | Tool results lose forensic detail | Medium | Operators cannot inspect exact stdout/stderr or duration | Store stdout/stderr artifacts, summaries, error class, and audit events | Platform |
| P4-R007 | Task-scoped tools bypass capability gates | High | Worker writes or tests despite missing required capabilities | Require dispatch readiness before task-scoped execution | Engineering Lead |
| P4-R008 | Arbitrary shell execution expands too early | High | Approval becomes a blanket escape hatch | Keep command execution allowlisted in Phase 4 | Security |
| P4-R009 | Tool failures are classified inconsistently | Medium | Monitoring cannot separate command failures, timeouts, validation errors, and ownership errors | Define deterministic tool error classes or map to existing failure categories with tests | Platform |
| P4-R010 | Audit timeline is hard to replay | Medium | Request, approval, result, and artifact IDs must be manually joined | Add tool request show/list helpers with result and audit context | Product |

## Immediate Rules

1. No unsupported tool execution.
2. No destructive tool execution.
3. No approval-required tool execution before approval.
4. No task-scoped writes outside owned paths.
5. No task-scoped execution that bypasses sprint approval and capability waiver gates.
6. No arbitrary shell execution in Phase 4.
7. Model invocation failures continue to use the Phase 3 LLM taxonomy.
