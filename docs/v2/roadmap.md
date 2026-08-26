# V2 Roadmap

## Roadmap Principles

1. Preserve the working MVP instead of rewriting it.
2. Move speed and autonomy improvements behind explicit subgraph boundaries.
3. Keep deterministic gates for permissions, ownership, tool schemas, test evidence, and merge readiness.
4. Let workers retry locally before escalating.
5. Measure improvements with benchmarks before optimizing further.

## V2.1 Worker Subloops

Goal: reduce top-level loop overhead by implementing the planned `TEAM_WORKER_SUBGRAPH` from `plan.md`.

Status: extended. The first foundation slice adds persisted worker subloop and attempt records plus CLI inspection/control. The second slice adds executable single-attempt subloops. The third slice adds deterministic local engineering-lead review for attempts. The fourth slice adds explicit retry execution with prior critique fed into the next attempt. The fifth slice adds a one-command local execute/review/retry loop that stops at subloop terminal state. The sixth slice adds idempotent escalation from terminal subloops back to the top-level operator gate. The seventh slice adds durable sprint-level parent records for parallel worker dispatches. The eighth slice routes selected dispatch children through retrying worker subloops. The ninth slice adds worker-team records so broad work packages can be sliced locally before worker execution. The tenth slice requires model-led team-lead decomposition with deterministic validation. The eleventh slice wires team-lead model calls into worker dispatch and server execution.

Deliverables:

1. Worker subloop record that groups multiple attempts for the same task. Implemented.
2. Attempt lifecycle records for implementation attempt, local review status, critique, and terminal attempt state. Implemented.
3. Configurable attempt limit, defaulting to 3.
4. Engineering-lead local critique inside the subloop. Implemented for explicit deterministic local attempt review.
5. Escalation only when the subloop succeeds, exhausts attempts, hits a blocker, or needs operator approval. Implemented for terminal subloop states by targeting the final reviewed worker run.
6. Tests showing a worker can fix a reviewable issue without requiring a full operator merge cycle between attempts.
7. Sprint-level grouping for parallel worker dispatch results. Implemented as `sprint_worker_runs`.
8. Parallel dispatch children execute through retrying worker subloops. Implemented.
9. Worker-team execution layer above subloops. Implemented as `worker_teams` and `worker_team_tasks`.
10. Local team-lead decomposition that scopes worker prompts to one internal task at a time. Implemented as required model-led decomposition with deterministic validation.
11. Internal team tasks avoid global operator review until the final slice. First dispatcher slice implemented by returning the parent task to `ready` when more internal work remains.
12. Model-led team-lead decomposition with model invocation audit records. Implemented without deterministic task fallback; invalid model output fails the dispatch slice.
13. CLI/server model wiring for team-lead decomposition. Implemented by creating a team-lead model client whenever worker dispatch is enabled.

## Larger Task Packaging

Goal: stop generating overly small tasks when one worker can safely handle a coherent refactor or implementation package.

Status: complete. The first slice adds prompt-level packaging policy for sprint planner and engineering lead, plus static regression tests and a dedicated task-packaging doc. The second slice adds a deterministic candidate-pair sizing policy with focused tests. The third slice adds promotion-time fallback validation for groupable or ambiguous split candidates. The fourth slice exposes candidate consolidation checks in sprint approval readiness. The fifth slice adds replay-capable sprint-planning fixtures for related versus unrelated task packaging.

Deliverables:

1. Sprint planner and engineering-lead prompt updates that prefer coherent work packages over tiny atoms. Implemented.
2. Task sizing rules using ownership paths, risk, required capabilities, and expected tests. Implemented as a non-mutating policy helper.
3. Split-task fallback only when scope, ownership, or failure evidence justifies it. Implemented at promotion time with explicit split-rationale escape hatch.
4. Consolidation checks for related candidate tasks. Implemented in sprint approval readiness.
5. Tests that distinguish related tasks from unrelated parallelizable tasks. Implemented.

## V2.3 Architecture Drift Decision

Status: undecided and not scheduled for implementation. The project should
first establish whether drift review provides value beyond ordinary code
review, code audits, requirements review, and benchmarks.

