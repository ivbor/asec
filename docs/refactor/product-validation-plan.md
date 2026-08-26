# Product Validation Plan

ASEC product validation is separate from node success. A graph node can run, store a
result, and still fail the product objective if no useful repo change was produced.

## Useful-Work MVP

The first product target is not broad autonomous software delivery. The first target is
reliable completion of bounded repo tasks:

- refactor one large or mixed-responsibility module without changing behavior;
- add or repair regression coverage for an existing behavior;
- fix a concrete failing test;
- implement one small CLI, API, or service behavior;
- improve bounded error handling with focused verification.

Each scenario requires observable evidence: changed files, verification commands, and
acceptance-criteria coverage. A structured blocker is acceptable as a blocked result, but
it is not a completed product outcome.

## Product Acceptance Statuses

Product acceptance uses discrete labels:

- `completed`
- `completed_with_minor_issues`
- `blocked_with_actionable_reason`
- `failed_in_execution`
- `failed_product_goal`
- `false_success`

`false_success` is the critical product bug class: the workflow claims implementation
success without recorded code changes or a structured blocker.

## Runtime Integration

The first runtime integration is deterministic worker review. Implementation results are
not approved unless product acceptance is `completed`, tests pass, and required benchmark
evidence is present.

Worker review policy metadata now includes `product_acceptance`, so action metadata,
audit events, stored worker-review links, and control-plane views can distinguish
internal review success from product completion.

## Scenario Runner

`asec.policies.product_runner.run_product_scenarios()` runs the MVP scenario catalog
against supplied result records. It is deterministic and does not call a model. The
runner is the first executable product-validation surface; real dogfood runs can later
feed their persisted worker results into the same contract.

`asec.review.product_validation.collect_product_scenario_run()` reads persisted worker
runs, scenario metadata, and worker-result artifacts, then evaluates the same product
scenario contract. This is the bridge between synthetic scenario tests and real dogfood
run validation.

The collector is exposed through the debug CLI:

```bash
asec debug product-validation collect --project-id <project-id>
```

The command is read-only. It reports whether persisted worker runs satisfy the current
MVP product scenarios; it does not start PM, planning, or worker execution.

`server status --project-id <project-id>` also includes the same read-only
`product_validation` payload when runtime config is available. This makes dogfood
progress visible from the existing status surface without adding new API endpoints.

## Executable Product Suite

`asec.review.product_validation.run_product_acceptance_suite()` launches the current
MVP product scenarios against a real repository path. For each scenario it:

1. creates or reuses a project;
2. creates a bounded scenario task;
3. runs the main graph tick to scan code, assemble context, and promote the task;
4. runs the main graph tick with worker dispatch enabled;
5. tags the worker execution metadata with the product scenario id;
6. collects persisted worker results through the normal product validation collector.

The CLI entrypoint is:

```bash
asec debug product-validation run --repo-path <repo-path>
```

The command uses live Codex CLI model clients. Tests cover the same launch path with
fake model clients against a temporary real repository directory, including supervised
file edits and persisted worker-result validation. The suite also snapshots the supplied
repository around every scenario and requires observed file changes in addition to the
worker's reported `changed_files`; a model cannot satisfy a code-change scenario by
claiming an edit that did not occur.

For this command, direct edits to the supplied repository are the default because the
acceptance result must describe the repository that was actually changed. Use
`--isolate-worktrees` when the run should be exploratory only; an isolated run can
validate worker execution, but its changes are not product acceptance for the supplied
repository until they are explicitly applied.

Before creating scenario tasks, the suite performs one normal main-graph preflight tick.
This exercises the PM entry path and records unanswered requirement questions or other
initial gates in the returned tick trace. The bounded scenarios then continue through
the existing task and worker path; the suite does not silently treat PM questions as
requirements approval.

The preflight accepts optional architecture, engineering-lead, and sprint-planner
client factories. The CLI enables these with `--execute-planning-models`. Planning is
still subject to the normal requirements and approval gates: a fresh suite project
records the PM gate, while a project with approved requirements can continue into the
planning subgraphs.

When planning clients are enabled, the suite performs two planning preflight ticks.
The second tick observes the state after the first subgraph handoff and can enter the
next already-approved planning stage. It records unresolved approval gates; it does
not approve architecture packages or sprint plans automatically.

The launch contract validates that the repository exists, owned paths are relative to
it, and the edit-round limit is positive. If `--owned-path` is supplied, it replaces
the default `pkg` and `tests` scope rather than being appended to it.

PM input can be supplied explicitly with `--pm-answers-file`, whose JSON value is an
object keyed by the exact interview question text. Answers are written through the PM
interview service. `--approve-requirements` is a separate explicit action; without it,
the normal requirements approval gate remains in force.

## Current Scenario Catalog

`asec.policies.product_scenarios.product_mvp_scenarios()` defines the first repeatable
product scenarios:

- `refactor_large_module`
- `add_regression_coverage`
- `fix_failing_test`
- `small_feature_slice`
- `bounded_error_handling`

These scenarios are intentionally small. They exist to prevent the test suite from
optimizing only for internal node completion while the product still fails to make useful
repo changes.

## Not In Scope Yet

- operator burden metrics;
- cost metrics;
- architecture drift review;
- benchmarking;
- GUI/API control-plane validation.

Those can be added after the useful-work path completes clean dogfood iterations.
