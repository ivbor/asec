# Task Packaging

Worker subloops are fast enough to handle meaningful work packages. Sprint planning should stop turning every small code concern into a separate top-level lifecycle task when a single worker can safely complete related work inside one bounded scope.

## Goal

Create sprint task candidates that are large enough to be useful but still bounded enough for ownership, validation, review, and retry.

## Packaging Rule

Prefer one coherent task candidate when the work has:

1. One owner role.
2. Overlapping or adjacent owned paths.
3. One acceptance story.
4. One focused validation command set.
5. No material capability mismatch.
6. No dependency that requires ordered execution.
7. Risk low enough for one worker subloop.

Split work when:

1. Ownership boundaries differ.
2. Dependencies require ordering.
3. Required capabilities differ materially.
4. Validation commands are unrelated.
5. Risk needs a smaller operator gate.
6. Parallel dispatch would be unsafe because locks or public-contract edits overlap.

## Work Scope Policy

Task packaging should avoid making top-level tasks tiny only to satisfy exact `owned_paths`. The desired direction is:

1. The top-level task declares a coherent work scope.
2. The worker team starts with bounded writable paths from the task.
3. If execution proves another repo path is necessary, the worker requests path expansion with structured argumentation.
4. The team lead evaluates the argumentation constructively.
5. The system grants the expansion when the path is inside the repo, no active or planned worker conflicts with it, and the team lead model records sufficient reasoning.
6. The executor locks the expanded path before allowing write/edit tools.

Denied expansion requests should produce useful feedback: what conflict exists, what argument is missing, which narrower path would be acceptable, or why operator escalation is required.

## Compact Execution Policy

Some coherent tasks should skip model-led team decomposition entirely. A compact
task can run as one supervised worker-team task when it has one owner, small
owned paths, a modest acceptance list, one focused validation command set, and
no clear subsystem boundary that benefits from internal parallelism.

Use compact direct execution for:

1. Small bugfixes.
2. Small greenfield library or CLI programs with cohesive owned paths.
3. Medium feature work only when it is not marked substantial, broad, migration,
   refactor, distributed, or multi-service.

Do not use compact direct execution when:

1. The task explicitly asks for a substantial upgrade or broad refactor.
2. Acceptance criteria exceed the compact threshold.
3. Dependencies require ordered internal slices.
4. Multiple subsystem boundaries are visible before execution starts.

Compact execution still keeps deterministic gates: ownership, supervised tool
requests, local review, parent acceptance tests, and operator acceptance. The
goal is to avoid paying team-lead decomposition and repeated slice-local model
rounds when one worker can reasonably handle the whole package.

## Post-Review Recommendations

When a worker-team parent review accepts a task and moves the parent task to
`needs_review`, the graph now writes a deterministic `review_report` artifact
named by worker-team metadata under `post_review_recommendations`.

The report records:

1. What task-level work was accepted.
2. Whether the result is a complete product or one iteration. The default is
   `iteration`; full-product completion requires a separate product acceptance
   gate.
3. Parent validation commands and tool request IDs when validation reconciled a
   stale retry.
4. Remaining README/MVP gaps that still need product-level review.
5. Stale or incomplete internal retry slices marked inactive after task-level
   acceptance.
6. Three to five next suggested tasks with owned paths, acceptance criteria,
   and test expectations.

The artifact is idempotent. If an accepted worker team already has a current
post-review recommendation artifact, later graph ticks reuse it instead of
creating duplicate reports.

## Implementation Status

Implemented:

1. Sprint planner prompt guidance that prefers coherent work packages over tiny serial tasks.
2. Engineering-lead prompt guidance for consolidating related proposals and explaining split rationale.
3. Static prompt regression tests for the task-packaging clauses.
4. Deterministic task sizing policy helper that classifies candidate pairs as `group`, `split`, or `review` from owner role, owned paths, required capabilities, dependencies, validation commands, acceptance criteria, and risk notes.
5. Focused tests for related groupable candidates, unrelated parallelizable candidates, and ambiguous candidates that require review.
6. Promotion-time split fallback validation that blocks groupable or ambiguous draft candidate pairs unless the split has an explicit rationale.
7. Sprint approval readiness reports candidate consolidation checks with candidate IDs, reasons, and recommended action.
8. Replay-capable sprint-planning model-call test fixtures and saved outputs for related work that should be one coherent package and unrelated work that should remain parallel-safe separate candidates.
9. Worker result path-expansion requests can be recorded, reviewed by the team lead, approved when safe and justified, and used by write/edit tools as effective task ownership.
10. Path expansion requests are inspectable through CLI list/show commands.
11. Approved dynamic path expansions expire when the worker subloop succeeds after team-lead approval.
12. Approved dynamic path expansions can be manually revoked through `asec worker path-expansion revoke`.
13. Team-lead path-expansion review can use the model for terse or nuanced argument-quality decisions after deterministic safety checks pass.
14. Compact cohesive implementation tasks can bypass model-led team
    decomposition through `direct_compact_task` while preserving worker-team
    records and parent validation gates.
15. Accepted worker-team parent reviews now create an idempotent post-review
    recommendations artifact for operator follow-up after `needs_review`.

Not implemented:

1. None for the current path-expansion packaging slice.

## Acceptance Criteria

1. Sprint planner prompt tells the model when to group related implementation work.
2. Engineering lead prompt tells the model when to consolidate related follow-up proposals.
3. Both prompts preserve ownership and parallel-dispatch safety.
4. Future deterministic sizing rules can use the same vocabulary as the prompt policy.
5. Deterministic sizing rules classify clear candidate relationships without mutating sprint plans.
6. Promotion refuses separate executable tasks when deterministic policy says candidates should be consolidated or reviewed first.
7. Sprint readiness exposes consolidation issues before approval or promotion.
8. Sprint-planning model-call tests fail when related work is split incorrectly or unrelated work is collapsed incorrectly.
9. Future path expansion allows coherent tasks to remain coherent without requiring exact up-front path enumeration.
10. Compact greenfield benchmarks verify package quality expectations, not only
    acceptance-test behavior.
