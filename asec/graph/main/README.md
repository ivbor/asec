# Main Graph

The main graph is the top-level orchestration sequence executed by a server tick.

It is intentionally narrow: it coordinates existing domain services and worker-team subgraphs. It should not perform model prompting, direct SQL, tool execution, or CLI formatting itself.

## Current Tick Nodes

## Implementation Modules

`graph.py`

- Builds the `main_tick` `GraphDefinition` from the node registry and `MAIN_TICK_EDGES`.

`edges.py`

- Declares the main graph runtime edge topology in one ordered tuple.
- Owns edge conditions, including the optional `dispatch_workers` transition.

`tick.py`

- Runs one tick or tick loop through the graph runner.
- Records the aggregate tick log and audit event.
- Accepts optional model-client factories for worker dispatch, architecture council, engineering-lead review, and sprint planning.

`state.py`

- Builds graph state from public tick options.
- Converts graph state back into `MainTickResult`.
- Owns validation for dispatch-related tick inputs.

`results.py`

- Owns graph-main action, tick, and status result dataclasses.

`action_helpers.py`

- Owns shared action result helpers for failed and skipped node actions.

`review_actions.py`

- Owns worker-result review actions used by the `review_worker_results` node.
- Keeps triage review packaging out of the root orchestrator compatibility module.

`scan_code_maps`

- Refreshes stale or missing code intelligence maps needed before task execution.

`assemble_task_contexts`

- Builds context bundles for planned tasks so workers receive ranked code intelligence instead of broad repository dumps.

`promote_ready_tasks`

- Moves planned tasks with acceptable context into the ready state.

`review_worker_results`

- Processes submitted worker results through the current review path.

`finalize_subloops`

- Finalizes exhausted worker subloops.

`escalate_subloops`

- Escalates terminal subloops that need top-level handling.

`gate_code_audits`

- Gates pending code-audit triggers.

`dispatch_workers`

- Dispatches ready work into worker-team execution when server dispatch is enabled.
- Supports three dispatch modes at the graph boundary: synchronous dispatch for
  direct/local runs that need an immediate result, immediate async-job execution
  for one-shot tick parity, and queued background async dispatch for long-running
  server loops.
- Hands control to the worker-team subgraph through the worker dispatcher; retry behavior remains inside the worker-team/worker-subloop path, not as a main graph retry edge.

## Live Planning Model Calls

The server CLI keeps planning model execution explicit. `asec server tick --execute-planning-models`
passes Codex CLI clients into the architecture-council and sprint-planning subgraphs. Without the flag,
those subgraphs run only their deterministic handoff nodes and skip model-backed persistence.

## Refactor Direction

The main graph is now the implementation owner for server-tick sequencing. Remaining cleanup should keep moving node action internals toward smaller domain services where the current node action modules become too broad.
