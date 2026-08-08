# Domain Map

This document defines the intended code domains for ASEC. It is the boundary guide for refactor work: before moving or creating code, decide which domain owns the behavior, when that behavior executes, and which other domains it may call.

The goal is not only smaller files. The goal is that a reader can open the repository and understand where runtime flow, persistence, model calls, tools, planning, review, monitoring, interfaces, and model-facing test support live.

The target module architecture is defined in `docs/refactor/architecture-migration.md`. The ordered migration plan is maintained in `docs/refactor/architecture-migration-plan.md`. Domain moves should follow that migration contract when a package is large enough to need service, repository, provider, interface, or table-gateway layers.

## Execution Model

ASEC has one local-first service core with replaceable interaction planes.

Typical runtime flow:

1. An interface receives intent.
2. The application runtime builds context: config, database, clients, registries, tracing.
3. A graph entrypoint executes the main graph or a subgraph.
4. Graph nodes call domain services.
5. Domain services call repositories, model clients, tools, code intelligence, and review logic.
6. Monitoring records graph events, model invocations, tool executions, logs, artifacts, and gates.
7. Interfaces inspect or present the resulting state.

Boundary rule:

- Interfaces present and accept commands.
- Graphs sequence execution.
- Domain services make domain decisions.
- Repositories persist state.
- Clients talk to external runtimes.
- Monitoring observes, records, and exposes traces.

Target package rule:

- Domain packages should converge on explicit module, service, repository, provider, interface, and micro-ORM/table-gateway boundaries where the size of the domain justifies it.
- CLI, API, UI, and test harnesses should call the same service entrypoints instead of each interface reimplementing workflow logic.
- Storage remains responsible for backend adapters and migrations; domain persistence should still become local and intention-revealing through repositories/table gateways.

## Domain Summary

| Domain | Current location | Executes when | Owns |
| --- | --- | --- | --- |
| Application runtime | `runtime/` | Process startup, command setup, server setup | Dependency wiring and app context |
| Graph runtime | `graph/` | Server ticks and subgraph runs | Execution order, node boundaries, control handoff |
| Storage | `storage/` | Any persisted read/write, migration, startup DB probe | SQL, repositories, migrations, database adapters |
| Model clients | `model_clients/` | Any LLM call | Provider calls, timeouts, error classification, invocation records |
| Tools | `tools/` | Worker tool loop, manual tool commands, future graph tools | Tool contracts, permission checks, locks, execution, results |
| Control and state | `control/` | Project/task/capability/approval creation and state-gate checks | Projects, tasks, approvals, capabilities, capability reports, ownership, state gates |
| Code intelligence | `code_intelligence/` | Project onboarding, stale-map refresh, context assembly, worker planning | Code maps, scanner support, providers, symbols, dependencies, ranked context |
| Planning and requirements | `planning/` | Goal intake, requirements approval, architecture, sprint planning, task packaging | Traceable planning artifacts |
| Worker runtime | `worker/` | Worker dispatch, worker-team execution, worker attempts, retries | Work execution state, team slices, attempts, local review loops, blockers |
| Review and quality | `review/` | Worker result review, audits, failure handling, merge gates, benchmarks | Quality decisions and remediation proposals |
| Monitoring and traceability | `monitoring/`, `tracing/` | Throughout graph, model, tool, worker, review, and interface operations | Trace context, logs, audit events, artifacts |
| Interfaces | `interfaces/`, `cli.py`, `__main__.py` | User commands, debug commands, future API/UI calls | Parsing, presentation, interface-specific validation |
| Prompt registry | `prompt_contracts/` | Prompt registration | Runtime prompt seed registry |

## Application Runtime

Primary modules:

- `asec/runtime/app.py`
- `asec/runtime/config.py`
- `asec/runtime/constants.py`
- `asec/runtime/module.py`

What sits here:

- Config object creation and validation.
- Database backend selection.
- Shared registry construction.
- Application context for CLI, server, future API, and future UI.
- Constants that are genuinely cross-domain.

When it executes:

- At process startup.
- Before a command, server tick, model-call test, or future API request enters domain logic.

What it does:

- Wires dependencies.
- Creates the runtime context.
- Keeps interfaces from knowing how to build every dependency manually.

