# Case Study: ASEC

## Summary

ASEC is a local supervised control plane for an agent-based software engineering company. The project explores how to move from one-off coding-agent sessions toward a managed delivery loop: intake requirements, plan architecture, generate sprint work, dispatch bounded worker tasks, supervise tool use, review results, triage failures, and preserve traceable project state.

The core product decision was to treat autonomy as a workflow-control problem, not as a single large prompt. ASEC wraps model calls, tools, repositories, graph execution, review gates, and operator decisions in deterministic Python services backed by local storage.

At the current repository scale, the system includes roughly 461 Python source files, 55,900 lines of package code, 206 test files, and 47,100 lines of test code. The local core completion plan is finished: ASEC can now run as a single-user, self-hosted development control plane with CLI, API, MCP/A2A, GUI, task, worker, review, approval, trace, artifact, benchmark, and tool-capability loops sharing the same domain behavior.

## Problem

Modern coding agents can make useful local edits, but they usually lack the surrounding operating system that a software team relies on:

- structured project intake before implementation starts
- explicit requirements, assumptions, and acceptance criteria
- architecture records that downstream work can follow
- sprint-level decomposition and ownership boundaries
- safe tool execution with permissions, locks, and approvals
- durable records for model calls, tool requests, decisions, failures, and reviews
- merge-readiness and post-merge validation gates
- failure triage that turns blocked work into actionable follow-up

The initial product question was whether a local, supervised system could coordinate those responsibilities without pretending to be fully autonomous or production-safe. The completed core answers that question for a trusted local operator: the system can carry useful work through intake, planning, execution, evidence, review, and recovery while keeping production-hosted concerns deliberately outside the core boundary.

## Constraints

The core deliberately narrowed the scope:

- Run locally first.
- Use SQLite by default, with an explicit PostgreSQL path for dev infrastructure.
- Keep the human operator in control of approval gates and risky actions.
- Support live model calls through a client adapter, but keep dry-run and replay tests available.
- Use deterministic validation wherever possible before relying on model judgment.
- Dogfood on the ASEC repository before using external app builds as benchmarks.
- Avoid unsupervised production deployment.
- Postpone paid-product concerns such as internet-facing operation, production identity, organizations, multi-user tenancy, billing, and hosted data-retention workflows.

These constraints kept the project focused on supervised coordination instead of prematurely building a distributed platform.

## Approach

ASEC is organized around domain boundaries rather than one monolithic orchestrator. The main runtime flow is:

1. An interface receives user or server intent.
2. The runtime builds application context: config, database, clients, registries, and tracing.
3. A graph entrypoint advances the main graph or a subgraph.
4. Graph nodes call domain services.
5. Domain services call repositories, model clients, tool execution, code intelligence, worker runtime, planning, and review modules.
6. Monitoring records traces, audit events, artifacts, runtime logs, tool results, and model invocations.

This separation makes the execution path inspectable. Graphs own sequencing, domain services own decisions, repositories own persistence, model clients own provider calls, and interfaces own presentation.

## Architecture

The implementation is split into focused package domains:

| Domain | Responsibility |
| --- | --- |
| `runtime` | process startup, config, dependency wiring, app context |
| `graph` | main graph, subgraphs, node execution, edge tracing |
| `control` | projects, tasks, approvals, capabilities, ownership, state gates |
| `planning` | PM intake, requirements, architecture, sprint plans, task packaging |
| `worker` | worker dispatch, attempts, worker teams, subloops, worktree isolation |
| `tools` | tool schemas, permission checks, locks, execution, result records |
| `review` | engineering-lead review, code audits, merge readiness, failure triage, reconciliation, post-merge validation |
| `code_intelligence` | code maps, symbols, embeddings, context assembly, stale-path refresh |
| `model_clients` | live and dry-run model adapters, invocation records, error classification |
| `storage` | SQLite/PostgreSQL setup, migrations, database adapters |
| `monitoring` and `tracing` | audit events, artifacts, runtime logs, trace context |
| `interfaces` | CLI, API, GUI, MCP, and A2A interaction surfaces |

The current main graph advances local server ticks and run jobs. Subgraphs model PM interviews, architecture council work, sprint planning, and worker-team execution. This makes long-running software delivery work resumable and auditable instead of hidden inside a single agent transcript.

## Key Design Decisions

### Supervised Tool Lifecycle

Tool calls are not executed directly by a model. They pass through a lifecycle:

1. create a structured tool request
2. validate the schema
3. classify permission requirements
4. check path ownership and task scope
5. acquire locks for write-sensitive operations
6. require approval when policy demands it
7. execute the tool adapter
8. persist the result, artifact, trace, and audit record

This keeps file edits, test commands, reads, and code-intelligence queries inside a reviewable boundary.

### Planning Before Dispatch

The project models delivery as a sequence of gates:

1. PM interview
2. requirements completeness check
3. architecture council
4. team design
5. sprint planning
6. capability gate
7. worker dispatch
8. engineering-lead review
9. failure triage or merge readiness
10. post-merge validation

The goal is to reject ambiguous or unsafe work early. Worker tasks are supposed to be bounded by intent, files, allowed commands, dependencies, and expected evidence.

