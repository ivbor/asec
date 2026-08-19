# Graph Refactor Inventory

This document freezes the intended execution shape and the currently known implementation edges before graph-oriented restructuring begins.

The target architecture is one main graph with explicit subgraphs. Runtime behavior should be traceable as a sequence of graph nodes, edge decisions, model calls, tool calls, lock operations, gates, and control handoffs. Domain modules may persist state, clients may call external systems, and interfaces may expose commands, but execution sequencing should live in graph definitions.

## Intended Main Graph

Source of truth: `plan.md`.

```text
START
  -> initialize_project
  -> pm_interview
  -> requirements_gate
       incomplete -> pm_interview
       complete -> architecture_council
  -> team_design
  -> initial_sprint_estimate
  -> sprint_planning
  -> capability_gate
       missing integration/token -> interrupt_for_connection
       ready -> task_dispatch
  -> team_worker_subgraphs in parallel
  -> collect_task_results
  -> engineering_lead_review
       success -> sprint_success
       gaps found -> gap_assignment -> revised_sprint_tasks -> task_dispatch
       failure -> failure_triage -> revised_sprint_tasks -> task_dispatch
  -> architecture_drift_gate
       scheduled -> architecture_drift_review
       otherwise -> continue
  -> client_goal_gate
       not done -> next_sprint
       done -> final_delivery
  -> END
```

## Intended Subgraphs

### PM Interview

```text
ask_client_questions
  -> receive_client_answer
  -> update_requirements
  -> requirements_completeness_check
       incomplete -> ask_client_questions
       complete -> summarize_requirements
```

### Architecture Council

```text
pm_context_summary
  -> engineering_lead_analysis
  -> software_architect_proposal
  -> pm_constraints_review
  -> architecture_debate
  -> architecture_decision_record
  -> architecture_approval_gate
       unresolved -> architecture_debate
       approved -> END
```

### Sprint Planning

```text
review_project_goal
  -> review_architecture
  -> review_previous_sprint_results
  -> engineering_lead_generates_candidate_tasks
  -> pm_reviews_scope
  -> estimate_sprint_capacity
  -> assign_owners
  -> capability_requirement_extraction
  -> sprint_plan_approval
       needs_revision -> engineering_lead_generates_candidate_tasks
       approved -> END
```

### Worker Team

Expected responsibility:

```text
plan_team
  -> decompose_team_task
  -> select_ready_team_tasks
  -> start_worker_attempt
  -> execute_worker_attempt
  -> local_review
       approved -> aggregate_team_result
       request_changes -> retry_worker_attempt
       blocked -> escalate_blocker
  -> aggregate_team_result
  -> complete_team
```

Worker retries belong inside this subgraph. They should not transition the parent task through `changes_requested -> ready`.

### Failure Triage

Expected responsibility:

```text
classify_failure
  -> determine_owner
  -> choose_resolution_strategy
       retry_same_task
       reformulate_task
       split_task
       substitute_task
       remove_task
       ask_client_or_request_integration
  -> produce_revised_work_plan
  -> return_to_task_dispatch
```

`unclear_requirements` is the planned failure category that routes back to PM clarification. This route should create or reuse a PM interview turn instead of producing an implementation follow-up task.

Only requirements-level ambiguity should use this edge: user intent, acceptance criteria, workflow conflict, data semantics, integration expectations, or non-functional constraints. Tool failures, ownership/path expansion, test failures, implementation errors, dependency blockers, and maintainability findings stay with worker-team, engineering-lead, failure-triage, or operator gates.

### Architecture Drift

Expected responsibility:

```text
collect_recent_changes
  -> compare_to_architecture
  -> classify_drift
  -> propose_macro_changes
  -> gate_drift_response
```

## Current Runtime Edge Inventory

### Server Tick Edges

Implemented in `asec/graph/main/graph.py` and `asec/graph/main/tick.py`.

Current tick sequence:

```text
scan_needed_code_maps
  -> assemble_planned_task_contexts
  -> move_planned_tasks_to_ready
  -> review_submitted_worker_results
  -> finalize_exhausted_worker_subloops
  -> escalate_terminal_worker_subloops
  -> gate_pending_code_audit_triggers
  -> dispatch_parallel_workers, when enabled
```

