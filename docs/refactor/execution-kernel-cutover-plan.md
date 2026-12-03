# Execution Kernel Cutover Plan

## Decision

Replace the overlapping parent/task/team/subloop recovery model with one
authoritative execution kernel. Preserve the existing local-first storage,
tool enforcement, evidence artifacts, model-client adapters, and dispatch-job
infrastructure. Retire the runtime behaviors that let agents or later ticks
change an already-dispatched work plan.

This plan operationalizes the decision in
[`flat-operator-orchestration.md`](flat-operator-orchestration.md): the system
may plan work, dispatch immutable DAG nodes, collect evidence, validate an
aggregate outcome, and emit an escalation. It must not silently repair,
re-open, append to, or change the scope of terminal work.

## Why this cutover is necessary

### Finding 1 — Five overlapping state machines own progress

Current runtime progress is split across top-level tasks, worker teams,
internal worker-team tasks, subloops/attempts, and async dispatch jobs. Each
layer has statuses and may affect another layer. This makes the answer to
"what is runnable now?" depend on several mutable records rather than one
authoritative rule.

**Action:** make a plan revision and its work items the only authoritative
execution topology. Retain attempts, jobs, reviews, and tool calls as records
of execution/evidence, not as alternate owners of topology or readiness.

### Finding 2 — The flat model and runtime behavior conflict

The documented decision says dispatched nodes are immutable and `blocked` is
stable. The runtime still reconciles `pending_replan` in later ticks, appends
internal tasks, reopens teams, and generates continuations.

**Action:** remove the legacy automatic-recovery path before expanding any
agent autonomy. The migration is not complete while `pending_replan`,
continuations, or tick-driven reopening can affect runnable work.

### Finding 3 — Lifecycle checks can be bypassed

`control.states.transition_task` validates transitions, capabilities,
dispatch readiness, approval, and test evidence. Several operational paths
write task status through lower-level repositories instead.

**Action:** route every authoritative lifecycle change through a single
transactional command service. Repository methods may persist a command's
result but must not be called as public state-transition APIs.

### Finding 4 — Models currently participate too directly in live topology

Team decomposition, retry, continuation, and scope expansion let model output
or review-driven repair shape execution after a parent has started. This turns
ordinary output/schema errors into dependency and scheduler errors.

**Action:** models may propose a plan or plan revision only. A deterministic
compiler validates the proposal before an immutable revision is activated.
Model output must never directly create runnable work items, mutate a running
item's contract, or alter a dependency graph.

### Finding 5 — The graph is not the scheduler

The main graph is a fixed tick sequence. Selection, recovery, state writes,
and dependency interpretation are spread through worker and review modules.

**Action:** make scheduling an explicit kernel service with a small,
deterministic readiness query and atomic lease acquisition. Keep graph
definitions only for observable workflow/replay or planning UI; do not use a
graph layer as a second lifecycle engine.

### Finding 6 — Test authority is currently impaired

The full test suite fails collection because two files have the same Python
module basename: `tests/policies/test_failure_triage.py` and
`tests/review/test_failure_triage.py`.

**Action:** fix collection before the refactor begins and establish a focused
kernel contract suite that always runs in CI.

## Target operating model

```text
Plan revision (immutable, one active per parent objective)
  └─ Work item (immutable contract, stable ID)
       └─ Attempt (append-only execution history)
            ├─ Evidence (tool results, diff, tests, review)
            └─ Decision (succeeded, retry, blocked)

Scheduler = active revision + completed dependency evidence
            + capacity + non-conflicting active lease
```

### Core records

| Record | Purpose | Mutable fields |
| --- | --- | --- |
| `objective` / parent | Product outcome and acceptance criteria | Aggregate projection only |
| `plan_revision` | A complete proposed DAG for one objective | Status: draft, active, superseded, abandoned |
| `work_item` | One executable unit: scope, criteria, dependencies, validation contract | None after activation |
| `attempt` | One run of one work item | Execution/review terminal status only |
| `lease` | Exclusive, time-bounded claim to execute a work item and paths | Active, released, expired |
| `evidence` | Immutable result from a tool, test, review, diff, or model call | None |
| `decision` | Explicit result of an attempt, validation, or operator action | None |
| `escalation` | Idempotent operator-facing terminal failure record | Resolution reference only |

### Required invariants

1. Exactly zero or one active plan revision exists for an objective.
2. An active revision is complete: every parent acceptance criterion is
   assigned to at least one work item before it can be activated.
3. A work item has stable IDs for dependencies; titles are display-only.
4. A work item cannot be changed after its first lease is granted.
5. A work item is runnable only when every dependency has qualifying success
   evidence in the same active revision.
6. A runnable item must acquire one atomic, expiring lease before dispatch.
7. Path conflicts are resolved by lease acquisition, not by later review.
8. Local retry repeats the exact same work-item contract and is bounded by an
   explicit attempt budget.
