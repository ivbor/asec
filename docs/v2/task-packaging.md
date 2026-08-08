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