May call:

- Storage connection helpers.
- Model client factories.
- Tool registries.
- Monitoring setup.

Must not contain:

- Graph node logic.
- Embedded SQL.
- CLI presentation.
- Provider-specific model execution details.
- Domain-specific task decisions.

Refactor direction:

- Make app context the shared entrypoint for CLI, server, API, and UI.
- Move any remaining ad hoc setup from CLI modules into runtime helpers when it is not presentation-specific.

## Graph Runtime

Primary modules:

- `asec/graph/`

What sits here:

- `GraphDefinition`, `GraphEdge`, `NodeResult`, and graph runner mechanics.
- `graph/main/`: the main server-tick graph.
- `graph/main/actions.py`: domain-service action adapters used by main graph nodes.
- `graph/main/status.py`: server status counters for interfaces.
- `graph/main/logging.py`: aggregate tick runtime logs and audit events.
- `graph/main/nodes/`: one observable top-level runtime step per node.
- `graph/main/tick.py`: server-tick execution facade over the main graph.
- `graph/main/review_actions.py`: worker-result review action implementation for the review node.
- `graph/subgraphs/`: nested flows such as worker-team execution.

When it executes:

- During `server tick` or `server run`.
- During worker-team subgraph execution.
- Later, during full sprint-level graph execution.

What it does:

- Selects which node runs next.
- Records graph, node, edge, and subgraph trace events.
- Hands control into subgraphs and receives results back.
- Makes execution order visible and auditable.

May call:

- Domain services.
- Worker runtime entrypoints.
- Review/quality services.
- Code intelligence refresh/context services.
- Monitoring/tracing recorders.

Must not contain:

- Direct SQL.
- Model prompt construction.
- Tool implementation details.
- CLI formatting.
- Large business decisions hidden inside anonymous helper chains.

Naming rule:

- Use `main graph` for the top-level runtime loop.
- Use `subgraph` for nested execution.
- Do not introduce `parent graph` packages or names.

Refactor direction:

- Keep server-tick sequencing in explicit graph nodes.
- Keep worker retries inside worker-team subgraphs.
- Introduce future sprint-level graph only when it has clear ownership of sprint aggregation.

## Storage

Primary modules:

- `asec/storage/migration_steps/`
- `asec/storage/migrations.py`
- `asec/storage/db.py`
- `asec/storage/postgres.py`
- `asec/storage/schema.sql`

What sits here:

- Migration steps grouped by create-table or schema area.
- SQLite/PostgreSQL connection and adapter behavior.
- Backend compatibility rules.
- Base schema setup.

When it executes:

- During startup migration.
- During every persisted read/write.
- During tests that create temporary state.
- During backend selection when PostgreSQL is available or SQLite fallback is used.

What it does:

- Provides durable state access.
- Hides database-specific connection and parameter details.
- Keeps domain modules from owning SQL strings.

May call:

- Database adapter helpers.
- JSON serialization helpers.

Must not contain:

- Graph sequencing.
- Model prompts.
- Worker execution loops.
- CLI formatting.
- Quality decisions.

Refactor direction:

- Move remaining SQL out of root domain modules.
- Keep repository APIs stable while moving SQL.
- Avoid ORM introduction unless the repository layer becomes harder to maintain than explicit SQL.

## Model Clients

Primary modules:

- `asec/model_clients/base.py`
- `asec/model_clients/codex_cli.py`
- `asec/model_clients/dry_run.py`
- `asec/model_clients/errors.py`
- `asec/model_clients/invocations.py`

What sits here:

- Provider-neutral model request/response interface.
- Codex CLI subprocess execution.
- Dry-run model client for mocked model-call tests.
- Timeout behavior for LLM calls.
- Model-specific error classification.
- Invocation persistence and trace/event emission.

When it executes:

- During live model integration tests.
- During PM, architecture, sprint planning, engineering lead, team lead, worker, review, and audit model calls.
- During worker execution and team-lead decomposition.

What it does:

- Sends a prompt to a model provider.
- Returns raw provider output in a standard response shape.
- Classifies transport, timeout, refusal, invalid-output, and provider errors.
- Records invocation metadata for monitoring and debugging.

May call:

