# ASEC Package Map

The `asec` package is split by runtime responsibility. New modules should fit one of these domains instead of being added at the package root by default.

The detailed domain contract is maintained in `docs/refactor/domain-map.md`. The target module architecture is maintained in `docs/refactor/architecture-migration.md`, with the ordered plan in `docs/refactor/architecture-migration-plan.md`. This file is a quick package-level orientation map.

## Core Runtime

- `runtime/`: interface-neutral application context, runtime configuration, database selection inputs, runtime directory setup, and shared constants that have not yet moved to domain-local modules.

## Start Here

- Process setup starts in `runtime/app.py` and `runtime/config.py`.
- User-facing command execution enters through `cli.py`, `__main__.py`, and `interfaces/cli/`.
- Server tick execution enters through `graph/main/tick.py`.
- Worker execution enters through `worker/worker_dispatcher.py`, then worker teams and subloops.
- Persistence setup starts in `storage/db.py`; domain reads and writes should use the owning domain's `storage/repositories/`.
- Tests are grouped by matching domain folders under `tests/`.

## Runtime Flow

- `graph/`: main graph, subgraphs, node execution, and edge tracing.
- `graph/main/tick.py`: server-tick entrypoint over the main graph.

## Persistence

- `storage/migration_steps/`: migration steps.
- `storage/db.py`, `storage/postgres.py`, and `storage/schema.sql`: database adapters, connection helpers, and base schema.
- Domain packages own their own `storage/sql/` and `storage/repositories/` modules.

## Execution Domains

- `control/`: projects, tasks, approvals, capabilities, capability reports, ownership, and state gates.
- `model_clients/`: model provider clients and live/dry-run adapters.
- `tools/`: tool schemas, registry, permission checks, execution, and result records.
- `code_intelligence/`: code maps, symbols, dependencies, embeddings, providers, and context assembly.
- `worker/`: worker dispatch, attempts, subloops, teams, blockers, path expansion, and worktree isolation.

## Planning And Review

- `planning/`: PM intake, requirements, architecture, sprint plans, task candidates, packaging, team boundaries, and team plans.
- `review/`: engineering-lead review, code audits, merge readiness, failure triage, reconciliation, post-merge validation, review records, and quality benchmarks.

## Observability

- `tracing/`: trace context and recorder.
- `monitoring/`: runtime logs, audit events, local event broker helpers, and persisted artifacts.

## Interfaces And Prompt Contracts

- `interfaces/cli/`: CLI command registration and command handlers.
- `cli.py`, `__main__.py`: executable CLI entrypoints.
- `prompt_contracts/`: runtime prompt seed registration. Prompt marker and output-shape checks live under `tests/prompt_contracts/`.

Package-root modules are still being reduced. Prefer adding new behavior under the domain package that owns it, and leave root modules only as executable entrypoints, temporary compatibility surfaces, or focused domain modules until they are split.

Substantial domains should converge toward explicit `module.py`, `service.py`, `repository.py`, `orm.py`, `providers/`, and `interfaces/` boundaries when the package is large enough to justify them.