Decision input: collect at least 2-5 satisfactory dogfood iterations before
deciding. A satisfactory iteration must show the current workflow can start
from PM or approved task input, decompose work through team leads, execute
worker changes, handle local review and retry, persist useful result evidence,
and reach an operator-visible acceptance point without manual repair of the
control flow.

If the decision is to proceed, the candidate scope is:

1. Drift review records.
2. Deterministic evidence bundles from requirements, architecture, ADRs, sprint plans, worker results, code audits, merge readiness, and post-merge validation.
3. Manual and threshold-based drift triggers.
4. Discrete outcomes: `no_drift`, `minor_drift`, `needs_remediation`, `needs_adr_update`, `needs_requirements_review`, `blocked`.
5. Remediation proposal generation that remains operator-gated.
6. Replay and integration tests for lifecycle semantic drift.

If the decision is not to proceed, remove this milestone from the active V2
roadmap and retain only any useful evidence or audit capabilities.

## V2.4 Project Benchmarks

Goal: make quality and speed observable before optimizing the system further.

Status: postponed until the same 2-5 satisfactory dogfood iterations exist. Benchmark definitions need real baseline evidence from completed worker-team cycles; implementing benchmark storage and gates before that risks measuring an unstable control loop instead of useful project quality and speed.

Deliverables:

1. Initial project benchmark scaffolding.
2. Regression coverage benchmark.
3. Worker-loop speed benchmark.
4. Task overhead benchmark: model calls, tool calls, retries, elapsed time, and operator gates per completed task.
5. Codebase maintainability benchmark: large files, large functions/classes, dead code indicators, duplicate or single-use abstractions, and test coverage by touched area.
6. Benchmark history records and CLI inspection.

## V2.5 Original Graph Alignment

Goal: make the runtime orchestration match the main graph in `plan.md`.

Deliverables:

1. Sprint-level run record.
2. Parallel team worker subgraphs grouped under a sprint run.
3. Collection of task results before sprint-level engineering-lead review.
4. Failure triage that can retry, reformulate, split, substitute, remove, or ask for integration.
5. Architecture drift gate only if V2.3 is explicitly approved after its decision review.

## V2.6 Worker Team Maturity

Goal: make worker teams the default execution unit for substantial tasks while preserving explicit gates for scope, permissions, and final review.

Deliverables:

1. Internal team-task dependency handling.
2. Parallel execution of independent internal team tasks inside one worker team.
3. Team-level final result aggregation across internal worker runs.
4. CLI inspection and control for worker teams and internal team tasks.
5. Blocker consolidation inside the team before escalation to engineering lead or operator.

## V2.7 Local GUI Control Plane

Goal: provide a usable local interface over the existing application services
so an operator can understand and recover a run without direct database access
or a large collection of debug commands.

Deliverables:

1. Stabilize local API response and error contracts for graph status, tasks,
   teams, reviews, blockers, artifacts, traces, and cost statistics.
2. Add idempotent local control actions for tick, pause, resume, retry, review,
   safe acceptance, allowlist approval, and blocker recovery.
3. Add project-scoped filtering, pagination, and stable identifiers for API
   inspection views.
4. Build a local GUI on top of the API, without direct SQL, prompt, policy, or
   graph-transition logic in the interface layer.
5. Provide views for the main graph, subgraphs, task and team attempts,
   pending gates, reviews, blockers, execution traces, artifacts, diffs, and
   cost statistics.
6. Add browser-level tests for normal execution, blocked work, recovery,
   review decisions, and restart/reload behavior. Deferred until the local
   GUI/API surface stabilizes; API and render tests are the current gate.
7. Package the local API and GUI as a development/demo Docker profile.

Completion criteria: an operator can determine why work is waiting, inspect
the relevant evidence, and perform an allowed recovery action from the local
GUI; restart does not create false completion or lose durable work state; and
the GUI remains an adapter over application services.

## Out of Scope for V2

1. Fully unsupervised operation.
2. Automatic dependency installation without approval.
3. Automatic ADR or requirements rewriting.
4. Distributed worker fleet management.
5. Real broker adoption before logs or tasks have a live external consumer.
6. Remote multi-user deployment, public exposure, production authentication,
   organization isolation, and horizontally distributed execution.
