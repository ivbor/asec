# Minimal Decision Graph Implementation Plan

## Decision

Replace the overlapping task, team, subloop, recovery, and execution-kernel
lifecycles with one small, observable development loop. The loop records a
case, runs a bounded model/tool turn, persists its artifacts, and derives the
choices that are valid next. The model proposes one allowed choice; it does
not create graph topology, select schemas, mutate lifecycle state, or manage
other agents.

This is a deletion-first change. It is not complete unless the final
production diff removes more code than it adds.

## Scope and non-goals

The first cutover covers one serial software-development case and the compact
`notes_search_upgrade` live fixture. It proves that a model can walk a clear
choice graph without falling into a schema or ownership edge case.

It does not initially support parallel execution, worker teams, parent/child
relationships, dynamic decomposition, automatic replanning, scheduled work,
or a universal proof that arbitrary software is correct. Those concerns stay
out of the new core until a real case demonstrates a concrete need.

## Minimal model

The runtime has four durable concepts, using existing artifact and tool-result
storage wherever possible:

| Concept | Required information | Authority |
| --- | --- | --- |
| Case | intent, repository, constraints, declared checks | operator-created record |
| Run | frozen input context, model response, tool activity, timestamps | runtime append-only record |
| Evidence | diff, command output, artifact references, external input | tool/runtime append-only record |
| Choice | choice ID, input payload, reason, resulting run reference | runtime validates; model may propose |

There is no authoritative task/team/attempt/review state machine in this
path. A case view is a pure projection of its ordered records.

## Decision graph

The graph is a versioned Python catalogue, not model-generated JSON and not a
persisted mutable DAG. It has a single entry point:

```text
available_choices(case history, latest evidence) -> ordered choice IDs
```

Initial choices are deliberately few:

| Choice | Available when | Runtime action |
| --- | --- | --- |
| `inspect` | required repository/context evidence is absent | start a read-only run |
| `implement` | scope and writable paths are known | start an implementation run |
| `verify` | a changed diff or declared check exists | run declared commands directly |
| `repair` | a declared check has failed with captured output | start an implementation run with that output |
| `request_input` | an explicitly typed external prerequisite is missing | create an operator-facing request |
| `stop` | no useful action remains or operator ends the case | record an explicit stop reason |

The catalogue must make invalid combinations impossible. For example,
`repair` is unavailable without a captured verifier failure, and
`request_input` cannot be selected merely because a model reports a blocker.
An unknown response, malformed choice, conflicting evidence, or unavailable
tool maps to a deterministic `inspect` or `request_input` choice; it is never
translated into a hidden retry, replan, parent handoff, or schema exception.

## Implementation phases

### Phase 0 — Measure the deletion target

1. Record the current line counts and public call sites for:
   - worker-team planning, decomposition, continuation, and recovery;
   - task/team/subloop/review lifecycle writes;
   - the new execution-kernel migrations, commands, projections, and
     compatibility adapters.
2. Freeze additions to those systems. Fixes must reduce or isolate existing
   behavior; no new lifecycle status, migration, or cross-layer schema is
   allowed during the cutover.
3. Preserve the current product fixtures and live-run logs as regression
   inputs, including the two `notes_search_upgrade` kernel runs that exposed
   incomplete verifier evidence and a later model blocker.

**Exit gate:** a committed inventory names every production writer of task,
team, subloop, and kernel lifecycle state, and establishes the minimum number
of lines that must be removed by the final change.

### Phase 1 — Build the graph as a pure, exhaustively tested catalogue

1. Add one small module for `available_choices` and choice validation.
2. Define typed input/result objects in code only. Do not add database tables
   or model-facing schemas for graph nodes.
3. Create table-driven tests for every initial evidence combination, including
   absent evidence, passed checks, failed checks, malformed model output,
   unknown tool result, and conflicting evidence.
4. Replay the recorded live benchmark histories through the catalogue. Each
   observed step must have exactly one or more explicitly allowed choices;
   none may require an implicit recovery path.

**Exit gate:** the catalogue is deterministic, total for the selected case,
and has no dependency on worker-team, parent-review, or kernel modules.

