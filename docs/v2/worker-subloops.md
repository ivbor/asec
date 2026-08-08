# Worker Teams And Subloops

The current MVP has worker execution, review, operator decision, merge readiness, and post-merge validation. That proves the system can do work, but the loop is too slow when tasks are tiny.

The original `plan.md` expects a tighter worker subgraph:

```text
implementation_attempt
  ↓
save_changes
  ↓
team_lead_review
  ├─ pass → produce_success_report → END
  ├─ fail and attempts < 3 → critique_task_result → implementation_attempt
  └─ fail and attempts = 3 → produce_failure_report → END
```

## Pivot

V2 should move retry, critique, and local decomposition inside the worker subgraph.

The full top-level loop should not run after every small correction. It should run when:

1. The worker subloop succeeds and produces a final result package.
2. Attempts are exhausted.
3. The worker hits a blocker that cannot be resolved locally.
4. The worker requests a new tool, dependency, permission, or scope expansion.
5. The result is ready for operator decision.

## Required Behavior

1. A worker team owns one promoted sprint task handed off by engineering lead.
2. The model-backed team lead decomposes that task into smaller internal team tasks.
3. A worker subloop executes one internal team task at a time.
4. Each attempt is recorded and auditable.
5. Tool requests remain schema-validated, permission-checked, lock-guarded, and path-scoped.
6. Local review can request changes without creating a new top-level task.
7. The next attempt receives the review critique, failed tool traces, and relevant context.
8. Only the final team result is sent to the operator gate unless intervention is required.
9. Path expansion requests can be reviewed locally by the team lead and granted only when repository bounds, lock safety, and model-reviewed argument quality checks pass.

## Responsibility Split

1. Engineering lead owns repo-level direction, architecture constraints, benchmark expectations, and work-package creation.
2. Worker team owns execution of one assigned work package.
3. Team lead owns local decomposition, ordering, retry decisions, blocker consolidation, and final result packaging for that work package.
4. Worker owns one concrete implementation attempt for one internal team task.

## Team Lead Review Policy

The team lead should perform constructive local review inside the worker subloop before the top-level operator gate. Review is not only pass/fail classification. When a worker submits a result, blocker, tool request, or scope/path expansion request with arguments, the team lead should evaluate those arguments directly and return actionable feedback:

1. What claim is accepted, rejected, or unclear.
2. Which evidence supports or contradicts the claim.
3. The smallest next change needed to make progress.
4. Whether the issue can be retried locally or must escalate to operator approval.

This applies equally to implementation results and requests for more writable scope. If a path-expansion request includes enough reasoning, the team lead should judge that reasoning and explain the decision rather than returning a generic ownership failure.

## Work Scope Direction

`owned_paths` remain the current safety mechanism, but the V2 direction is to make scope expansion less manual. A worker should be able to request additional write paths with structured argumentation. Expansion may be granted automatically when all of the following are true:

1. The requested path is inside the active repository.
2. There is no conflicting active lock, worker request, or parallel task touching the same path or parent/child path.
3. The request explains why the path is necessary for the assigned deliverable.
4. The team lead judges the argumentation sufficient and records that reasoning.
5. The executor locks the newly granted path before any write/edit request is applied.

If any condition fails, the team lead should return actionable feedback: for example, identify the conflicting task, explain what evidence is missing, suggest a narrower path, or escalate to operator review when the decision changes task boundaries materially.

## Implementation Status

Implemented:

