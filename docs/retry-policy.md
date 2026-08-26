# Retry Policy

Worker blockers use the existing failure and blocker categories. The retry
policy determines the kind of follow-up for an affected worker slice; it does
not decide whether one slice or the whole team is affected.

## Modes

- `same_slice`: retry the current worker slice after correcting execution.
- `implementation_repair`: reopen implementation work for a proven code
  contract failure, then run focused validation.
- `validation_only`: run focused checks against already changed files without
  reopening implementation work.
- `replan`: ask the team lead to split or reformulate the affected work.
- `pm_clarification`: requirements must return to PM before execution.
- `capability`: resolve a dependency, permission, or owned-path requirement.
- `wait`: recheck after a linked follow-up completes.
- `reconciliation`: resolve conflicting changes before retrying workers.
- `human_review`: stop because the blocker is not safely recognized.

## Current Mapping

| Category | Mode | Owner |
| --- | --- | --- |
| `unclear_requirements` | `pm_clarification` | PM |
| `merge_conflict` | `reconciliation` | Engineering lead |
| `dependency_blocked`, `missing_owned_path` | `capability` | Engineering lead |
| `test_failure`, `result_contract_error` after changes | `validation_only` | Worker team |
| model-classified missing export/import, runtime type error, or assertion | `implementation_repair` | Worker team |
| `scope_too_large`, `architecture_conflict`, `implementation_error` | `replan` | Team lead |
| `tool_failure`, `tool_contract_error`, `timeout`, `context_missing` | `same_slice` | Worker team |
| unknown category | `human_review` | Operator |

`retry_some` and `retry_all` remain scope decisions. They are selected from
task dependencies and the set of affected slices, while the table above
selects the behavior of each selected slice.
