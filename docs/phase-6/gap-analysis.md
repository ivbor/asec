# Phase 6 Gap Analysis

This document records the Phase 6 closeout state.

## Existing Baseline

| Area | Current State | Phase 6 Need |
| --- | --- | --- |
| Tasks | Tasks have lifecycle state, owned paths, capabilities, acceptance criteria, test expectations, and context bundle IDs | Implemented: worker runs and result packages link to tasks |
| Sprint readiness | Approved sprint plans can promote task candidates; task readiness checks require capabilities and context bundles | Implemented: worker run creation requires ready/running task state and context bundle |
| Tool execution | Phase 4 supports audited bounded tools with permission, lock, ownership, and result records | Implemented: worker results consume validated Phase 4 tool request references |
| Code intelligence | Phase 5 provides ranked context bundles, symbols, dependencies, ownership hints, and unsupported paths | Implemented: worker run creation requires a context bundle |
| Review | Phase 2 has architecture reviews; Phase 0 has task review records | Implemented: engineering-lead review links to worker result packages |
| Audit | Audit events and artifacts exist | Implemented: worker lifecycle, review, audit, and follow-up paths emit audit evidence |
| Model errors | Phase 3 model error taxonomy exists | Implemented: worker, review, audit, and follow-up evals reuse model error classification |

## Missing Technical Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| No worker run record | Implemented with `worker_runs`, create/list/show helpers, attempt numbering, context bundle linkage, optional plan artifact, audit events, and task `running` transition on start | Closed |
| No worker result package | Implemented with `worker_result` artifacts linked to worker runs, tasks, changed files, tool requests, tests, failures, and notes | Closed |
| No worker planning boundary | Implemented with task context bundle requirement and optional initial plan artifact | Closed; richer plan schema can be considered in a later phase only if needed |
| No worker execution coordinator | Worker results link Phase 4 tool requests after task/project validation | Closed for Phase 6; direct automated orchestration remains out of scope |
| No implementation review package | Implemented by linking engineering-lead task reviews to submitted worker runs | Closed |
| No operator completion decision | Implemented for reviewed worker runs with accept/request-changes/reject decisions, approval records, audit events, worker-run outcome states, and task transitions to `merged`, `changes_requested`, or `failed` | Closed |
| No triggered code audit workflow | Trigger records and engineering-lead audit result packages are implemented for pending or manual audits | Closed |
| No follow-up task generation from review/audit | Implemented as proposed follow-up task candidates from code audit proposals and worker-review required changes | Closed |

## Missing Prompt/Eval Infrastructure

Prompts and evals are implemented for:

1. Worker implementation planning.
2. Worker result summarization.
3. Engineering-lead implementation review.
4. Engineering-lead code audit.
5. Follow-up task proposal from findings.

Each model-assisted prompt has deterministic static/replay coverage, live eval CLI support, and reuses existing model error handling.

## Build Readiness

Phase 6 is closed. Full lifecycle semantic drift checks are intentionally deferred to Phase 8, where all lifecycle phases can be exercised together.