9. A failed local retry budget produces one terminal escalation and no new
   work item.
10. Any change to scope, criteria, dependencies, or decomposition requires a
    new plan revision that supersedes the whole prior revision.
11. Aggregate parent/objective status is derived from revision and evidence;
    child workers do not write it directly.
12. Every lifecycle decision is written by the command service, audited, and
    idempotent under retries.

## Authority boundaries

| Actor/component | May do | Must not do |
| --- | --- | --- |
| Planner/model | Propose a complete revision with rationale | Activate a plan or mutate active work |
| Plan compiler | Validate schema, references, cycles, coverage, paths, capabilities | Guess missing requirements or repair a proposal silently |
| Scheduler | Select eligible work and grant leases | Replan, reinterpret reviews, or change item status by heuristic |
| Worker | Execute one leased contract; request tools; submit evidence | Add tasks, alter dependencies, expand scope, or reopen a parent |
| Local reviewer | Decide evidence supports success, retry, or blocked | Create a continuation or replacement work item |
| Operator | Retry unchanged item; replan; approve scope then replan; accept exception; abandon | Edit an active item in place |
| Parent validator | Derive objective coverage/validation outcome | Reopen or mutate child work |

## Migration plan

### Phase 0 — Stabilize the baseline

1. Fix the duplicate test-module collection failure. Prefer making test
   directories packages or renaming one test module; remove stale bytecode
   only as a local cleanup, not as the fix.
2. Add a CI command that collects the entire suite plus a separate,
   fast kernel-contract suite.
3. Record a baseline for the existing product fixtures: completion outcome,
   wall-clock duration, model calls, tool calls, retries, continuation count,
   and operator interventions.
4. Freeze new features in worker-team recovery, continuations, dynamic
   decomposition, and parent-state automation until the cutover passes.

**Exit criteria:** full test collection succeeds; baselines are committed as
artifacts; no new code depends on legacy recovery APIs.

### Phase 1 — Enforce the flat behavior immediately

1. Set automatic team recovery off at every production entrypoint and remove
   defaults that can turn it back on implicitly.
2. Change terminal worker/team behavior to emit only one idempotent operator
   escalation and leave the objective blocked.
3. Stop the main tick from invoking pending-replan reconciliation.
4. Block creation of continuations and appending worker-team tasks for active
   plans. Preserve read-only inspection for historical records.
5. Keep local retry only when it uses the exact immutable slice and its
   explicit attempt budget.
6. Confirm repeated ticks neither create work nor change a blocked objective.

**Delete/retire target:** `pending_replan` metadata, automatic parent review
recovery, continuation generation, retry-loop counters that re-open teams,
and dispatch recovery that treats a terminal team as runnable.

**Exit criteria:** a terminal failure is stable across repeated ticks; only an
operator command can make work runnable again.

### Phase 2 — Introduce the execution-kernel schema and command API

1. Add schema/migrations for plan revisions, immutable work items, attempts,
   leases, decisions, and escalation records. Link existing artifacts/tool
   results/model invocations through stable IDs rather than copying payloads.
2. Implement commands with idempotency keys:
   - `compile_plan_revision`
   - `activate_plan_revision`
   - `acquire_work_lease`
   - `start_attempt`
   - `record_evidence`
   - `decide_attempt`
   - `release_or_expire_lease`
   - `create_escalation`
   - `retry_work_item`
   - `replan_objective`
   - `approve_scope_and_replan`
   - `accept_with_exception`
   - `abandon_objective`
3. Make the command service the sole public writer for authoritative state.
   Convert direct repository `set_task_status` calls into private persistence
   helpers behind commands.
4. Add a compatibility projection from kernel records to the current
   `tasks`, `worker_teams`, and work-queue UI only while consumers migrate.

**Exit criteria:** a complete lifecycle can run through kernel commands with
no direct top-level task status write.

### Phase 3 — Build the deterministic plan compiler

1. Define one versioned JSON schema for a plan proposal. It must include
   stable work-item IDs, exact dependency IDs, owned paths, acceptance
   criteria mapping, required capabilities, validation commands, and attempt
   budget.
2. Validate proposal syntax before persistence and validate semantics before
   activation:
   - unique IDs and valid references
   - acyclic dependency graph
   - every dependency in the same revision
   - every parent criterion assigned
   - no duplicate/conflicting path ownership among concurrently eligible work
   - repository-bound paths and allowed validation commands
   - available capabilities or explicit pre-dispatch approval
   - bounded work-item and estimated-write limits
3. Reject invalid proposals with structured compiler diagnostics. Do not
   auto-correct, append missing work, or reinterpret titles.
4. Have models receive those diagnostics and submit a wholly new draft
   revision when correction is desired.

**Exit criteria:** malformed or incomplete model output cannot create
executable work; a valid revision activates atomically.

