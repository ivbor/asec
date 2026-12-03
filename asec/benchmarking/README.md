# Benchmarking Domain

The benchmarking domain reports project-level measurements derived from
persisted execution evidence. It is a supporting read-only module, similar to
monitoring: it observes the workflow but does not execute commands, change
graph state, or decide whether a result passes a gate.

## Start Here

- `metrics.py`: builds an observed project benchmark snapshot.
- `brief_audit.py`: normalizes an independent, read-only assessment of delivery
  against a live benchmark's original client brief.
- `__init__.py`: public interface for application and API callers.

## Current Measurements

The snapshot currently includes:

- worker-run totals grouped by status;
- accepted runs with and without recorded code changes;
- model and tool activity accumulated before acceptance;
- worker model activity grouped by tool round and worker run;
- model-selection calibration grouped by suggested tier, effort, and selected
  model;
- changed lines and average time to acceptance.

Values are derived from worker-run records and accepted-change cost reports.
Missing evidence remains represented by the underlying cost-report fields; the
benchmark layer does not infer or silently replace unavailable measurements.

Worker-round metrics are derived from model invocation metadata written during
worker tool-loop execution. They expose round count, total worker-round tokens,
maximum single-round tokens, and per-worker-run totals so live benchmark output
can identify expensive worker turns without ad hoc database inspection.

Model-selection calibration is derived from model invocation metadata written by
the model-selection helper. It reports coverage for invocations with selection
metadata, then groups observed tokens, duration, failures, and retryable errors
by `model_tier`, `reasoning_effort`, and `selected_model`. It is an inspection
report for tuning the deterministic selector, not an automatic policy update.
The expected later evolution is an optional ML-based recommender once there is
enough local history to learn from real outcomes. Until that data exists, and as
the fallback even after ML is introduced, deterministic rules remain the source
of truth for explainable model and effort selection.

For live ladder runs, an independent read-only reviewer runs after the
deterministic verifier passes. It records completion evidence against the
original brief, including missing or only partial requirements. This is an
observational measure, not a quality gate: deterministic tests remain the
pass/fail signal until several audits establish a useful score threshold.
Temporary live worktrees must be audited before cleanup; removed historical
worktrees cannot be backfilled honestly.

Set `ASEC_LIVE_BENCHMARK_REPORT=/path/to/report.json` when running the live
ladder to retain its deterministic result, token record, and brief audit after
pytest cleans its temporary worktree.

## Execution

Interfaces request a snapshot when an operator opens the benchmark view or API
endpoint. The module performs bounded reads through existing domain services
and returns a JSON-compatible structure. It does not run a coverage command or
other external benchmark during a request.

## Boundaries

May call:

- monitoring cost-report services;
- worker repositories through their public read APIs;
- shared database connection infrastructure.

Must not contain:

- graph transitions or task decisions;
- model or tool execution;
- raw SQL outside domain storage repositories;
- acceptance thresholds or policy enforcement.

## Known Limitations

Benchmark history is currently not persisted. The snapshot describes the
current accumulated evidence and is suitable for inspection, but trend
comparison and mandatory benchmark floors remain future work after satisfactory
dogfood iterations establish stable baselines.
