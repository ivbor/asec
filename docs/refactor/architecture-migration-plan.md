# Architecture Migration Plan

This plan turns `docs/refactor/architecture-migration.md` into ordered implementation passes.

The migration should stay incremental: one domain or layer at a time, with import cleanup, docs, focused tests, full tests, and coverage after each pass.

## Guardrails

1. Do not move multiple unrelated domains in one pass.
2. Do not introduce compatibility wrappers without a removal target.
3. Do not split a file only by size; split by domain responsibility or layer responsibility.
4. Do not move SQL away from storage until the owning module repository/table gateway is ready.
5. Keep graph nodes explicit and small.
6. Prefer tests that exercise existing behavior before and after structural moves.

## Stage 1: Finish Package-Root Reduction

Goal: make the package root mostly entrypoints and shared runtime contracts.

Move or retire:

- `app.py`
- `config.py`
- `constants.py`
- `models.py`

Target shape:

```text
asec/runtime/
  app.py
  config.py
  constants.py

asec/graph/
  main/
  subgraphs/
  runner.py
```

Acceptance criteria:

- No package-root architecture implementation files remain.
- Package root keeps only `__init__.py`, `__main__.py`, and current public entrypoints.
- `asec/README.md` reflects the real tree.
- Full test suite passes.

## Stage 2: Runtime Module

Goal: make runtime setup interface-neutral.

Status: implemented. Runtime setup now lives under `asec/runtime/`; the unused `workflows/` wrapper package was removed. Server-tick execution is owned by `asec.graph.main`. The package-root model aggregator was removed; create/update models now live in domain-local `models.py` modules.

Create:

```text
asec/runtime/
  README.md
  app.py
  config.py
  constants.py
  module.py
```

Responsibilities:

- config construction
- runtime directory setup
- database backend selection inputs
- application context
- shared constants only when they truly cross domains

Acceptance criteria:

- Runtime callers import runtime context instead of root `app/config`.
- Domain modules import runtime config through `asec.runtime.config`.
- Constants are reviewed: domain-specific constants move later with their domain layer.

## Stage 3: Domain Layering

Goal: reshape grouped domains into service/repository/provider/table-gateway layers.

Suggested order:

1. `control/`
2. `planning/`
3. `review/`
4. `worker/`
5. `tools/`
6. `model_clients/`
7. `code_intelligence/`
8. `monitoring/`

For each domain, introduce only the layers that are justified:

```text
module.py
service.py
repository.py
orm.py
models.py
providers/
interfaces/
```

Acceptance criteria for each domain:

- README names the layer files and execution path.
- Graph and interface callers use service/module entrypoints where practical.
- Persistence operations sit behind repository/table-gateway boundaries.
- Provider adapters are replaceable behind small contracts.
- No circular imports.

## Stage 4: Persistence Ownership

Goal: move from global SQL/repository buckets to domain-local persistence where useful.

Keep in `asec/storage/`:

- database adapters
- migrations
- base schema initialization until module-discovered migrations are designed
- shared backend compatibility helpers

Move gradually into domains:

- domain-specific row mapping
- domain-specific table gateways
- domain-specific persistence methods
- domain-specific query text

Acceptance criteria:

- Domain services do not embed SQL.
- Domain repositories/table gateways own domain persistence.
- Storage remains backend infrastructure, not a dumping ground for all queries forever.

## Stage 5: Graph And Workflow Consolidation

Goal: make execution flow traceable through graph and subgraph packages.

Move or retire:

- root server-tick implementation module. Done.

Status: partially implemented. Main tick execution now lives in `asec/graph/main/tick.py`, graph-main result types live in `asec/graph/main/results.py`, worker-review tick behavior lives in `asec/graph/main/review_actions.py`, and the old package-root server-tick implementation module has been removed.

Target:

```text
asec/graph/
  main/
  subgraphs/
  runner.py
  module.py
```

Acceptance criteria:

- Main execution path is visible as graph nodes and edges. Done for current server tick.
- Worker-team loops stay inside worker-team subgraphs.
- Orchestrator compatibility wrappers are removed.
- Trace events cover graph start, node start, node finish, edge handoff, subgraph start, and subgraph finish.

## Stage 6: Compatibility Cleanup

Goal: remove transitional wrappers and stale docs.