- Subprocess/runtime helpers.
- Monitoring and invocation storage.
- Model error classification.

Must not contain:

- Graph edge decisions.
- Task state transitions.
- Tool permission policy.
- Prompt business policy beyond provider formatting.

Refactor direction:

- Keep all LLM runtime details behind the client interface.
- Keep provider calls traceable and timeout-bounded.
- Do not let graph or worker modules spawn model subprocesses directly.

## Tools

Primary modules:

- `asec/tools/`
- `asec/tools/executor.py`
- `asec/tools/tool_requests.py`
- `asec/tools/tool_runner.py`
- `asec/tools/execution.py`
- `asec/tools/adapters/`
- `asec/tools/views.py`
- `asec/tools/telemetry.py`
- `asec/tools/permissions.py`
- `asec/tools/locks.py`

What sits here:

- Tool schema definitions.
- Tool registry.
- Tool request/result records.
- Permission and scope checks.
- Lock acquisition/release.
- Supervised tool execution.

When it executes:

- During the Phase 4 worker tool loop.
- During manual/debug tool requests.
- During future graph-owned tool calls.

What it does:

- Validates that a requested tool exists.
- Validates arguments against a schema.
- Checks repository scope, owned paths, and permissions.
- Separates request lifecycle from execution lifecycle.
- Runs the tool through explicit built-in execution adapters.
- Keeps one built-in tool adapter per file for traceable execution behavior.
- Persists the tool result and trace events.
- Shapes trace and summary payloads through domain-local view helpers.
- Records runtime logs and traces through domain-local telemetry helpers.

May call:

- Domain-local tool repositories.
- Permissions and lock services.
- Filesystem/subprocess helpers for approved tools.
- Monitoring/tracing.

Must not contain:

- Worker prompt policy.
- Code intelligence internals except through explicit future code-intelligence tools.
- CLI output formatting.
- Graph-level retry decisions.

Refactor direction:

- Keep the public facade (`executor.py`), request lifecycle (`tool_requests.py`), execution lifecycle (`tool_runner.py`), dispatcher policy (`execution.py`), and concrete adapters (`adapters/`) separate.
- Keep lock and permission behavior visible in traces.
- Keep code intelligence available as tools only through explicit boundaries.

## Control And State

Primary modules:

- `asec/control/projects.py`
- `asec/control/tasks.py`
- `asec/control/states.py`
- `asec/control/approvals.py`
- `asec/control/capabilities.py`
- `asec/control/capability_reports.py`
- `asec/control/ownership.py`

When it executes:

- During project and task creation.
- During approval recording.
- During capability registration and capability-readiness checks.
- During worker-dispatch and tool-execution readiness checks.
- During owned-path checks.

What it does:

- Owns the core control-plane records that other domains operate on.
- Validates task lifecycle transitions.
- Validates whether a task is ready for worker dispatch or tool execution.
- Records capability reports for sprint plans.
- Enforces repository-relative ownership paths.

May call:

- Domain-local control repositories.
- Audit and artifact helpers.
- Code intelligence onboarding during project creation.
- Quality benchmark initialization during project creation.

Must not contain:

- Worker attempt execution.
- Graph sequencing.
- CLI presentation.
- Model-provider calls.

Refactor direction:

- Keep this package as the domain-service layer for control-plane state.

## Code Intelligence

Primary modules:

- `asec/code_intelligence/`

Current subareas:

- `detector.py`: language and repository feature detection.
- `codebase_map.py`: public code map lifecycle facade and map records.
- `codebase_embeddings.py`: code-file embedding generation, artifact storage, and listing.
- `codebase_scanning.py`: scanner support for inventory, path rules, file hashes, test/generated classification, and dependency-target resolution.
- `codebase_symbols.py`: symbol persistence and lazy model-generated symbol descriptions.
- `codebase_views.py`: public row-to-dictionary view shaping for code-intelligence records.
- `context_assembly.py`: task context bundle assembly.
- `context_ranking.py`: deterministic path and symbol ranking for assembled context.
- `embeddings.py`: deterministic and optional external embedding provider interface.
- `ctags.py`, `lsp.py`, `symbol_providers.py`: optional symbol providers.
- `adapters/`: language-specific adapters.

When it executes:

