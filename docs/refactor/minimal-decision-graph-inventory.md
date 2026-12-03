# Minimal Decision Graph: deletion inventory

Recorded 2026-11-07 against the working-tree baseline. This is the Phase 0
inventory required before removing competing lifecycle paths. It deliberately
names production writers and public entry points, not every reader or test.

## Measured deletion target

The immediately competing kernel, team/recovery, and parent-review modules
total **4,804 production lines**:

| Area | Files counted | Lines |
| --- | --- | ---: |
| Execution-kernel command/runtime and adapter | `asec/control_plane/execution_kernel.py`, `asec/execution_kernel/*.py` | 1,178 |
| Kernel MCP and migrations | `asec/interfaces/mcp/tools/execution_kernel.py`, `asec/storage/migration_steps/execution_kernel*.py` | 87 |
| Team recovery and continuation | `asec/worker/dispatch_team_recovery.py`, `asec/worker/team_continuations.py` | 707 |
| Dynamic decomposition and aggregation | `asec/worker/team_decomposition.py`, `asec/worker/team_results.py` | 1,941 |
| Parent review graph | `asec/graph/main/review_actions.py`, `asec/graph/main/nodes/review_worker_results.py` | 891 |

This is a deletion target, not authorization to remove it yet. The final
production change must remove more lifecycle code than the serial path adds.

## Authoritative legacy writers

| State | Writer boundary | Current production callers |
| --- | --- | --- |
| `worker_runs` | `asec/worker/workers.py:create_worker_run`, `submit_worker_result` | `worker_execution.py`, `worker_execution_storage.py`, `direct_validation.py`, CLI worker-run commands |
| `worker_teams`, `worker_team_tasks` | `asec/worker/worker_teams.py:create_worker_team`, `create_worker_team_tasks` | `dispatch_team_tasks.py`, `team_decomposition.py`, `worker_dispatcher.py` |
| team status/reopen/metadata | `asec/worker/storage/repositories/worker_teams.py` through `storage/sql/worker_teams.py` | team results, recovery, continuations, dispatcher |
| task lifecycle status | `asec/control/states.py:transition_task` | worker runs, graph actions, parent split, control-plane tasks |
| workflow gates | `asec/control/storage/sql/workflow_gates.py` | graph/review flow only |
| kernel objective command records | `asec/execution_kernel/commands.py` | `control_plane/execution_kernel.py`, API/CLI/MCP control adapters |

The serial decision graph intentionally reuses the append-only worker-run and
artifact records for the transition period, but it does not create teams,
team tasks, continuations, workflow gates, or kernel objective commands.

## Public competing entry points

These must remain readable until the serial controls have equivalent verified
coverage; they are deletion candidates after that gate:

- HTTP objective actions in `asec/interfaces/api/public_server.py` and routes.
- CLI objective, worker-team, worker-run, workflow, review, and dispatch
  commands under `asec/interfaces/cli/`.
- MCP `asec.objectives.*` tools in
  `asec/interfaces/mcp/tools/execution_kernel.py`.
- GUI objective/kernel panels in `asec/interfaces/gui/dashboard.py`.
- Runtime tick and dispatch entry points in `asec/runtime/app.py` and
  `asec/graph/main/`.

The replacement controls are `case show`, `case step`, and `case stop` in the
CLI, their API counterparts, and `asec.cases.get_projection`,
`asec.cases.validate_choice`, `asec.cases.step`, and `asec.cases.stop` in MCP.

## Cutover order

1. Walk and replay the remaining ladder cases using only serial case controls.
2. Prove API, CLI, MCP, and GUI replacement coverage for the selected case.
3. Remove kernel controls and their migration/adapter chain as one slice.
4. Remove team/recovery/review writers only after source search confirms no
   selected-case caller remains.
5. Attach a fresh line count and writer count to every deletion review.

No new lifecycle state, table, migration, team relation, continuation, or
automatic retry is permitted while this inventory remains active.