Current state: the server tick runs through explicit main graph nodes with edge decisions and trace context. Node action internals are now owned by `asec/graph/main/`.

### Task State Edges

Implemented through `transition_task` in `asec/states.py`.

Known callers:

```text
asec/cli.py                      manual transition command
asec/graph/main/tick.py          planned -> ready through the promote_ready_tasks node
asec/worker/workers.py           ready -> running
asec/worker/workers.py           running -> needs_review
asec/worker/workers.py           non-internal worker decision -> merged/changes_requested/failed
```

Current concern: `worker/workers.py` still owns top-level task transitions for non-internal runs. If all execution becomes team-subgraph execution, this path should become compatibility-only or be removed from automated server paths.

### Worker Team Dispatch Edges

Implemented mainly in `asec/worker_dispatcher.py`.

Current behavior:

```text
select candidate parent tasks
  -> prepare engineering team assignments
  -> execute team tasks, possibly in parallel
  -> run worker subloop until terminal
  -> record team task result
  -> aggregate team result
```

Current concern: one file combines task selection, team planning, parallel dispatch, team task execution, result aggregation, and recovery logic.

### Worker Subloop Edges

Implemented mainly in `asec/worker_subloops.py`.

Current behavior:

```text
create subloop
  -> execute worker attempt
  -> review attempt locally
       approve -> succeeded
       request_changes -> retry_requested
       block -> blocked
  -> retry until terminal or max attempts
  -> complete subloop
```

Current correction already made: retry no longer mutates parent task status back to `ready`. Internal subloop and team runs may create retry worker runs while parent task status is `needs_review` or `changes_requested`.

### Worker Execution Edges

Implemented mainly in `asec/worker_execution.py`.

Current behavior:

```text
create worker run
  -> assemble prompt payload
  -> call model
  -> parse model output
  -> execute requested tools, when tool loop is enabled
  -> submit worker result
```

Current concern: model calls, tool calls, parsing, retries, and result persistence need first-class trace events linked to graph/node context.

### Tool Execution Edges

Implemented mainly in `asec/tools/executor.py`.

Current behavior includes:

```text
tool request
  -> readiness validation
  -> schema validation
  -> permission/scope validation
  -> execution
  -> result persistence
```

Current concern: tool lifecycle is not yet a complete traceable state machine. It should emit trace events for schema validation, permission checks, lock acquisition/release, execution start/finish/failure/timeout, and result persistence.

### Code Intelligence Edges

Implemented mainly in:

```text
asec/code_intelligence/codebase_map.py
asec/code_intelligence/context_assembly.py
asec/code_intelligence/ctags.py
asec/code_intelligence/lsp.py
asec/code_intelligence/embeddings.py
```

Current behavior includes scanning, symbol extraction, context assembly, ranking, external providers, and context bundle persistence.

Current concern: code intelligence is a helper layer, not a traceable tool/node layer. Context ranking should log candidates, selected context, rejected context, provider used, fallback reason, and whether a prompt fell back to broad context.

Refactor cleanup rule: while splitting large modules, identify single-use functions and single-use helper abstractions in the touched area. Inline them or fold them into the owning module when they do not preserve a meaningful boundary, reduce real duplication, or serve as a stable public interface. Keep single-use functions only when they clarify an explicit graph node, tool boundary, adapter boundary, or externally callable CLI/API surface.

### Monitoring And Logging

Current modules:

```text
asec/monitoring/audit.py
asec/monitoring/runtime_logs.py
asec/model_clients/invocations.py
```

Current concern: audit events, runtime logs, model invocation records, tool traces, and future graph traces are related but not unified by a single trace context.

## Stale Or Accidental Edges Already Removed

These should not be reintroduced during refactor:

- Automatic accepted worker run -> code audit trigger model-call testing during every main tick.
- Accepted read-only worker runs -> code audit trigger creation.
- Worker blocker recheck -> parent task `changes_requested -> ready`.
- Worker subloop retry -> parent task `needs_review/changes_requested -> ready`.
- Internal worker-team/subloop decision -> parent task `merged/changes_requested/failed`.
- Internal worker-team/subloop accepted decision -> code audit trigger model-call testing.