- During project creation or onboarding scan.
- During server tick when maps are stale or missing.
- Before worker execution when a task needs a context bundle.
- During code-audit and review workflows when code facts are needed.

What it does:

- Builds an inspectable map of files, symbols, and dependencies.
- Ranks relevant context for tasks.
- Persists context bundles and code intelligence records.
- Detects stale maps after edits.

May call:

- Domain-local code-intelligence repositories.
- Optional providers such as ctags, LSP, or embedding providers.
- Monitoring/tracing.

Must not contain:

- Worker retry sequencing.
- General task lifecycle transitions.
- Tool permission policy outside code-intelligence tool adapters.
- Model-generated claims that cannot be traced to source references.

Refactor direction:

- Separate provider extraction, index storage, and context assembly more clearly.
- Make code intelligence usage traceable when it influences worker context.
- Keep optional providers optional and configured, never implicit hard dependencies.

## Planning And Requirements

Primary modules:

- `asec/planning/pm.py`
- `asec/planning/requirements.py`
- `asec/planning/requirements_history.py`
- `asec/planning/architecture.py`
- `asec/planning/architecture_reviews.py`
- `asec/planning/architecture_versions.py`
- `asec/planning/sprint_planning.py`
- `asec/planning/sprint_plans.py`
- `asec/planning/sprint_tasks.py`
- `asec/planning/task_packaging.py`
- `asec/planning/team_boundaries.py`
- `asec/planning/team_plans.py`
- `asec/planning/team_plan_ledger.py`
- `asec/planning/team_plan_modeling.py`
- `asec/planning/team_plan_specs.py`
- `asec/planning/team_plan_views.py`

When it executes:

- During project/goal intake.
- During PM interview and requirements approval.
- During architecture proposal/review.
- During sprint planning.
- During task candidate packaging and promotion.
- During team package creation.

What it does:

- Converts goals into structured requirements.
- Preserves requirements history.
- Produces architecture and architecture versions.
- Produces sprint plans and task candidates.
- Packages related work into coherent execution units.
- Separates engineering-team planning prompt/parsing from team-plan lifecycle updates.
- Keeps engineering-team coordination ledgers and public row views in focused helpers.
- Keeps traceability from goal to task.

May call:

- Model clients for PM/architecture/sprint planning prompts.
- Domain-local planning repositories.
- Code intelligence for planning facts when needed.
- Review/quality gates for approval readiness.

Must not contain:

- Worker execution loops.
- Tool runtime details.
- Database adapter differences.
- Hidden server-tick sequencing.

Refactor direction:

- Keep planning-specific modules under `asec/planning/`.
- Consider subpackages such as `planning/requirements`, `planning/architecture`, and `planning/sprints` only if the flat package becomes unclear again.
- Keep task packaging separate from worker execution.

## Worker Runtime

Primary modules:

- `asec/worker/worker_dispatcher.py`
- `asec/worker/dispatch_selection.py`
- `asec/worker/sprint_worker_runs.py`
- `asec/worker/dispatch_execution.py`
- `asec/worker/dispatch_results.py`
- `asec/worker/dispatch_locks.py`
- `asec/worker/dispatch_team_tasks.py`
- `asec/worker/dispatch_team_selection.py`
- `asec/worker/dispatch_team_recovery.py`
- `asec/worker/dispatch_team_results.py`
- `asec/worker/worker_execution.py`
- `asec/worker/worker_execution_payloads.py`
- `asec/worker/worker_execution_storage.py`
- `asec/worker/model_calls.py`
- `asec/worker/workspace_snapshots.py`
- `asec/worker/tool_loop.py`
- `asec/worker/prompting.py`
- `asec/worker/result_reporting.py`
- `asec/worker/tool_contracts.py`
- `asec/worker/execution_results.py`
- `asec/worker/worker_subloops.py`
- `asec/worker/subloop_lifecycle.py`
- `asec/worker/subloop_execution.py`
- `asec/worker/subloop_views.py`
- `asec/worker/subloop_attempts.py`
- `asec/worker/subloop_local_review.py`
- `asec/worker/subloop_retry.py`
- `asec/worker/subloop_escalation.py`
- `asec/worker/subloop_path_expansion_reviews.py`
- `asec/worker/subloop_results.py`
- `asec/worker/subloop_reviews.py`
- `asec/worker/worker_teams.py`
- `asec/worker/team_views.py`
- `asec/worker/team_validation.py`
- `asec/worker/team_task_plans.py`
- `asec/worker/team_results.py`
- `asec/worker/team_specs.py`
- `asec/worker/team_decomposition.py`
- `asec/worker/team_decomposition_prompts.py`
- `asec/worker/team_decomposition_parser.py`
- `asec/worker/workers.py`
- `asec/worker/worker_views.py`
- `asec/worker/worker_reviews.py`
- `asec/worker/worker_followups.py`
- `asec/worker/worker_blockers.py`
- `asec/worker/path_expansions.py`
- `asec/worker/git_worktrees.py`

