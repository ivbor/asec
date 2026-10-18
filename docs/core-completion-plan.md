# Core Completion Plan

This plan defines the finish line for the local core. The goal is a useful
single-user, self-hosted development control plane, not a hosted multi-user
product. Work that belongs to paid product operation is explicitly postponed.

## Product Boundary

The core target is a local trusted-operator system:

1. A developer installs ASEC locally.
2. A developer creates or selects a local project.
3. ASEC stores state in local SQLite by default.
4. The local control plane can run the task, worker, review, approval, trace,
   artifact, benchmark, and plugin/tool-capability loops.
5. CLI, API, MCP/A2A, and GUI surfaces are adapters over the same application
   and domain behavior.

The core target does not include a paid hosted product, internet-facing
operation, organizations, multiple users, client tenant isolation, production
identity, production authorization, or production billing.

## Explicitly Postponed Until Paid Product

The following targets are not core blockers. They should remain documented in
V3/backlog docs and should not be built incrementally into the local core unless
the project intentionally moves toward a paid hosted or multi-user product:

1. Production authentication, login, sessions, token lifecycle, credential
   rotation, revocation, and replay protection.
2. RBAC, organizations, project membership, service accounts, remote worker
   principals, and break-glass roles.
3. Internet-facing API, GUI, MCP, A2A, debug, recovery, or worker-control
   surfaces.
4. Tenant isolation for state, repositories, artifacts, workspaces, traces,
   model transcripts, logs, and secrets.
5. Throttling, quotas, abuse controls, provider billing controls, and
   organization-level resource limits.
6. Production web deployment, public OpenAPI security schemes, CSRF behavior,
   public streaming, and request-size/access-log policy.
7. Hosted push-delivery egress policy, DNS rebinding defenses, callback
   destination ownership, and remote A2A lease ownership.
8. Production data retention, deletion, export, backup, encryption, and support
   workflows.

Local development may keep simple trusted-operator controls, including local
tokens or local-only switches, but those controls must not be represented as a
production security model.

## Core Status Matrix

| Core item | Status | Current evidence | Finish criteria |
| --- | --- | --- | --- |
| Local single-user control plane | Mostly present | `asec/runtime`, `asec/control_plane`, `/control-plane/*`, server ticks and run jobs | One documented happy path can create, run, inspect, unblock, and resume local work. |
| CLI | Mostly present | `asec` public commands plus `debug` namespace | Public commands are documented, debug commands are discoverable but not product-primary, and examples use `python3` or the venv interpreter. |
| Basic local GUI | Partial | `asec/interfaces/gui/dashboard.py` | GUI shows pipeline progression, blockers, approvals, queue, evidence, logs, artifacts, benchmarks, and safe control actions. |
| SQLite storage | Present | `asec/storage/db.py`, schema, migrations | Fresh local install initializes cleanly; migrations are tested; reset/backup behavior is documented. |
| Local task/worker/review loop | Mostly present | `asec/graph/main`, `asec/worker`, `asec/review` | One representative local task can move through dispatch, worker result, review, audit/merge readiness, and blocker handling. |
| Tool approval lifecycle | Mostly present | `asec/tools`, `asec/control/approvals.py`, tool-gap capability flow | Capability approval and execution approval are visibly separate in CLI/API/GUI and tests. |
| Basic traces/artifacts/logs | Present | `asec/tracing`, `asec/monitoring`, evidence API routes | A run can be inspected from task to trace, artifact, runtime log, model invocation, and tool result. |
| Codex/Claude/model adapter interfaces | Partial | `ModelClient`, Codex CLI adapter, dry-run client | Provider-neutral config is explicit; Codex remains live; Claude has at least an interface/adapter skeleton and contract tests before being advertised. |
| Simple benchmarks | Present | `asec/benchmarking`, product fixtures, benchmark route | One public benchmark command/report gives deterministic local results without live provider requirements. |
| Self-hosted developer install | Partial | `pyproject.toml`, README, Docker compose | Fresh checkout path is documented and smoke-tested: venv, install, init, status, API health, GUI. |
| Plugin/tool SDK | Partial | ports layer, MCP tools, tool-gap/custom capability registry | Minimal custom tool lifecycle is documented and tested: propose, approve task, register, enable/disable, execute only through separate approval. |