## Suspect Edges To Review Before Migration

- Non-internal `decide_worker_run` still transitions parent task to final states. This may remain for manual compatibility, but should not be part of the team-subgraph server execution path.
- `submit_worker_result` transitions parent task to `needs_review`. For team-subgraph execution, local review may be the stronger owner of progress. Keep until the worker-team graph has a replacement.
- `create_worker_run` transitions the top-level task from `ready` to `running`. This is acceptable for now, but should become an explicit main graph edge or compatibility wrapper.
- Pending code audit triggers are still gated by the main graph. This is acceptable for explicitly created triggers, but automatic trigger creation must remain guarded by changed files.

## Target Module Boundaries

### Main Executable

```text
asec/runtime/app.py
```

Responsibility: wire config, database, clients, monitoring sinks, and graph runner. It should not contain graph node logic.

### Graph

```text
asec/graph/
  runner.py
  context.py
  events.py
  main/
  subgraphs/
```

Responsibility: execution sequence, edge decisions, control transfer, node lifecycle tracing.

### Interfaces

```text
asec/interfaces/cli/
```

Responsibility: command parsing and presentation only. CLI commands may invoke graph entrypoints or domain services but should not encode hidden graph edges.

### Tools

```text
asec/tools/runtime/
asec/tools/registry/
asec/tools/graph_tools/
```

Responsibility: traceable tool execution lifecycle, tool contracts, schema validation, permission checks, locks, execution, result persistence.

### Code Intelligence

```text
asec/code_intelligence/providers/
asec/code_intelligence/index/
asec/code_intelligence/context/
asec/code_intelligence/graph_tools/
```

Responsibility: provider-specific symbol/index extraction, context ranking, prompt bundle assembly, and traceable code-intelligence tool calls.

### Clients

```text
asec/clients/model/
asec/clients/database/
asec/clients/broker/
asec/clients/tools/
```

Responsibility: external/runtime adapters only. Clients should emit trace events through a shared trace recorder but should not decide graph edges.

### Monitoring

```text
asec/tracing/
asec/monitoring/
```

Responsibility: event schema, trace context propagation, stdout/file/database sinks, and queryable execution traces.

## Required Trace Events

Every runtime operation should carry trace context when executed under a graph run.

Core IDs:

```text
graph_run_id
subgraph_run_id
node_run_id
edge_run_id
model_invocation_id
tool_execution_id
lock_id
task_id
worker_run_id
worker_team_id
worker_team_task_id
```

Graph events:

```text
graph.run.started
graph.run.finished
subgraph.entered
subgraph.exited
node.started
node.finished
node.failed
edge.evaluated
edge.selected
control.yielded
control.received
```

Model events:

```text
model.invocation.requested
model.invocation.started
model.invocation.finished
model.invocation.failed
model.invocation.timed_out
model.output.parsed
model.output.invalid
```

Tool events:

```text
tool.requested
tool.schema_validation.started
tool.schema_validation.finished
tool.permission_check.started
tool.permission_check.finished
tool.lock.requested
tool.lock.acquired
tool.execution.started
tool.execution.finished
tool.execution.failed
tool.execution.timed_out
tool.lock.released
```

Parallelization and lock events:

```text
parallel.group.started
parallel.branch.started
parallel.branch.finished
parallel.branch.failed
parallel.group.join.started
parallel.group.join.finished
lock.requested
lock.acquired
lock.waiting
lock.released
lock.timeout
lock.conflict
```

Gate events:

```text
gate.opened
gate.blocked
operator.required
```

## Migration Rule

Move behavior only when there is a traceable replacement edge. During migration, temporary wrappers may remain, but they must delegate to graph nodes or domain services and must not introduce new hidden sequencing.

## First Implementation Slices

1. Add graph trace primitives without changing behavior.
2. Add main graph node wrappers around the current server tick actions.
3. Make `run_main_tick` call the main graph runner.
4. Move worker-team execution into subgraph node files.
5. Rework tool execution tracing.
6. Rework code intelligence as traceable providers/tools.
7. Split CLI by command domain after graph entrypoints are stable.