Acceptance criteria:

- No obsolete import paths remain.
- No root compatibility modules remain without a reason.
- Docs match the filesystem.
- Full test suite and coverage pass.

## Per-Pass Verification

Every migration pass must verify at the smallest useful scope first, then widen verification when the change crosses boundaries.

Required verification:

1. Run focused tests for the changed domain.
   - Examples: `tests/worker`, `tests/graph`, `tests/model_calls`, `tests/storage`.
   - If the pass only changes docs or test layout, run the closest documentation/layout tests plus the affected test domain.
2. Run full coverage when the change crosses domain boundaries.
   - Required for import moves, shared storage changes, graph/control-flow changes, test harness moves, model-client changes, and any change touching more than one runtime domain.
   - Use `--cov=asec` so prompt text does not dilute executable-code coverage.
3. Report coverage from the full run whenever full coverage was run.
4. Report what was implemented.
5. Report what was not implemented or intentionally deferred.
6. If verification cannot be run, report the exact command that failed or was skipped and why.

Every migration pass should report:

1. What moved or changed.
2. What imports were updated.
3. What docs were updated.
4. Focused tests run.
5. Full tests/coverage run, if required.
6. Coverage result, if measured.
7. What was implemented.
8. What remains unimplemented.

## Immediate Next Passes

Current dogfood and refactor findings:

1. Worker-generated code still needs stronger maintainability and readability pressure. The current prompts and review flow can produce working changes that are too small, too mechanical, or insufficiently shaped for long-term comprehension.
2. Worker and team-lead prompts should explicitly prefer readable structure, clear module boundaries, direct naming, bounded helper extraction, and removal of unhelpful single-use abstractions.
3. Parallel worker execution currently uses thread-based dispatch. That was adequate for subprocess-backed model/tool execution, but the system now needs an async execution path so worker teams, model calls, tool runs, locks, and trace events can be coordinated without making the control loop harder to reason about.
4. The latest fresh dogfood pass proved the PM-to-worker path can run from a clean project, but it also exposed a result-reporting gap: final synthesis can claim detailed findings in model output while persisted worker artifacts retain only compact notes.
5. The latest dogfood proposals were bounded and useful, especially around domain-layout tests, model-call taxonomy enforcement, model-call helper deduplication, output-check helper consolidation, invocation failure classification, and skipped-live-test clarity.
6. Architecture drift review and benchmarking remain important, but they should not be implemented immediately. They need real workflow evidence from at least 2-5 satisfactory dogfood iterations with completed code changes, local review, retries, and final acceptance.

Immediate priorities:

1. Update worker, team-lead, and engineering-lead prompts for maintainability and readability.
   - Require changes to leave code easier to navigate than before.
   - Require workers to explain file/module placement when creating or moving code.
   - Require workers to prefer cohesive modules over scattered helpers.
   - Require workers and reviewers to flag low-value single-use functions, vague names, excessive option surfaces, mixed responsibilities, and hard-to-trace execution flow.
   - Keep the prompt focused on actionable code quality, not version or phase labels.
2. Fix worker result persistence/reporting.
   - Preserve structured execution notes, findings, proposed follow-up tasks, and deferred themes when the model output contains them.
   - Ensure CLI/server inspection shows enough detail for the operator to decide whether to accept, request changes, or promote follow-up tasks.
   - Add regression tests using the dogfood-shaped result where synthesis details must not be dropped.
3. Restore the original PM interview subgraph from `plan.md`.
   - Runtime target:
     ```text
     ask_client_questions
       -> receive_client_answer
       -> update_requirements
       -> requirements_completeness_check
            incomplete -> ask_client_questions
            complete -> summarize_requirements
     ```
   - Reuse existing planning services: `ask_next_questions`, `create_interview_turn`, `answer_interview_turn`, `update_requirements`, `check_completeness`, and `summarize_requirements`.
   - Add graph-owned PM subgraph files under `asec/graph/subgraphs/pm_interview/`.
   - Add main-graph nodes/edges so server tick can:
     - create PM questions when requirements are incomplete and no unanswered PM turn is pending
     - report a blocked action when unanswered client/operator questions are waiting
     - summarize complete requirements
     - wait for operator approval before architecture
     - proceed only after requirements are approved
   - Keep the CLI as an interface for answering PM turns; do not make CLI command handlers own graph sequencing.
   - Add tests for incomplete -> ask, unanswered -> wait, answered -> update/check, complete -> summarize, and approved -> next graph step.
   - First restoration slice completed:
     - added graph-owned PM interview subgraph under `asec/graph/subgraphs/pm_interview/`
     - added a main-graph PM interview node before code-map scanning
     - added idempotent PM question creation, unanswered-turn waiting, complete-requirements summary handling, approval wait reporting, and approved pass-through
     - kept existing direct task queues moving so low-level task tests and operator-created tasks are not blocked by unfinished PM provenance rules