## Refactor Track

Refactors should converge existing behavior instead of adding another layer.
Each refactor must keep public behavior stable and move tests with the code.

Status: finished for the core-completion pass. Further refactors should be
opened only when they unblock a core feature or remove fresh duplication.

Completed targets:

1. `asec/application/adapters.py`: split runtime adapters by port type.
2. `asec/interfaces/api/schemas.py`: split schemas by public surface:
   workflow, server/runtime, inspection, architecture, tool-gap, A2A/MCP.
3. `asec/worker/worker_teams.py`: split lifecycle, task planning, result
   aggregation, review handling, and view helpers.
4. `asec/graph/main/review_actions.py`: extract policy decisions from graph
   action plumbing.
5. Test-suite refactor: split overgrown interface, worker, graph, and
   integration tests into behavior-focused files with stable gate markers.

Postponed until the GUI track needs it:

1. `asec/interfaces/gui/dashboard.py`: replace or split the embedded static
   HTML/JS into maintainable local GUI assets.

Refactor acceptance:

1. Existing public CLI/API behavior remains compatible.
2. Domain behavior stays in domain/application modules, not interfaces.
3. SQL remains in repositories/storage modules.
4. Focused tests pass for the touched domain.
5. No unrelated formatting churn or broad rewrites.

## GUI And Frontend Tools Track

The local GUI should become a control room for the current pipeline:

1. Requirements.
2. Architecture.
3. Sprint planning.
4. Dispatch.
5. Worker loop.
6. Review.
7. Audit, merge readiness, reconciliation, and post-merge validation.
8. Artifacts, logs, traces, tool requests, approvals, and benchmark summaries.

The concrete GUI design, component definitions, and page structures are tracked
in `docs/v2/local-gui.md`. That document is the source of truth for colors,
type, icon usage, component responsibilities, and control-plane page layouts.

The existing pixel-perfect plans in `plans/` should be adapted as a validation
workflow for the local GUI:

1. Capture browser screenshots for desktop and mobile.
2. Check that pipeline progression renders nonblank and does not overlap.
3. Keep visual regression artifacts for major GUI states.
4. Use Figma only when a design source exists; do not block core GUI work on
   a missing external design file.

Initial integration is present through supervised frontend tools:
`frontend_plan`, `browser_automation`, and `visual_analysis`. The integration
target is not a generic dashboard tab. The current checked-in target is a
model/tool-choice harness that proves the model chooses the supervised path
before editing. A real frontend implementation task with actual reference
assets and expected GUI behavior is still needed and intentionally deferred
until the project owner provides that task.

Current frontend-tool harness:

1. `frontend_from_reference_image_tool_chain`: given mobile and desktop
   placeholder `reference_image` artifacts for the pipeline progression panel,
   the worker must request `frontend_plan` first and `visual_analysis` second.
2. The task must not request `browser_automation` until an implementation
   exists to validate.
3. The task must not request `edit_file`, `write_file`, or ad hoc image/browser
   scripts before `visual_analysis` returns build or repair guidance.

Pending real frontend task:

1. Add an actual picture-to-frontend or visual-repair task with real reference
   images, target route/state, owned GUI files, and acceptance criteria.
2. Use the current harness as the tool-choice gate for that task, then extend
   the loop to edit, run browser validation, analyze visual diffs, and repeat
   until the task-specific threshold passes.

Supporting canaries cover narrower tool choices:

1. `frontend_browser_validation_uses_tool` proves browser validation chooses
   `frontend_plan` and approval-gated `browser_automation`.
2. `frontend_visual_analysis_uses_tool` proves supplied visual evidence chooses
   `visual_analysis` directly instead of recapturing browser evidence.

Tests should verify that worker/model calls can request the tools, requests are
persisted and visible as tool requests, execution is blocked until operator
approval when approval is required, dependencies are explicit, approved browser
execution returns per-viewport quality metrics and heatmap hot regions, and
poor captures fail with actionable scoring. `browser_automation` requires a
local server and browser runtime; the tool dependency graph models container
and local-process runtimes as optional providers for the local server
dependency. Live screenshot, heatmap, and pixel-diff capture can later plug
into the same observation shape.

