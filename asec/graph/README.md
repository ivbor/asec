# Graph Domain

The graph package owns runtime sequencing. It defines which node runs next, when a subgraph receives control, and how graph execution is traced.

Graph modules should not own persistence, model-provider details, CLI presentation, or low-level tool execution. They call domain services, clients, and repositories through explicit node functions.

## Start Here

- `runner.py`: generic graph runner, edge selection, and node/edge tracing.
- `main/tick.py`: public server-tick facade over the main graph.
- `main/state.py`: main tick state construction and result assembly.
- `main/status.py`: server status counters for interfaces.
- `main/logging.py`: aggregate tick runtime logs and audit events.
- `main/graph.py`: main graph definition and edge topology.
- `main/edges.py`: ordered main graph edge list and edge conditions.
- `main/actions.py`: domain-service action adapters used by main graph nodes.
- `main/nodes/`: one observable top-level node per runtime step.
- `subgraphs/pm_interview/`: nested PM interview graph for requirement clarification and approval waiting.
- `subgraphs/architecture_council/`: nested architecture council graph for architecture proposal, debate, ADR, and approval loops.
- `subgraphs/sprint_planning/`: nested sprint planning graph for candidate task generation, PM scope review, capability extraction, and sprint approval loops.
- `subgraphs/worker_team/`: nested worker-team execution graph.

## Package Map

`runner.py`

- Runs a `GraphDefinition`.
- Records node and edge trace events.
- Passes shared graph state between nodes.

`main/`

- The main orchestration graph for one server tick.
- This is the top-level runtime loop that scans stale code maps, assembles task context, promotes ready work, reviews worker results, handles subloop escalation, gates code audits, and optionally dispatches worker teams.
- Runtime flow is traceable by reading `main/edges.py` and then the matching file in `main/nodes/` for each node name.
- `actions.py` keeps node action helpers out of the tick facade while avoiding hidden sequencing.
- `state.py`, `status.py`, and `logging.py` keep tick assembly, interface counters, and aggregate observability out of the graph definition.

`main/nodes/`

- One file per main graph node.
- Each node should describe one observable execution step and return a `NodeResult`.
- Nodes may delegate work to existing domain services while the refactor is in progress, but hidden sequencing should move into graph definitions over time.

`subgraphs/worker_team/`

- A nested graph for one worker-team slice.
- It prepares one team task, runs the worker subloop, and records the team result.
- Retry behavior belongs inside this subgraph, not in the main graph.
- Main graph dispatch can enter worker-team execution, but it must not add top-level retry edges for worker attempts.

`subgraphs/pm_interview/`

- A nested graph for requirement clarification before automated planning begins.
- It checks requirement completeness, asks missing PM questions, waits for unanswered turns, summarizes complete requirements when needed, and reports the operator approval wait.
- CLI commands remain an interface for answering PM turns; sequencing belongs to the graph.

`subgraphs/architecture_council/`

- A nested graph for the architecture council loop from `plan.md`.
- It sequences PM context, engineering-lead analysis, architect proposal, PM constraints review, debate, ADR recording, and approval looping.
- Architecture persistence and model calls remain in planning/model-client services; the subgraph owns control flow and PM clarification handoff for architecture ambiguity.

`subgraphs/sprint_planning/`

- A nested graph for the sprint planning loop from `plan.md`.
- It sequences goal review, architecture review, previous sprint review, candidate task generation, PM scope review, capacity estimation, owner assignment, capability extraction, and approval looping.
- Sprint persistence and capability reports remain in planning/control services; the subgraph owns control flow and PM clarification handoff for scope ambiguity.

## Naming Rule

Use `main graph` for the top-level runtime loop. Use `subgraph` for a nested execution unit such as worker-team execution. Do not add new graph packages named `parent`.
