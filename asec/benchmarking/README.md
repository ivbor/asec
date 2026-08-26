# Benchmarking Domain

The benchmarking domain reports project-level measurements derived from
persisted execution evidence. It is a supporting read-only module, similar to
monitoring: it observes the workflow but does not execute commands, change
graph state, or decide whether a result passes a gate.

## Start Here

- `metrics.py`: builds an observed project benchmark snapshot.
- `__init__.py`: public interface for application and API callers.

## Current Measurements

The snapshot currently includes:

- worker-run totals grouped by status;
- accepted runs with and without recorded code changes;
- model and tool activity accumulated before acceptance;
- changed lines and average time to acceptance.

Values are derived from worker-run records and accepted-change cost reports.
Missing evidence remains represented by the underlying cost-report fields; the
benchmark layer does not infer or silently replace unavailable measurements.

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
