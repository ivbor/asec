# Control Plane Architecture Plan

This plan pivots the project from a CLI-shaped prototype into an interface-neutral orchestration system. The CLI remains available, but it stops being the architecture.

## Architecture Decision

Build a local-first service core with replaceable interaction planes.

The app should support CLI, UI, API, and automated server entrypoints without duplicating orchestration logic. Runtime sequencing belongs to graph and subgraph modules. Persistence belongs to domain-local repositories backed by shared storage infrastructure. External systems belong to clients and registries. Human interfaces call application services and graph entrypoints.

## Target Layers

```text
asec/
  app.py
  runtime/
  graph/
  storage/
    adapters/
    migration_steps/
  model_clients/
  tools/
    storage/
      repositories/
      sql/
  code_intelligence/
    storage/
      repositories/
      sql/
  control/
    storage/
      repositories/
      sql/
  planning/
    storage/
      repositories/
      sql/
  review/
    storage/
      repositories/
      sql/
  worker/
    storage/
      repositories/
      sql/
  monitoring/
    storage/
      repositories/
      sql/
  interfaces/
    cli/
    api/
    ui/
```

## Responsibilities

`asec/runtime/app.py`

- Build application context: config, database connection, model clients, tool registry, trace/log sinks.
- Expose workflow entrypoints for interfaces.
- Contain no node logic and no embedded SQL.

`asec/graph/`

- Own execution flow, node order, edge decisions, and subgraph handoff.
- Emit trace events for graph runs, node runs, edges, control transfer, parallel locks, model calls, and tool calls.

`asec/storage/`

- Own SQL text and database access by domain.
- Keep SQLite/PostgreSQL compatibility behind adapters and repository functions.
- Prevent node, client, and interface modules from writing ad hoc SQL.

`asec/model_clients/`

- Own model provider calls, timeouts, sandbox arguments, and model-specific errors.
- Emit invocation and trace events, but never decide graph edges.

`asec/tools/`

- Own tool contracts, schemas, permission checks, locks, execution, and result storage.
- Treat code intelligence as a tool-capable subsystem when it is used by workers or nodes.

`asec/monitoring/`

- Own structured events and sinks: stdout, file, database, and future broker consumers.
- Every meaningful runtime action should be traceable.

`asec/interfaces/`

- Own presentation and user interaction only.
- CLI should expose a small workflow surface and put detailed commands behind debug/admin namespaces.
- UI/API can call the same app services later.

## Interface Direction

Keep these as public CLI commands:

- `init`
- `run` or `server run`
- `tick` or `server tick`
- `status`
- `review`
- `inspect`

Move or alias the current detailed commands behind `debug` over time:

- direct database inspection
- manual state transitions
- direct worker/subloop mutations
- individual model-call test commands
- raw tool request operations
- low-level artifact/log/trace lookup

The goal is not to remove the debug surface immediately. The goal is to stop expanding it as the product interface.

## Storage Direction

Move embedded SQL in this order:

1. Project and task read/write repositories.
2. Worker runs, worker teams, subloops, and dispatch repositories.
3. Runtime logs, trace events, model invocations, tool requests/results.
4. Code intelligence repositories.
5. Requirements, architecture, sprint planning, reviews, failures.

Each migration pass should:

- create or extend one repository module;
- move SQL constants/functions into `asec/storage/`;
- update the domain module to call the repository;
- keep public domain function signatures stable;
- run focused tests for the touched domain.

## Execution Order

1. Create interface-neutral scaffolding: app context, interface package, storage package.
2. Route the package entrypoint through `interfaces.cli` while preserving `asec.cli` imports.
3. Move one small SQL domain to a repository as a pattern.
4. Split the current CLI into public workflow and debug registration modules. Done; detailed commands are available through the explicit `debug` namespace, not as top-level commands.
5. Move server/orchestrator commands behind app runtime entrypoints.
6. Move worker/team/subloop SQL into repositories.
7. Move monitoring SQL into repositories and unify trace/log/invocation query entrypoints.
8. Add UI/API only after the service core can run dogfood cycles through app entrypoints.

## Non-Goals For First Pass

- No HTTP server yet.
- No desktop UI yet.
- No full ORM migration yet.
- No deletion of existing debug commands yet.
- No broad rewrite of worker execution before storage and graph boundaries are clearer.

## First Pass Acceptance

- New module skeleton exists for app, interfaces, and storage.
- CLI entrypoint can be routed through the interface package.
- At least one domain stops owning direct SQL.
- Existing tests for the touched domain continue to pass.
