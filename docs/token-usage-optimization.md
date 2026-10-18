# Token Usage Optimization Plan

This document tracks token optimization for the live product E2E benchmarks.
Use `project_activity` in benchmark snapshots as the raw cost counter. The older
`accepted_changes` view is still useful for acceptance attribution, but it can
double-count cumulative retry history when several accepted runs share prior
model or tool IDs.

## Current Raw Benchmarks

Pinned live model: `gpt-5.5`.

Latest run after compact routing, package quality gates, and deterministic
parent validation:

| Fixture | Result | Model calls | Tokens | Tool executions | Notes |
| --- | --- | ---: | ---: | ---: | --- |
| `simple_bug` | specs passed | 1 | 7,363 | 2 | roughly unchanged |
| `substantial_upgrade` | specs passed | 16 | 178,844 | 26 | improved after medium single-package upgrades use `direct_compact_task` |
| `greenfield_from_scratch` | specs passed | 22 | 235,892 | 54 | improved, but still above target |

Original live baseline:

| Fixture | Result | Model calls | Tokens | Tool executions |
| --- | --- | ---: | ---: | ---: |
| `simple_bug` | specs passed | 1 | 7,554 | 2 |
| `substantial_upgrade` | specs passed | 19 | 203,262 | 26 |
| `greenfield_from_scratch` | specs passed after repair | 36 | 380,146 | 74 |

The current system is usable and correctly benchmarked, but token use is not
optimized. The dominant cost is model-call count, not just prompt size.

## Benchmark Coverage Gap

The current three live fixtures prove that the product can execute a simple
bugfix, a medium upgrade, and a small greenfield package, but they are too close
together to characterize scaling. In particular, `substantial_upgrade` and
`greenfield_from_scratch` both now land in the same rough 180k-240k range.

`fixtures/benchmark_tasks` adds an opt-in benchmark ladder for wider coverage.
Passing rungs currently cover compact through large task sizes:

| Fixture | Expected Token Band | Default Live Run |
| --- | ---: | --- |
| `notes_search_upgrade` | 7k-20k | yes |
| `config_merge_upgrade` | 45k-100k | yes |
| `workflow_rules_engine` | 90k-160k | yes |
| `audit_log_upgrade` | 90k-220k | yes |
| `plugin_registry_service` | 350k-650k | yes |

The stress fixture is passing but kept out of the default live run because it is
slow and expensive:

| Fixture | Expected Token Band | Default Live Run |
| --- | ---: | --- |
| `enterprise_billing_stress` | 450k-750k | no |

These are benchmark targets, not pass/fail claims from completed live runs. The
stress fixture is explicitly opt-in because it is expensive.

Live benchmark execution uses the async worker-team dispatcher. The benchmark
harness defaults to two worker branches per tick and can be tuned with
`ASEC_LIVE_BENCHMARK_MAX_WORKERS`; the product E2E live harness uses
`ASEC_LIVE_E2E_MAX_WORKERS`. Keep the worker count in benchmark notes because it
changes both elapsed time and token shape for large decomposed tasks.

Long-running live benchmark tasks should use explicit cost/runtime budgets:
`ASEC_LIVE_BENCHMARK_MAX_SECONDS`, `ASEC_LIVE_BENCHMARK_MAX_TOKENS`, and
`ASEC_LIVE_BENCHMARK_MAX_TICK_TOKENS`. Tick count is only logged as a scheduler
cycle number; it is not used as a benchmark budget because a tick can represent
very different amounts of model work.

Latest live ladder observations after async dispatcher migration and benchmark
harness diagnostics:

| Fixture | Result | Model calls | Tokens | Tool executions | Band Status |
| --- | --- | ---: | ---: | ---: | --- |
| `notes_search_upgrade` | specs passed | 1 | 9,083 | 3 | within 7k-20k |
| `config_merge_upgrade` | specs passed | 8 | 70,541 | 14 | within 45k-100k |
| `workflow_rules_engine` | specs passed | 22 | 268,193 | 65 | over 90k-160k |
| `audit_log_upgrade` | specs passed | 20 | 185,550 | 31 | within 90k-220k |
| `plugin_registry_service` | specs passed with two-worker harness | 71 | 862,360 | 131 | over 350k-650k |
| `enterprise_billing_stress` | specs passed separately | 28 | 311,269 | 60 | under 450k-750k |