GUI acceptance:

1. The first screen shows current project/run/task progression, not a marketing
   page.
2. Pending blockers and recommended safe actions are visible without reading
   raw JSON.
3. Evidence links connect stages to traces, artifacts, runtime logs, model
   invocations, and tool results.
4. Browser smoke tests cover at least empty state, active pipeline, blocked
   approval, and evidence inspection.

## Test Consolidation Track

Tests are part of the core finish. The goal is not to delete coverage; it is to
make the suites understandable, faster by default, and mapped to the behavior
they protect.

### Test Categories

| Category | Purpose | Default gate |
| --- | --- | --- |
| Unit/domain | Deterministic domain behavior, policies, repositories, and helpers | Fast local |
| Contract | API schemas, CLI/API parity, prompt contracts, public adapter shapes | Fast local |
| Integration | Graph ticks, server run jobs, worker/review loops, storage interactions | Core gate |
| Product/e2e | Useful-work scenarios and benchmark fixtures | Product gate |
| Replay model-call | Saved model-like responses and parser/scorer behavior | Core gate |
| Dry-run model-call | Fake deterministic model client paths and invocation persistence | Core gate |
| Live model | Real provider calls, latency, cost, credentials, transcript records | Explicit opt-in only |
| Backend-specific | PostgreSQL and container-backed paths | Explicit opt-in or CI job |
| GUI/browser | Local GUI rendering and control-room state | Core GUI gate |

### Required Test Work

1. Update `docs/refactor/testing-taxonomy.md` with the suite categories,
   markers, and blessed commands.
2. Add or standardize pytest markers such as `unit`, `contract`,
   `integration`, `product`, `slow`, `live_model`, `postgres`, and `gui`.
3. Keep domain behavior tested in domain tests. Adapter tests should verify
   mapping, serialization, response shape, and errors only.
4. Keep replay/dry-run model tests in default gates; keep live model tests
   explicitly opt-in.
5. Reduce repeated fixture setup through builders for projects, tasks, worker
   runs, worker teams, approvals, tool requests, traces, artifacts, API
   requests, and graph tick scenarios.
6. Split tests alongside production refactors so large test files do not become
   the next architecture.
7. Keep a small canonical product gate and move stress cases to slow/nightly
   or manual suites.

### Blessed Gates

Exact commands may evolve, but the documented gates should stay stable:

1. Fast local gate: unit plus contract tests that do not call models or
   external services.
2. Core gate: fast gate plus selected integration, replay model-call, dry-run
   model-call, and SQLite migration tests.
3. Product gate: canonical useful-work and benchmark scenarios.
4. GUI gate: browser smoke tests for the local control room.
5. Provider gate: live model tests, explicit credentials, explicit execution
   flag, and compact records.
6. Backend gate: PostgreSQL/container tests, explicit Docker command.

Core is not complete until these gates are documented and the fast/core gates
are reliable enough for ordinary local development.

## Execution Sequence

1. Write and keep this plan current.
2. Stabilize fresh local install and public CLI/API smoke paths.
3. Update the testing taxonomy and introduce suite markers/gates.
4. Refactor `application/adapters.py`, `api/schemas.py`, and the first worker
   hotspot with matching test splits.
5. Build the pipeline-focused local GUI and browser smoke tests.
6. Polish tool approval and tool-gap/custom capability lifecycle across CLI,
   API, MCP, and GUI.
7. Formalize model adapter configuration and add the Claude adapter boundary
   before advertising provider support.
8. Add the public benchmark command/report.
9. Document and test the minimal plugin/tool SDK lifecycle.
10. Run the final core gate: install, init, project/task creation, tick/run,
    GUI inspection, evidence inspection, benchmark report, and tool-gap
    lifecycle.

## Done Definition

The local core is done when a developer can install ASEC, run a local task
through the supervised pipeline, inspect and unblock it through CLI/API/GUI,
see durable evidence, run a simple benchmark, and understand which tests prove
the core. Paid-product features remain postponed and documented instead of
partially mixed into the local single-user architecture.
