# V2 Open Questions

## Worker Subloops

1. Answered: team-lead decomposition is model-led. Deterministic logic validates JSON shape, owned paths, and task limits, but does not generate replacement tasks.
2. Should each subloop attempt create a full `worker_run`, or should attempts be grouped under a new parent record with only the final result becoming a `worker_run`?
3. What is the default local retry limit: 2 or 3?
4. Which failure classes should stop the subloop immediately instead of retrying?

## Task Size

1. What is the preferred task size for refactors: one module, one feature area, or one acceptance slice?
2. Should the planner be allowed to create “refactor package” tasks that touch multiple related modules?
3. How should ownership locks behave for larger but coherent tasks?

## Drift Control

1. Is architecture drift a distinct problem for this product, or is it adequately covered by code audits, requirements review, engineering-lead review, and benchmarks?
2. If it is needed, should the first drift trigger be manual only, or threshold-based from the start?
3. If it is needed, what counts as a substantial change: accepted worker count, changed files, dependency/schema changes, or all of them?
4. If it is needed, should drift review block new work or only create remediation proposals by default?

## Benchmarking

1. Which benchmark history should be mandatory before calling V2 successful?
2. Should maintainability benchmarks be deterministic only at first?
3. Should benchmark floors be global defaults, project-specific records, or both?
