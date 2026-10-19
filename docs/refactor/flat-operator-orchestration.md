# Flat operator orchestration

## Decision

The execution graph owns planning and execution only.  It does not repair a
terminal worker-team result by creating continuations, reopening a team, or
changing a parent task's scope.  Those are explicit operator actions.

The steady-state graph is:

```
plan -> dispatch ready DAG nodes -> collect evidence -> validate parent
                                                    |
                                             terminal failure
                                                    v
                                           operator escalation
```

`blocked` is therefore a stable, observable state.  It is not an implicit
instruction for a later graph tick to retry, replan, accept, or mutate scope.

## Boundary

Each planned DAG node is immutable after dispatch.  It contains its owned
paths, assigned parent acceptance criteria, dependencies, and validation
contract.  A worker may edit and validate that node only.

Every parent acceptance criterion must be assigned to at least one planned
node before dispatch.  An incomplete plan is rejected before worker execution.

## Operator actions

The control plane exposes these actions against a blocked parent/task:

* `retry_node` — rerun the same immutable node.
* `replan_parent` — archive the current execution plan and request a complete
  replacement DAG using recorded failure evidence.
* `expand_scope_and_replan` — same as `replan_parent`, with approved owned
  path changes.
* `accept_with_exception` — move to review while retaining failed evidence.
* `abandon` — terminally stop the parent.

Only `replan_parent` and `expand_scope_and_replan` may create new work nodes.
They must supersede the prior plan rather than append a continuation beneath
it.

## Removal target

The legacy automatic-recovery path is removed in this order:

1. Stop invoking automatic parent review/retry from the main tick.
2. Replace `pending_replan`, continuation generation, retry-loop counters,
   and parent-review state mutations with one operator escalation record.
3. Retire worker-team internal continuation/replan helpers once all callers
   use the explicit control-plane action.
4. Reduce the graph review node to worker-result collection, parent
   validation, and escalation emission.

Runtime logging, durable dispatch jobs, worker execution, and SQLite retry
handling remain unchanged; they are infrastructure, not recovery policy.

## Acceptance tests

* A plan that leaves any parent acceptance criterion unassigned is rejected.
* A terminal worker failure creates one idempotent operator escalation.
* Repeated graph ticks do not change a blocked parent or create work.
* An operator `replan_parent` replaces the DAG and records the superseded
  plan; it never creates a nested continuation.
* `accept_with_exception` is auditable and does not claim validation passed.