When it executes:

- After the main graph has ready work and worker dispatch is enabled.
- Inside the worker-team subgraph.
- During worker attempts, local review, retry, blocker handling, and path expansion.

What it does:

- Selects executable work.
- Separates candidate selection, sprint-worker-run records, and branch execution behind dispatcher helper modules.
- Separates worker-team package selection, resumable subloop recovery, and terminal result handling behind dispatch-team helper modules.
- Creates worker-team records and team task slices.
- Separates worker-team row views, task-spec validation, internal task plans, result aggregation, and blocker consolidation behind team helper modules.
- Runs worker attempts through model clients.
- Records worker model invocation traces through worker-local model call helpers.
- Enforces the tool loop for code changes.
- Runs model-reported tool requests through worker-local tool-loop helpers.
- Tracks workspace changes through worker-local snapshot helpers.
- Feeds local review feedback into retries.
- Builds retry plans, local path-expansion review outcomes, and terminal escalation payloads through subloop helper modules.
- Packages worker results, blockers, changed files, and test evidence.
- Requests or grants path expansion when justified.

May call:

- Graph subgraphs.
- Model clients.
- Tools.
- Code intelligence context bundles.
- Domain-local worker repositories.
- Review/quality services for local review.
- Monitoring/tracing.

Must not contain:

- Main server tick sequencing.
- SQL constants.
- CLI presentation.
- Global merge decisions that bypass review gates.

Refactor direction:

- Split dispatch selection, team planning, subloop execution, result aggregation, blocker handling, and path expansion into clear modules.
- Keep retry behavior inside worker-team subgraphs.
- Avoid mutating top-level task state from internal team loops except through explicit graph or review edges.

## Review And Quality

Primary modules:

- `asec/review/engineering_lead.py`
- `asec/review/triage_policy.py`
- `asec/review/related_work.py`
- `asec/review/code_audits.py`
- `asec/review/merge_readiness.py`
- `asec/review/failure_triage.py`
- `asec/review/failures.py`
- `asec/review/reconciliation.py`
- `asec/review/post_merge.py`
- `asec/review/quality_benchmarks.py`
- `asec/review/reviews.py`

When it executes:

- During local worker-team review.
- During top-level review of completed work.
- During failure triage.
- During merge readiness checks.
- During post-merge validation.
- During scheduled or triggered code audits and benchmark collection.

What it does:

- Reviews worker output.
- Applies pure worker-result triage rules before graph or operator gates act on the result.
- Builds bounded related-work context for worker-result triage.
- Audits maintainability and implementation quality.
- Classifies failures and blockers.
- Produces remediation or reconciliation proposals.
- Decides merge readiness.
- Records quality benchmarks.

May call:

- Code intelligence.
- Domain-local review repositories.
- Model clients for engineering-lead/audit/review prompts.
- Monitoring/tracing.
- Tool result records and worker result packages.

Must not contain:

- Worker attempt execution.
- Tool implementation.
- Hidden graph sequencing.
- Direct model subprocess execution.

Refactor direction:

- Keep engineering lead responsibilities explicit: audit, review, triage, benchmark, and task refinement are related but should not remain one unclear blob.
- Move code-audit scheduling into graph/review flow rather than ad hoc triggers.

## Monitoring And Traceability

Primary modules:

- `asec/tracing/`
- `asec/monitoring/runtime_logs.py`
- `asec/monitoring/audit.py`
- `asec/monitoring/events.py`
- `asec/monitoring/artifacts.py`