4. Restore backward clarification from later nodes to PM when requirements are unclear.
   - Source of truth: `plan.md` failure triage includes `ask_client_or_request_integration` and category `unclear_requirements`.
   - Architecture council and sprint planning are also planned subgraphs, not free-floating services:
     - `ARCHITECTURE_COUNCIL_SUBGRAPH`: PM context -> engineering lead -> architect -> PM constraints -> debate -> ADR -> approval gate.
     - `SPRINT_PLANNING_SUBGRAPH`: goal/architecture/previous sprint review -> engineering lead candidate tasks -> PM scope review -> capacity/owners/capabilities -> approval gate.
   - No hard global requirements gate is needed. Existing explicitly created task queues may continue through their normal graph path.
   - PM-related errors must always lead back to the PM loop.
   - Backward escalation path is worker -> worker-team lead -> engineering lead -> PM/client:
     - worker reports a structured `blocker_report`
     - team lead/local review keeps the worker from contacting the client directly and asks for precise missing context
     - engineering lead decides whether the blocker is truly product/requirements ambiguity
     - only engineering lead creates the PM/client clarification turn
   - Add a persisted clarification request shape tied to project/task/failure evidence by reusing `pm_interview_turns`; source should identify the engineering-lead escalation and originating worker run.
   - Shared PM clarification creation now lives in planning so worker, architecture-council, and sprint-planning nodes can create idempotent PM turns without duplicating interview-turn logic.
   - Route only product/requirements ambiguity back to PM:
     - missing user intent
     - unclear acceptance criteria
     - conflicting workflows
     - unclear data semantics
     - unclear integration expectations
     - non-functional requirements that affect architecture or task scope
   - Do not route tool failures, ownership expansion, missing dependencies, test failures, implementation errors, or maintainability findings to PM.
   - When a clarification answer changes approved requirements, reuse existing approval invalidation so downstream architecture/sprint artifacts become stale.
   - Add failure-triage tests for `unclear_requirements -> PM clarification turn`, and negative tests proving tool/test/ownership failures do not create PM clarification turns.
   - Completed worker path:
     - worker/team blocker with `blocker_type=unclear_requirements` is reviewed by team lead
     - engineering lead creates/reuses a PM clarification turn
     - the next PM tick waits for the client/operator answer
   - Completed architecture-council slice:
     - `pm_constraints_review` creates/reuses PM clarification turns when architecture review state contains explicit `architecture_questions_for_pm`
     - the architecture council subgraph stops before debate while waiting for PM/client clarification
   - Completed sprint-planning slice:
     - `pm_reviews_scope` creates/reuses PM clarification turns when sprint planning state contains explicit `sprint_questions_for_pm`
     - the sprint planning subgraph stops before capacity estimation while waiting for PM/client clarification
   - Completed main-runtime integration slice:
     - main tick now runs a planning-subgraphs node after PM interview and before code-map scanning
     - approved requirements with no approved architecture package enter the architecture-council subgraph
     - approved architecture with at least one architecture revision and no approved sprint plan enters the sprint-planning subgraph
     - runtime actions include visited nodes, selected edges, final node, final status, and `implementation_state=skeleton_handoff`
   - Completed architecture generation slice:
     - architecture council can call software-architect and engineering-lead model clients when planning clients are provided
     - software-architect output is parsed and persisted as a draft architecture package, ADRs, and team boundaries
     - engineering-lead output is parsed and persisted as an architecture review
     - model invocation records are stored for both architecture runtime calls
     - existing draft architecture packages prevent duplicate generation on later ticks while waiting for review or human approval
   - Completed operator architecture approval slice:
     - planning now has an idempotent approval flow that approves a package and creates/reuses the architecture package revision needed for sprint planning
     - CLI exposes `debug architecture package approve-for-sprint` for the operator approval handoff
     - repeated approval handoffs reuse the existing revision instead of creating duplicates
   - Completed sprint generation slice:
     - sprint-planning subgraph can call the sprint-planner model client when provided
     - sprint-planner output is parsed and persisted as a draft sprint plan and draft sprint task candidates
     - capability reports are computed from persisted task candidates instead of trusting model-provided capability status
     - model invocation records are stored for sprint-planning runtime calls
     - existing sprint plans prevent duplicate generation on later ticks while waiting for review, approval, or promotion
   - Completed operator sprint approval slice:
     - planning now has an idempotent approval flow that approves a sprint plan and promotes its task candidates
     - CLI exposes `debug sprint plan approve-for-execution` for the operator approval/promotion handoff
     - repeated approval handoffs reuse already promoted task IDs instead of creating duplicate executable tasks
     - worker dispatch remains separate and controlled by main graph/server options
   - Completed full planning-path integration slice:
     - graph tests now cover approved requirements entering architecture generation, operator architecture approval creating/reusing a revision, sprint planning creating a draft plan, and operator sprint approval promoting candidates to planned tasks
     - server tick/run now expose `--execute-planning-models` to pass Codex CLI clients into architecture-council, engineering-lead, and sprint-planning model nodes
     - planning model execution remains explicit and separate from worker dispatch
   - Completed live full-path verification:
     - isolated live run in `/tmp/asec-live-planning-3` reached approved requirements -> architecture generation -> PM clarification -> operator architecture approval -> sprint planning -> operator sprint approval
     - live Codex invocations succeeded for `software_architect`, `engineering_lead`, and `sprint_planner`, with invocation error class `none`
     - operator sprint approval promoted five live-generated sprint task candidates into planned executable tasks
     - nested Codex calls require outer command escalation in the current sandboxed development session
     - sprint planner input now includes known project/global capabilities so live planning does not block on missing capability context when capabilities are configured
   - Completed architecture re-entry gate slice:
     - first architecture-council visit still runs normally when no architecture package exists
     - later planning ticks classify existing draft architecture state before re-entering the subgraph
     - pending PM clarification keeps architecture re-entry blocked until answers exist
     - draft packages with engineering-lead review changes require answered architecture PM clarification before model-backed re-entry review
     - dedicated architecture re-entry gate reviews answered PM clarifications and decides `rerun_architecture`, `operator_decision`, or `no_rerun`
     - architecture re-entry only creates a new draft package when the model gate explicitly requests a revision
     - approved packages are treated as complete for architecture-council re-entry