1. `worker_subloops` table.
2. `worker_attempts` table.
3. Helper API to create/list/show/complete subloops.
4. Helper API to record attempts and local review critique/status.
5. Attempt limit enforcement.
6. CLI inspection/control under `asec worker subloop`.
7. Single-attempt subloop execution that wraps existing worker execution and records the resulting worker run as an attempt.
8. CLI execution command under `asec worker subloop execute-attempt`.
9. Deterministic local engineering-lead review for one attempt.
10. CLI review command under `asec worker subloop review-attempt`.
11. Explicit retry execution when the latest attempt is `retry_requested`.
12. Retry plan injection with previous attempt ID, worker run ID, and local critique.
13. CLI retry command under `asec worker subloop retry`.
14. Automatic local execute/review/retry loop under `run_worker_subloop_until_terminal`.
15. CLI loop command under `asec worker subloop run-local`.
16. Terminal escalation package that sends only the final reviewed worker run back to the top-level operator gate.
17. Orchestrator tick pickup for terminal subloops that have not already been escalated.
18. CLI escalation command under `asec worker subloop escalate`.
19. Sprint-level parent run records for parallel worker dispatches.
20. CLI inspection for sprint worker runs under `asec worker dispatch show/list`.
21. Parallel dispatch child execution through full retrying worker subloops.
22. Focused regression tests for storage, filtering, attempt limits, task ownership validation, metadata, execution, local review, retry, automatic local loop, escalation, sprint grouping, dispatch child subloops, and CLI commands.
23. `worker_teams` table.
24. `worker_team_tasks` table.
25. Worker-team decomposition plumbing for creating internal team tasks under one promoted parent task.
26. Dispatcher execution through a worker team slice before invoking the existing worker subloop.
27. Prompt scoping so the worker receives the active internal task as `task` and the original package as `parent_task`.
28. Parent task returns to `ready` after a successful internal slice when more team tasks remain; global `needs_review` is reserved for the final team slice.
29. Required model-led team-lead decomposition with deterministic validation and model invocation recording.
30. Worker dispatch and server execution create a team-lead model client whenever worker dispatch is enabled.
31. Internal team-task dependency validation and dependency-ready task selection.
32. Parallel execution of independent, non-overlapping internal team tasks when a single parent task is selected with multiple worker slots.
33. Team-level final result aggregation into a durable summary artifact referenced from worker-team metadata.
34. CLI inspection/control commands for worker teams and internal team tasks under `asec worker team`.
35. Blocked/failed internal team tasks are consolidated into one team-level blocker summary artifact before child subloops can escalate individually.
36. Worker results can carry structured `path_expansion_requests`.
37. Team-lead local review evaluates pending path-expansion requests before generic implementation review.
38. In-repo, non-conflicting path expansions are approved for local retry only after team-lead argument review.
39. Denied or operator-required path expansions produce actionable review feedback.
40. Phase 4 write/edit tools include approved path expansions in effective task ownership.
41. CLI inspection commands list/show path expansion requests under `asec worker path-expansion`.
42. Approved dynamic path expansions expire when the worker subloop succeeds after team-lead approval.
43. Approved dynamic path expansions can be manually revoked from the CLI before task completion.
44. Team-lead path-expansion review can call the team-lead model for nuanced argument-quality judgment while deterministic repo-boundary and conflict checks remain authoritative.

Not implemented:

1. None for the current worker-team path-expansion slice.

## Data Model Direction

Suggested new records:

1. `worker_subloops`
2. `worker_attempts`
3. `worker_attempt_reviews`
4. `sprint_worker_runs`
5. `worker_teams`
6. `worker_team_tasks`

Existing `worker_runs` can remain as the durable execution record if the new tables are introduced as grouping and review metadata around it.

## Acceptance Criteria

1. A worker can fail local review once, retry, and succeed without requiring operator approval between attempts.
2. Attempt history is visible from the CLI.
3. Existing worker result review and merge-readiness still apply to the final result.
4. Tool errors and model errors reuse the existing Phase 3 and Phase 4 classifications.
5. Terminal subloops produce one idempotent top-level escalation package that targets the final reviewed worker run.
6. Parallel worker dispatches are grouped under one durable sprint worker run for inspection and later sprint-level lead review.
7. Each selected dispatch child runs through the local worker subloop retry path before the parent sprint worker run completes.
8. A broad parent task can be decomposed into internal team tasks without requiring operator review after each internal slice.
9. Model-led decomposition must be validated against parent owned paths, max internal task count, and required JSON shape before tasks are persisted.
10. Invalid, unsafe, or missing team-lead decomposition fails the dispatch slice instead of creating deterministic internal tasks.
11. A path expansion request inside the repository with no conflicts and sufficient team-lead-approved argumentation can be granted without operator intervention.
12. A denied path expansion request includes constructive next steps rather than only an ownership error.