### Deterministic Checks Around Model Calls

ASEC uses models for planning, review, worker execution, and triage, but surrounds them with deterministic contracts:

- prompt contract tests
- replay response tests
- dry-run model-call tests
- live model-call tests behind explicit gates
- output-shape validators
- invocation persistence checks
- error classification for model-client failures

This makes model behavior testable as part of the ordinary pytest suite instead of treating it as a separate manual process.

### Code Intelligence As Context Control

The project includes code maps, symbol extraction, optional ctags or LSP providers, embeddings, dependency edges, context ranking, and source-hashed symbol descriptions. Changed paths can be marked stale after edits so only impacted summaries and maps need refresh.

This supports the larger product thesis: agentic development becomes more practical when workers receive compact, task-scoped context instead of entire repositories.

## Implementation

The completed local core is a Python package with a CLI entrypoint:

```bash
python -m asec init
python -m asec project create --name "ASEC Dogfood" --description "Build Phase 0" --repo-path .
python -m asec prompt register-seeds
python -m asec pm ask --project-id <project-id>
python -m asec server tick --project-id <project-id>
```

Local state is stored under `.asec/`. SQLite is the default backend. The Docker compose topology adds a dev container, Redis, PostgreSQL, and a logging sidecar, but the repository keeps local execution available without requiring the full stack.

The Codex CLI adapter supports live worker execution. Repository writes are still expected to flow through ASEC tool requests, owned-path checks, and review gates. The runtime records model invocations, tool results, worker run records, audit artifacts, runtime logs, benchmark evidence, and tool-capability decisions for later inspection.

The local operator can approach the same runtime through CLI commands, API routes, MCP/A2A adapters, and the local GUI. Those surfaces are adapters over the domain layer rather than separate implementations of the workflow.

## Verification

The test suite mirrors the package domains. It covers:

- project, task, capability, approval, and ownership behavior
- requirements, architecture, sprint planning, task scope, and packaging
- tool permission, lock, schema, and execution behavior
- worker dispatch, worker teams, subloops, task intent, and workspace snapshots
- engineering-lead review, failure triage, merge readiness, reconciliation, post-merge checks, and product validation
- graph runner and server tick integration
- CLI, API, MCP, A2A, and GUI adapter behavior
- storage migrations and repository behavior
- model-client invocation persistence and model-call output checks
- prompt contracts and replay fixtures
- gate markers that keep fast, core, product, GUI, provider, and backend suites understandable

The main local verification command is:

```bash
.venv/bin/python -m pytest
```

PostgreSQL verification is available inside the dev container:

```bash
docker compose exec -T asec python -m pytest --asec-db-backend=postgres
```

## Outcome

ASEC has progressed from a conceptual `plan.md` graph into a completed local supervised runtime. It can represent projects and tasks, refine requirements, generate planning artifacts, gate capabilities, supervise tool execution, dispatch worker runs, perform engineering-lead review, classify failures, propose follow-up work, evaluate merge readiness, preserve runtime evidence, expose inspection/control surfaces, run benchmark reports, and manage minimal tool-capability/plugin lifecycles.

The most important outcome is not raw autonomy. It is that the repository now contains the operational scaffolding around autonomy: state, gates, ownership, persistence, review, evidence, interface parity, and explicit recovery paths.

## Lessons

1. Deterministic gates are the foundation. Model calls are more useful when surrounded by schema validation, state transitions, test evidence, and explicit approval records.
2. Agent work needs domain boundaries. Planning, worker execution, tools, review, storage, and interfaces have different responsibilities and should not collapse into one orchestration file.
3. Local-first storage keeps iteration fast. SQLite allows the MVP to run without infrastructure, while PostgreSQL support keeps the path open for more durable deployments.
4. Prompt behavior belongs in tests. Prompt markers, replay outputs, dry-run calls, and live gated tests make model-facing behavior reviewable.
5. Failure handling is a product feature. Blockers, retries, request-changes reviews, follow-up tasks, and reconciliation are core runtime concepts rather than exceptions.

## Current Limitations

ASEC is still a supervised local system, not a hosted product:

- worker execution remains bounded and operator-mediated
- distributed execution and multi-host locking are not in scope
- production authentication, authorization, tenancy, billing, and internet-facing hardening are intentionally postponed
- hosted operations, data-retention workflows, organization controls, and provider billing governance remain future paid-product concerns
- complex external app builds are treated as benchmark and validation scenarios, not as a reason to weaken the local trusted-operator boundary

## Next Steps

The natural next phase is V3 productization beyond the completed local core:

- decide whether ASEC should become a paid hosted or multi-user product
- design production identity, authorization, tenancy, internet-facing API/UI posture, and operational data policies before exposing remote surfaces
- continue improving performance, code-intelligence freshness, architecture drift detection, and operator ergonomics inside the local product
- expand benchmark scenarios to measure useful work, review quality, recovery behavior, and cost
- keep postponed hosted-product work documented separately so it does not blur the local single-user architecture

ASEC's direction remains pragmatic: the supervised software-delivery control plane exists first, and autonomy should increase only where the surrounding evidence, review, and recovery mechanisms can support it.