### Phase 2 — Create one serial runtime loop

1. Reuse the existing project/task, model invocation, tool request, artifact,
   and command-result persistence for the first case. Add only a narrow case
   record if existing task metadata cannot safely identify its intent and
   declared checks.
2. Implement one executor:

   ```text
   read projection -> validate proposed choice -> run tools/model -> persist artifacts -> project next choices
   ```

3. Run declared verification commands directly after an implementation run.
   Store their stdout, stderr, exit code, and command identity as evidence;
   never depend on a model claim that it tested.
4. Feed a verifier failure verbatim into `repair`. Do not ask another planner
   to classify it or create a continuation.
5. Treat model output only as a proposed choice and artifact content. Reject
   an invalid proposal locally and expose the currently allowed choices.

**Exit gate:** `notes_search_upgrade` can complete its inspect/implement/
verify/repair path with one executor and no worker team, parent review,
continuation, lease, plan revision, or automatic retry command.

### Phase 3 — Remove the competing paths

1. Remove the execution-kernel adapter, migrations, command API, projections,
   operator actions, and tests introduced for the abandoned kernel cutover.
2. Remove automatic recovery, pending-replan reconciliation, continuations,
   dynamic worker-team decomposition, parent validation/review machinery, and
   their graph nodes from the production path.
3. Replace affected API, CLI, MCP, and GUI views with the case projection and
   its available choices. Do not preserve legacy write endpoints as aliases.
4. Delete compatibility bridges once their only consumer is gone. Historical
   data may remain readable through a one-way importer or archival view, not a
   live compatibility state machine.

**Exit gate:** there is one production path for the selected case, and source
search finds no active caller of worker-team continuation/recovery or
execution-kernel lifecycle commands.

### Phase 4 — Validate by walking cases

1. Start with the compact fixture, then manually walk increasingly varied
   engineering cases: small bug, failing test repair, missing requirement,
   unavailable tool, scope conflict, and multi-file change.
2. For each run, record the projected choices, model proposal, selected
   choice, artifacts, and the reason any choice was rejected.
3. Add a graph edge only when a case demonstrates a missing useful action.
   Before adding it, show why none of the existing choices can represent the
   case without ambiguity.
4. Keep each edge local: one runtime owner, one input contract, and one
   deterministic fallback. Do not introduce roles, child graphs, or scheduler
   semantics to solve a local case.

**Exit gate:** every new edge has a replay fixture and an explicit fallback;
the graph has remained serial and understandable in one screen.

## Code-reduction gates

Each phase is blocked unless all applicable conditions hold:

1. The production diff has negative net lines relative to the baseline.
2. No new database migration is added unless it enables removal of at least
   twice as much active lifecycle code in the same phase.
3. No compatibility layer remains after its last consumer is migrated.
4. A new choice requires deletion or consolidation of an existing status,
   branch, schema, or transition; otherwise it is deferred.
5. `git diff --stat` and a targeted source inventory are attached to the
   phase review, separating tests/docs from production code.

The final acceptance threshold is not merely negative net lines: the number
of production lifecycle writers and independently mutable status fields must
also be lower than the Phase 0 baseline.

## Acceptance tests

- A malformed model response cannot change a case state or create work.
- A model can only propose a choice currently returned by
  `available_choices`.
- Verification evidence is produced by the runtime command executor, not the
  model response parser.
- A failed verifier exposes `repair` with the actual output; it cannot create
  a continuation, replan, parent review, or generic blocker.
- Repeating projection is side-effect free.
- Replaying a recorded case history yields the same available choices.
- The compact live fixture records a complete, inspectable history without
  worker-team or execution-kernel records.
- The final source inventory proves net production-code deletion and one
  authoritative runtime path.

## Stop conditions

Stop and reassess rather than adding machinery when a case requires:

- concurrent writes to overlapping paths;
- a new lifecycle status rather than an evidence-backed choice;
- an agent-to-agent protocol not representable as a case artifact;
- automatic changes to scope, requirements, or declared verification; or
- an unverifiable claim whose risk requires human judgment.

Those are product decisions, not permission to recreate a second orchestration
system.