`plugin_registry_service` exposed two issues. First, the expensive ladder was
accidentally running with the main-tick default of one worker, so a large
decomposed task could consume all 24 ticks while the parent remained `running`.
The harness now reports worker count, defaults live benchmark fixtures to two
workers, and prints worker-team diagnostics when a task fails to reach
`needs_review`. Second, the passing two-worker run required a parent-validation
repair replan and exceeded the old large-task band, so its decomposition/replan
shape needs optimization before the band should be treated as stable.

Initial cost controls added after that run:

1. Parent-validation repair retries now continue through one focused same-slice
   repair task when the parent-review policy already classified the failure as
   `implementation_repair`, `validation_only`, or `same_slice`. This avoids a
   first retry model replan that previously expanded one failed validation into
   multiple extra repair tasks.
2. Worker-team memory packets now include at most three accepted prior results,
   cap long evidence lists, and truncate long evidence text while keeping
   `result_ref` traceability. This limits prompt growth for later slices in
   large worker teams.

Historical calibration notes: the first two early rungs
previously collapsed to the same compact fast path, so `csv_stats_cli` was
removed and `config_merge_upgrade` plus `audit_log_upgrade` were added between
the notes and workflow fixtures. The first live run of the original
`config_merge_upgrade` shape showed it was not usable as a 35k rung: it reached
616,389 tokens, looped in focused verification, and still failed 3 of 4 specs
when interrupted. That fixture has been redefined around nested overlay merge
behavior only, with profiles, environment interpolation, and schema validation
removed. A second run showed the code and CLI work finishing around 73k tokens,
but a documentation slice pushed the task above band, so the fixture is now
code-only and excludes README changes. A third run still routed through model
decomposition because the task text used the term `refactor`, which explicitly
disables compact routing, so the fixture title and task now describe the same
work as an upgrade. After adding missing `python_files = spec_*.py` pytest
collection settings to the new fixtures, `config_merge_upgrade` passed through
the compact route at 59,516 tokens. `audit_log_upgrade` was repaired by making
the query output shape explicit and passed at 210,555 tokens. Direct parent
validation was fixed to execute tests in the project repo path instead of the
ASEC state root; after that, `enterprise_billing_stress` passed at 589,001
tokens. The representative passing ladder now starts at `notes_search_upgrade`
around 10k tokens and ends at `enterprise_billing_stress` around 600k tokens.

Previous ladder run before the routing fix showed the gap clearly:

| Fixture | Result | Model calls | Tokens | Tool executions |
| --- | --- | ---: | ---: | ---: |
| `csv_stats_cli` | specs passed | 1 | 8,211 | 3 |
| `notes_search_upgrade` | specs passed | 18 | 180,406 | 32 |
| `workflow_rules_engine` | interrupted, specs failing | 27 | 275,033 | 48 |

## Main Diagnosis

1. Greenfield and medium upgrade tasks are over-decomposed for their actual size.
2. Each Codex CLI invocation has large fixed prompt/session overhead.
3. Deferred parent validation is correct, but late detection makes repairs costly.
4. Some intermediate slices run full parent specs even when their results are
   expected to fail until later slices complete.
5. Quality checks are too acceptance-test-centered. The greenfield fixture passed
   specs while placing package logic in `__init__.py`, which should count as a
   maintainability miss.

## Next Optimization Plan

### 1. Single-Worker First Path For Compact Tasks

Add a task-size policy before team-lead decomposition.

Compact tasks should run as one implementation worker plus one parent validation
step when all of these are true:

- Owned paths are small and cohesive.
- Acceptance criteria count is modest.
- The target is a library, CLI, script, or small app without multiple clear
  subsystem boundaries.
- No explicit operator requirement asks for parallel decomposition.

Expected effect:

- `greenfield_from_scratch`: reduce from roughly 36 calls to 3-8 calls.
- `substantial_upgrade`: reduce from roughly 19 calls to 5-10 calls when the
  existing codebase is small.

Implementation notes:

- Reuse the existing small bugfix direct path, but generalize it to
  `direct_compact_task`.
