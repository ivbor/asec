# ASEC Roadmap

## Current foundation

ASEC executes one durable serial case at a time: `inspect → implement → verify`,
with `repair` available only when runtime evidence requires it. The benchmark
ladder and the RAG insurance live case are the release gate for changes to this
execution path.

## Operating rules

1. Keep the serial case contract small; add projections, not orchestration schemas.
2. Treat every optimization as a measured benchmark experiment with a quality gate.
3. Collect model-selection observations before introducing learned selection.
4. Refactoring is continuous maintenance, not a rewrite milestone.
5. A phase is complete only when its API/UI contract, focused tests, and relevant live benchmark gate pass.

## Phase 1 — Observable local control plane

**Goal:** make a completed or running case understandable without database inspection.

- Finish the local dashboard: case selection, collapse state, attempts, model/tool/result evidence.
- Render diffs and visual artifacts directly; add prompt/output views for model calls.
- Add filtering, URL-addressable selected case/node, refresh/polling, loading/error/empty states, and accessibility.
- Add browser interaction tests for selection, collapse, and evidence inspection.

**Exit gate:** an operator can diagnose an inspect/implement/failed-verify/repair/passed-verify run entirely in the dashboard.

## Phase 2 — Token and latency efficiency

**Goal:** reduce cost without decreasing verified completion rate.

- Establish per-fixture baselines: tokens, elapsed time, model calls, tool calls, repair count, verifier result, and brief-audit score.
- Optimize prompt/context selection, tool-round budgets, context reuse, targeted verification, and repair failure slicing.
- Prefer the cheapest configuration that meets the quality threshold; retain full evidence for regressions.
- Maintain representative ladder levels rather than many near-duplicate tasks.

**Exit gate:** each accepted optimization improves a declared metric and does not regress hard live benchmarks or completion-quality thresholds.

## Phase 3 — Model and effort selection

**Goal:** select model and reasoning effort proportionally to observed task difficulty.

- Preserve the current explicit heuristic and log every selection, candidate alternatives, estimated difficulty, cost, duration, and verified outcome.
- Define selection experiments with holdouts across the benchmark ladder.
- Add safe autoswitch rules only for bounded transitions: escalation after evidence-backed failure; de-escalation for low-risk, low-complexity work.
- Build a learned selector only after enough comparable successful and failed runs exist; keep heuristic fallback and operator override.

**Exit gate:** autoswitch beats the fixed baseline on cost/latency at equal-or-better verified completion, with explainable per-run decisions.

## Phase 4 — Product-quality frontend

**Goal:** turn the local dashboard prototype into the primary operator interface.

- Apply a coherent visual system and responsive layout.
- Add evidence search and case/attempt/model/tool filters.
- Make visual evidence first-class: screenshots, diffs, heatmaps, overlays, and structured visual-analysis findings.
- Add operator controls only where the serial case contract permits them: step, stop, and explicitly surfaced approvals.

**Exit gate:** regular benchmark diagnosis and operator intervention can be done through the UI with browser-tested flows.

## Continuous lane — Refactoring and deletion

Run after every one or two feature slices, and before a release benchmark:

- Delete unreachable compatibility paths, stale schemas, obsolete docs, and superseded tests.
- Collapse duplicated projections and endpoint-specific adapters into stable read models.
- Enforce net code reduction for cleanup slices.
- Run static search for retired architecture terms, focused tests, full collection, and the hard live benchmark after material runtime changes.

## Near-term order

1. Finish dashboard evidence rendering and browser tests.
2. Capture an immutable benchmark baseline from the current ladder.
3. Run measured token/latency optimization experiments.
4. Expand selection telemetry and evaluate bounded heuristic autoswitching.
5. Begin learned selection only when the collected dataset supports a trustworthy comparison.