5. Strengthen immediate dogfood findings in tests.
   - Tighten `tests/test_domain_layout.py` around documented domain exceptions and stale test-domain detection.
   - Keep model-call tests under `tests/model_calls`.
   - Make dry-run, replay, invocation, and live model-call test categories explicit through folder names and assertions.
   - Add targeted tests for invocation failure classification and skipped live-model behavior.
6. Plan and implement async worker-team dispatch.
   - Keep subprocess-backed model/tool execution behind clients/adapters.
   - Introduce async orchestration around worker teams, internal worker tasks, model-call timeouts, tool-call timeouts, lock acquisition, and trace emission.
   - Preserve deterministic gates and existing storage contracts during the transition.
   - Avoid changing the graph semantics while changing the execution mechanism.
   - Migration order:
     1. Define async interfaces without changing runtime behavior:
        - `ModelClient.complete_async(request)`
        - async tool executor adapter
        - async worker-subloop runner
        - async worker-team dispatcher facade
        - sync wrappers for CLI/debug commands that still call the same service layer
        - First slice completed:
          - added `AsyncModelClient` and `complete_model_async` so async orchestration can call either async clients or existing sync fixtures
          - sync-client fallback is intentionally inline compatibility behavior for this first slice; async dispatch should prefer clients with native `complete_async`
          - added `complete_async` to dry-run and Codex CLI clients
          - added native async Codex CLI subprocess execution with model-invocation-local timeout handling
          - added async command runner support for command-backed tools
          - added async `git_status` and `test_command` adapters
          - added `execute_tool_async` as an opt-in tool execution adapter while leaving persisted tool lifecycle sync
          - added focused regression tests for async model completion, Codex timeout classification, async command execution, and scoped test-command allowlist behavior
     2. Move subprocess model calls to `asyncio.create_subprocess_exec` behind the model-client adapter.
        - The timeout belongs to the model invocation, not to the whole server tick.
        - Persist invocation start, timeout, cancellation, stderr/stdout summary, and final error classification exactly as sync calls do now.
     3. Move supervised tool execution to async adapters.
        - Keep per-tool timeouts separate from model-call timeouts.
        - Preserve repo-boundary checks before execution.
        - Preserve allowlist, owned-path, and path-expansion decisions before any write.
        - First persisted lifecycle slice completed:
          - added `run_tool_request_async` as an opt-in persisted lifecycle runner
          - async tool runs now keep the same request readiness checks, approval checks, locks, result artifacts, DB state transitions, audit events, runtime logs, and trace events as the sync lifecycle
          - command-backed tools execute through `execute_tool_async`; in-process tools still reuse the sync adapters
          - async trace metadata includes `execution_mode=async`
          - added regression tests for async persisted success and timeout/failure tool runs
          - direct async worker execution now calls this lifecycle when `enforce_tool_loop=True`
          - async subloop and dispatcher paths now call this lifecycle through branch-owned DB connections
     4. Add async worker-subloop orchestration.
        - One worker-subloop controls one worker attempt at a time.
        - Retrying within the subloop must not bounce back to the parent graph unless the blocker is escalated.
        - Local team-lead review remains the immediate feedback path.
        - First slice completed:
          - added async worker model invocation tracing helpers
          - added `execute_worker_task_async` for model-only worker execution with persisted invocation/result artifacts
          - added async worker-subloop attempt, retry, and run-until-terminal functions
          - exported async subloop functions from the worker-subloops facade
          - async subloop retry stays inside the local worker-team feedback loop
          - direct async worker execution can run the supervised tool loop through the persisted async tool lifecycle
          - async worker-subloop attempt, retry, and run-until-terminal paths can now run supervised tool loops
          - dispatcher-level async supervised tool-loop paths can now run through worker-team branch connections
          - added regression tests for async worker execution, async retry-to-success subloops, async supervised tool-loop attempts, and async supervised tool-loop local retry
     5. Add async worker-team orchestration.
        - A team lead decomposes a package into bounded internal tasks.
        - Independent internal tasks may run concurrently when owned-path locks do not conflict.
        - Dependent tasks wait for accepted predecessor evidence.
        - Completed tasks release owned-path locks after team-lead approval.
        - First slice completed:
          - added async dispatch execution helpers for selected task fanout
          - added async worker-team branch execution that mirrors the sync graph path's subloop execution and team-result recording
          - added async parallel worker-team package fanout for one broad parent task split into independent teams
          - added public `dispatch_parallel_workers_async` as an opt-in dispatcher facade
          - async dispatch keeps one DB connection per branch and records async-specific parallel trace events
          - async dispatch now supports `enforce_tool_loop=True`
          - sync dispatcher remained the default runtime path during the first async-worker-team slices
          - added regression tests for async independent worker-team branches, async supervised tool-loop dispatch, and non-overlapping async supervised tool branches
     6. Add async main-dispatch bridge.
        - The main graph still decides when worker dispatch is allowed.
        - The server tick starts or advances async dispatch jobs. The current bridge still executes the queued job inline; a later slice should move job execution behind a non-blocking scheduler.
        - Job state is persisted so crashes and restarts can resume or mark abandoned work explicitly.
        - First slice completed:
          - added `async_worker_dispatch` to main tick options and graph state validation
          - wired the `dispatch_workers` graph node to call `dispatch_parallel_workers_async` when `async_worker_dispatch=True`
          - added `enforce_tool_loop` to main tick options so sync and async graph dispatch use the same tool-loop policy
          - exposed `async_worker_dispatch` and `enforce_tool_loop` through the runtime app helpers
          - exposed server CLI flags for async worker dispatch and direct-edit opt-out from supervised tool loops
          - kept the sync dispatcher as the default main graph path
          - persisted `execution_mode=async` on async sprint-worker-run metadata
          - added integration regressions proving `run_main_tick(..., dispatch_workers=True, async_worker_dispatch=True)` reaches the async dispatcher and can run supervised tool execution
          - added the first persisted background-job slice:
            - `async_dispatch_jobs` table in canonical schema and migration `0010_async_dispatch_jobs`
            - worker-domain repository helpers and service functions for queued/running/completed/failed lifecycle
            - audit events for job queued/started/completed/failed
          - wired the main dispatch node to queue an async dispatch job, execute the next queued job through the worker-domain async job runner, and complete/fail the persisted job with the sprint worker run id
          - added integration coverage proving async main tick dispatch creates a completed job linked to its sprint worker run
          - surfaced queued/running/failed async dispatch job counters in main tick status
          - added read-only server CLI inspection with `server async-jobs`
          - added operator retry for failed async dispatch jobs through `server async-job retry`, preserving failed-job evidence and creating a new queued job from the original dispatch options
          - added operator abandon for queued/running async dispatch jobs through `server async-job abandon`, preserving evidence with an `abandoned` terminal status and required reason
          - added operator recovery for stale running async dispatch jobs through `server async-job recover`, abandoning the stale job with evidence and queueing a replacement from the original dispatch options
          - added first non-blocking scheduler service for queued async dispatch jobs:
            - schedules queued jobs with `asyncio.create_task`
            - opens a dedicated DB connection per background job
            - reports scheduled and skipped job ids without waiting for worker execution
            - keeps one-shot CLI execution out of this slice because a short-lived process would cancel pending background tasks on exit
          - added long-running server-loop integration:
            - `run_main_loop_async` keeps an event loop alive across ticks
            - `server run --background-async-worker-dispatch` queues worker dispatch during the tick and schedules queued jobs after the tick
            - background job failures are persisted on the job record and do not crash the server loop when gathered
          - added concurrent queued-job regression coverage proving two queued async dispatch jobs can be scheduled together, use separate DB connections, and complete with separate sprint worker runs
          - made long-running `server run --dispatch-workers` default to background async worker dispatch
          - added `server run --sync-worker-dispatch` as the explicit opt-out for the synchronous loop
          - kept one-shot `server tick` async dispatch explicit because it cannot keep a background scheduler alive after process exit
     7. Expand trace coverage for async control transfer.
        - Record node start/finish.
        - Record subgraph enter/exit.
        - Record worker-team task scheduled/started/finished.
        - Record model call started/finished/timed out/cancelled.
        - Record tool call started/finished/timed out/denied.
        - Record lock acquire/release/conflict.
        - Record execution control handoff sender and receiver.
        - First slice completed:
          - graph runner already records node start/finish, subgraph enter/exit, edge selection, and control yielded/received
          - async worker-team branches already record branch start/finish/failure
          - added async worker-subloop attempt start/finish/failure trace events with `execution_mode=async`
          - added regression coverage proving async retry-to-success subloops emit attempt lifecycle trace events
   - Required safeguards before enabling async by default:
     - no shared sqlite connection across concurrent tasks
     - postgres adapter parity for concurrent worker-team execution
     - bounded worker/team concurrency from config
     - per-model-call timeout and per-tool-call timeout
     - deterministic retry/continuation gates preserved
     - trace events remain ordered enough to reconstruct the flow
   - Test strategy:
     - unit tests with fake async model clients
     - unit tests with fake async tool executor
     - worker-subloop retry tests that prove retry stays inside the team subloop
     - worker-team concurrency tests with non-conflicting owned paths
     - lock-conflict tests proving conflicting writes do not run in parallel
     - sqlite integration tests for serialized local mode
     - postgres-in-container tests for concurrent mode
     - live model tests remain explicit and gated
   - Non-goals for the first async pass:
     - no web UI migration
     - no graph semantic rewrite
     - no unbounded worker spawning
     - no broker requirement until logs/tasks have a real external consumer
     - no replacement of existing sync CLI commands before async services are stable
7. Defer architecture drift review and benchmarking until the system has completed 2-5 satisfactory dogfood iterations.
   - A satisfactory iteration means the system starts from PM or approved task input, decomposes work, executes worker changes, handles local review/retry, records useful evidence, and reaches an operator-visible acceptance point without manual repair of the control flow.
   - Drift and benchmark work resumes after those iterations provide enough baseline evidence to measure meaningful behavior.