- Treat small single-package substantial upgrades as compact when they have one
  owned path, one or two repo-native test expectations, and bounded acceptance
  criteria. The Todo CLI fixture regressed when it decomposed into many tiny
  slices; its repo shape is better handled by one coherent worker.
- Keep parent validation as a separate graph node unless the worker already
  produced passing parent-spec evidence.
- Fall back to team decomposition after failed parent validation or broad scope.

### 2. Early Architecture/Quality Constraints

Add fixture and prompt-level quality gates for layout and maintainability.

For Python packages, greenfield tasks should require:

- Domain logic in a normal module such as `core.py`.
- CLI code in `__main__.py`.
- `__init__.py` limited to public exports and lightweight package metadata.
- Parent specs pass.

Expected effect:

- Prevents functionally passing but poorly structured code.
- May slightly increase tokens at first, but reduces repair churn caused by
  unclear module ownership.

### 3. Parent-Spec Failure Triage Before Replan

When parent validation fails, classify failing tests into focused repair targets
without a broad team-lead replan unless the failure spans unrelated concerns.

Preferred repair mapping:

- Import/API shape failure -> one API compatibility repair task.
- Assertion mismatch in one algorithm -> one algorithm repair task.
- CLI subprocess failure -> one CLI repair task.
- Multiple independent failures -> then replan.

Expected effect:

- Greenfield repair should append 1 focused task instead of 2-3 tasks plus a new
  validation slice when failures share one root cause.

### 4. Parent Validation Without Model When Specs Are Deterministic

For final validation tasks whose only required action is running known repo
commands, execute the test command directly through the supervised tool runner
and synthesize the validation result from the command artifact.

Status: implemented for worker-team tasks marked `validation_scope=parent`,
`verification_only=true`, and `estimated_writes=0`. The path records normal
worker runs, attempts, tool requests, worker results, local reviews, and team
task results, but records zero model invocation IDs for the validation attempt.

Constraints:

- Only for explicit validation-only parent tasks.
- Only for allowlisted repo-native commands from `test_expectations`.
- No code edits allowed in this path.
- Failed validation still produces normal parent-review/retry evidence.

Expected effect:

- Saves one or more model calls per task.
- Biggest impact on simple bugfix and final validation steps.

### 5. Smarter Intermediate Test Policy

Intermediate deferred-parent slices should not repeatedly run full parent specs
unless they changed a file that can reasonably satisfy the currently failing
specs.

Rules:

- Run focused local tests when available.
- If only parent specs exist, run them once per slice and compact failure output.
- Do not retry the same slice on unchanged parent failures that are explicitly
  deferred to later dependencies.

Expected effect:

- Reduces repeated worker tool rounds.
- Cuts long upgrade/greenfield retry loops.

### 6. Prompt Slimming After Call-Count Reduction

Only after call count is reduced, trim worker prompts further:

- Replace repeated role/process prose with a stable prompt contract ID.
- Send schema references by artifact ID where possible.
- Keep full tool traces in artifacts and include only deltas in model prompts.
- Preserve enough failure output for actual repair decisions.

Expected effect:

- Smaller gain than call-count reduction, but should reduce per-call overhead.

## Proposed Budget Gates

Budgets should apply to raw `project_activity.total_tokens`.

| Fixture | Target | Warning | Fail |
| --- | ---: | ---: | ---: |
| `simple_bug` | <= 10k | > 25k | > 50k |
| `substantial_upgrade` | <= 100k | > 200k | > 350k |
| `greenfield_from_scratch` | <= 150k | > 300k | > 500k |

These are initial gates for the current three fixtures. Once benchmark history
is persisted across runs, compare against rolling median and p90 by fixture kind.

## Implementation Order

1. Add `direct_compact_task` routing and tests. Extended to medium
   single-package upgrades.
2. Add Python package layout quality gates to the greenfield fixture.
3. Add deterministic parent-validation execution for validation-only tasks. Done.
4. Improve failed parent-spec triage to create one focused repair task when
   failures share a root cause.
5. Tighten intermediate deferred-parent test retry policy.
6. Re-run all three live benchmarks and update this document with new raw
   `project_activity` numbers.