When it executes:

- Across graph runs.
- Around model calls.
- Around tool requests and executions.
- Around lock acquisition/release.
- Around gates, reviews, audits, and operator decisions.
- During interface inspection.

What it does:

- Creates trace context.
- Records structured trace events.
- Records runtime logs.
- Stores large payloads as artifacts.
- Makes execution inspectable after the fact.

May call:

- Domain-local monitoring repositories.
- Optional future broker/log sinks.

Must not contain:

- Domain decision logic.
- SQL outside repository boundaries after migration.
- Retry policy.
- Prompt policy.

Refactor direction:

- Unify trace, runtime log, model invocation, tool trace, and artifact lookup paths.
- Add event coverage for lock, model, tool, graph, and control-transfer actions.

## Interfaces

Primary modules:

- `asec/interfaces/cli/`
- `asec/cli.py`
- `asec/__main__.py`

When it executes:

- When a user runs `asec ...`.
- When tests exercise CLI registration or output.
- Later, when API/UI interfaces call the same app/domain services.

What it does:

- Parses command arguments.
- Performs interface-local validation.
- Calls app context, graph entrypoints, or domain functions.
- Formats output for humans or JSON consumers.

May call:

- Application runtime.
- Graph entrypoints.
- Domain services.
- Inspection repositories.

Must not contain:

- Direct orchestration loops.
- Embedded SQL.
- Model-provider details.
- Tool implementation.
- Business sequencing that should be a graph edge.

Refactor direction:

- Keep a small public CLI surface.
- Move detailed operations behind debug/admin namespaces over time.
- Keep command handlers thin enough that API/UI can reuse the same service layer.

## Model-Facing Test Support

Primary modules:

- `tests/model_calls/`
- `tests/prompt_contracts/checks.py`
- `tests/model_calls/fixtures/` fixtures and runs

When it executes:

- During static prompt contract checks.
- During replay response tests over saved outputs.
- During dry-run model-call tests with fake model clients.
- During optional live model integration tests.
- During invocation persistence tests for model-call outputs.

What it does:

- Loads model-call input fixtures.
- Checks saved response records against known inputs.
- Runs mocked or live model-call test paths.
- Scores model outputs against structured expectations.
- Records test model invocations and model error classifications.
- Keeps prompt validation in development/test workflows instead of production prompt registry records.

May call:

- Model clients.
- Prompt files.
- Storage for invocation records.
- Scoring helpers.

Must not contain:

- Production graph sequencing.
- Worker execution state mutations.
- Production decisions based on test-only scoring.

Refactor direction:

- Keep model-facing test runners grouped by role/capability.
- Keep model-call execution under pytest, not under product CLI commands.
- Avoid leaking test-only dry-run behavior into production model clients.
- Keep runtime code independent from `tests/model_calls/` test support.

## Root Module Rule

The current package root still contains many modules because the project grew from an MVP. New root modules should be avoided unless they are:

1. Thin compatibility wrappers.
2. Cross-domain primitives with very small scope.
3. Existing focused domain modules waiting for later package relocation.

When a root module becomes large or unclear, the refactor pass should first classify it into one domain, then split it by responsibility inside that domain.

## Import Direction Rules

Preferred direction:

```text
interfaces -> app/graph/domain services -> repositories/clients/tools/code intelligence -> monitoring
```

Allowed:

- Graph nodes call domain services.
- Domain services call repositories.
- Domain services call model clients through the model-client interface.
- Worker runtime calls tools through the tool registry/executor.
- Review and planning domains read code intelligence facts.
- Monitoring can be called by any runtime path.

Avoid:

- Repositories importing graph, interfaces, or model clients.
- Model clients importing graph or worker runtime.
- Interfaces importing SQL modules directly.
- Tools importing worker prompt logic.
- Code intelligence mutating task state directly.
- Domain services relying on CLI argparse namespaces.

## Refactor Checklist

For every moved or split file:

1. Name the domain that owns it.
2. Write or update the domain doc if ownership is unclear.
3. State when the code executes.
4. State what it may call.
5. Remove or justify single-use helper functions in the touched area.
6. Keep public imports stable only when compatibility is still needed.
7. Add or update tests before deleting compatibility paths.
