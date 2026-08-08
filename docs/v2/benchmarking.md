# Benchmarking

Benchmarking moves into V2 because the MVP can now complete supervised work, but it is too slow to judge improvement by inspection.

Benchmark implementation is explicitly postponed until after 2-5 satisfactory dogfood iterations. The benchmark layer should measure a workflow that can already complete realistic worker-team cycles; otherwise the first metrics will mostly describe control-flow instability rather than project quality, speed, or maintainability.

A satisfactory iteration means the system starts from PM or approved task input, decomposes work through team leads, executes worker changes, handles local review/retry, preserves useful result evidence, and reaches an operator-visible acceptance point without manual repair of the control flow.

## Goal

Measure whether V2 makes the system faster, safer, and closer to the original `plan.md` graph.

## Initial Benchmarks

1. Regression coverage benchmark:
   - command: `.venv/bin/python -m pytest --cov=asec --cov-report=term-missing:skip-covered -q`
   - current floor: 88 percent for executing code, excluding prompt text dilution.

2. Worker-loop speed benchmark:
   - elapsed time per completed task.
   - model calls per completed task.
   - tool calls per completed task.
   - retry count per completed task.

3. Loop overhead benchmark:
   - number of operator gates per completed task.
   - number of top-level ticks per completed task.
   - number of small follow-up tasks created from one original task.

4. Maintainability benchmark:
   - files over configured line thresholds.
   - functions/classes over configured size thresholds.
   - modules with many responsibilities.
   - single-use abstractions, with removal or inlining recommendations when they are not graph nodes, tool boundaries, adapters, or public interfaces.
   - duplicated code candidates.
   - dead or legacy code indicators.

5. Drift benchmark:
   - number of accepted worker runs before drift review.
   - number of drift findings per sprint.
   - number of remediations accepted, rejected, or deferred.

## Benchmark Ownership

Engineering lead defines project benchmarks during initial scaffolding and revises them through operator-visible proposals.

Workers must run relevant regression benchmarks when they change code. They should not invent benchmark targets while executing a task.

## Acceptance Criteria

1. Benchmark definitions are persisted and auditable.
2. Benchmark history can be inspected from the CLI.
3. Worker result packages can reference benchmark evidence.
4. Engineering-lead review can request changes when required benchmark evidence is missing.
5. V2 speed improvements are measured against MVP baseline runs.