### Phase 4 — Replace scheduling with readiness plus leases

1. Implement `eligible_work_items()` as a pure query over the active
   revision, successful dependency decisions, attempt budget, capacity, and
   unexpired conflicting leases.
2. Make lease acquisition atomic in the database. It must claim both the work
   item and normalized owned paths; acquisition failures are ordinary
   scheduling outcomes, not worker failures.
3. Dispatch only leased items. The dispatch job records transport state and
   references an attempt; it does not own lifecycle truth.
4. On worker loss/timeout, expire or release the lease through a command,
   preserving all partial evidence. Do not create continuation work.
5. Make scheduler output explainable: record why each non-selected item is
   waiting (dependency, capacity, active lease, conflict, or terminal state).

**Exit criteria:** parallel execution, worker crash recovery, and path
conflicts are deterministic and reproducible from persisted records.

### Phase 5 — Migrate execution, review, and parent validation

1. Adapt the existing worker tool loop to consume one leased `work_item`
   contract and create evidence records.
2. Restrict local review outcomes to `succeeded`, `retry`, and `blocked`.
   A retry reuses the exact contract; a block creates an escalation after the
   local attempt budget is exhausted or a non-local boundary is encountered.
3. Move test, diff, tool, and review claims into a common evidence format.
   Parent validation reads evidence; it must never issue unrequested repair
   tool calls or supersede a blocker.
4. Replace worker-team parent state transitions with an aggregate projection:
   incomplete, validating, succeeded, blocked, or exception-accepted.
5. Preserve the existing tool schema, permissions, locks, and artifact
   storage behind an adapter. Add trace IDs from attempt and lease to every
   model/tool invocation.

**Exit criteria:** an end-to-end task can complete or block without creating
or reopening a worker-team continuation.

### Phase 6 — Migrate interfaces and delete legacy behavior

1. Update CLI, API, MCP, dashboard, and control plane to issue kernel
   commands and show the derived projection.
2. Replace legacy operator controls with the five explicit actions:
   `retry_work_item`, `replan_objective`, `approve_scope_and_replan`,
   `accept_with_exception`, and `abandon_objective`.
3. Remove compatibility writes, then remove legacy tables/services once read
   paths have migrated and historical records are exported or retained
   read-only.
4. Delete continuation, pending-replan, reopened-team, and automatic parent
   review code and their tests. Do not preserve them as dormant feature flags.
5. Update product docs and prompts to say agents execute bounded contracts;
   they do not self-organize live work.

**Exit criteria:** there is one production scheduling/lifecycle path and no
legacy automatic recovery references outside an explicit migration archive.

## Test plan

### Kernel contract tests

1. Reject a plan with an unassigned parent criterion.
2. Reject unknown dependency IDs, dependency cycles, duplicate IDs, invalid
   paths, conflicting parallel ownership, and unavailable capabilities.
3. Verify a valid plan activates atomically and cannot be mutated afterward.
4. Verify only satisfied dependencies make a work item eligible.
5. Verify two concurrent schedulers cannot acquire the same item or
   conflicting path leases.
6. Verify retry preserves the exact contract and attempts never exceed budget.
7. Verify terminal failure creates exactly one escalation.
8. Verify repeated ticks are idempotent: no status mutation, new work, or
   duplicate escalation for blocked objectives.
9. Verify replan supersedes the entire prior revision and creates a complete
   replacement DAG, never an appended continuation.
10. Verify exception acceptance is auditable and does not claim validation
    passed.
11. Verify crash/lease expiry preserves evidence and makes only the original
    item eligible for explicit retry.
12. Run the same contracts against SQLite and PostgreSQL.

### Product/evaluation tests

1. Run simple bug, substantial upgrade, greenfield, and parent-decomposition
   fixtures through the new kernel.
2. Include a malformed planner response, a tool-schema error, failed test,
   missing capability, path conflict, dependency failure, worker timeout, and
   explicit operator replan.
3. Compare baseline metrics with the legacy system: successful completion,
   invalid state transitions, duplicate work, retries, model calls, elapsed
   time, and required operator actions.
4. Define promotion thresholds before enabling parallel dispatch broadly.

## Sequence and non-goals

Do not rewrite model clients, tool enforcement, code intelligence, artifact
storage, or the entire UI as part of this effort. They are useful components
once the execution authority is simplified.

Do not add a more sophisticated graph framework, more agent roles, or
self-directed recovery policies during the cutover. Those increase the number
of competing lifecycle owners. Product autonomy can increase later only after
the kernel invariants and evaluation suite show that each added decision is
safe, observable, and measurably beneficial.

## Definition of done

The cutover is complete when a user can inspect one active plan revision,
understand exactly why each work item is or is not schedulable, trace every
attempt to evidence and a decision, and see that only an explicit operator
action can alter a blocked objective's plan. No agent, review callback, or
future server tick may create or mutate work outside that path.
