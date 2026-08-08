# Architecture Migration Plan

This plan turns `docs/refactor/architecture-migration.md` into ordered implementation passes.

The migration should stay incremental: one domain or layer at a time, with import cleanup, docs, focused tests, full tests, and coverage after each pass.

## Guardrails

1. Do not move multiple unrelated domains in one pass.
2. Do not introduce compatibility wrappers without a removal target.
3. Do not split a file only by size; split by domain responsibility or layer responsibility.
4. Do not move SQL away from storage until the owning module repository/table gateway is ready.
5. Keep graph nodes explicit and small.
6. Prefer tests that exercise existing behavior before and after structural moves.

## Stage 1: Finish Package-Root Reduction

Goal: make the package root mostly entrypoints and shared runtime contracts.

Move or retire:

- `app.py`
- `config.py`
- `constants.py`
- `models.py`

Target shape:

```text
asec/runtime/
  app.py
  config.py
  constants.py

asec/graph/
  main/
  subgraphs/
  runner.py
```

Acceptance criteria:

- No package-root architecture implementation files remain.
- Package root keeps only `__init__.py`, `__main__.py`, and current public entrypoints.
- `asec/README.md` reflects the real tree.
- Full test suite passes.

## Stage 2: Runtime Module

Goal: make runtime setup interface-neutral.

Status: implemented. Runtime setup now lives under `asec/runtime/`; the unused `workflows/` wrapper package was removed. Server-tick execution is owned by `asec.graph.main`. The package-root model aggregator was removed; create/update models now live in domain-local `models.py` modules.

Create:

```text
asec/runtime/
  README.md
  app.py
  config.py
  constants.py
  module.py
```

Responsibilities:

- config construction
- runtime directory setup
- database backend selection inputs
- application context
- shared constants only when they truly cross domains

Acceptance criteria:

- Runtime callers import runtime context instead of root `app/config`.
- Domain modules import runtime config through `asec.runtime.config`.
- Constants are reviewed: domain-specific constants move later with their domain layer.

## Stage 3: Domain Layering

Goal: reshape grouped domains into service/repository/provider/table-gateway layers.

Suggested order:

1. `control/`
2. `planning/`
3. `review/`
4. `worker/`
5. `tools/`
6. `model_clients/`
7. `code_intelligence/`
8. `monitoring/`

For each domain, introduce only the layers that are justified:

```text
module.py
service.py
repository.py
orm.py
models.py
providers/
interfaces/
```

Acceptance criteria for each domain:

- README names the layer files and execution path.
- Graph and interface callers use service/module entrypoints where practical.
- Persistence operations sit behind repository/table-gateway boundaries.
- Provider adapters are replaceable behind small contracts.
- No circular imports.

## Stage 4: Persistence Ownership

Goal: move from global SQL/repository buckets to domain-local persistence where useful.

Keep in `asec/storage/`:

- database adapters
- migrations
- base schema initialization until module-discovered migrations are designed
- shared backend compatibility helpers

Move gradually into domains:

- domain-specific row mapping
- domain-specific table gateways
- domain-specific persistence methods
- domain-specific query text

Acceptance criteria:

- Domain services do not embed SQL.
- Domain repositories/table gateways own domain persistence.
- Storage remains backend infrastructure, not a dumping ground for all queries forever.

## Stage 5: Graph And Workflow Consolidation

Goal: make execution flow traceable through graph and subgraph packages.

Move or retire:

- root server-tick implementation module. Done.

Status: partially implemented. Main tick execution now lives in `asec/graph/main/tick.py`, graph-main result types live in `asec/graph/main/results.py`, worker-review tick behavior lives in `asec/graph/main/review_actions.py`, and the old package-root server-tick implementation module has been removed.

Target:

```text
asec/graph/
  main/
  subgraphs/
  runner.py
  module.py
```

Acceptance criteria:

- Main execution path is visible as graph nodes and edges. Done for current server tick.
- Worker-team loops stay inside worker-team subgraphs.
- Orchestrator compatibility wrappers are removed.
- Trace events cover graph start, node start, node finish, edge handoff, subgraph start, and subgraph finish.

## Stage 6: Compatibility Cleanup

Goal: remove transitional wrappers and stale docs.

Acceptance criteria:

- No obsolete import paths remain.
- No root compatibility modules remain without a reason.
- Docs match the filesystem.
- Full test suite and coverage pass.

## Per-Pass Verification

Every migration pass must verify at the smallest useful scope first, then widen verification when the change crosses boundaries.

Required verification:

1. Run focused tests for the changed domain.
   - Examples: `tests/worker`, `tests/graph`, `tests/model_calls`, `tests/storage`.
   - If the pass only changes docs or test layout, run the closest documentation/layout tests plus the affected test domain.
2. Run full coverage when the change crosses domain boundaries.
   - Required for import moves, shared storage changes, graph/control-flow changes, test harness moves, model-client changes, and any change touching more than one runtime domain.
   - Use `--cov=asec` so prompt text does not dilute executable-code coverage.
3. Report coverage from the full run whenever full coverage was run.
4. Report what was implemented.
5. Report what was not implemented or intentionally deferred.
6. If verification cannot be run, report the exact command that failed or was skipped and why.

Every migration pass should report:

1. What moved or changed.
2. What imports were updated.
3. What docs were updated.
4. Focused tests run.
5. Full tests/coverage run, if required.
6. Coverage result, if measured.
7. What was implemented.
8. What remains unimplemented.

## Immediate Next Passes

Current dogfood and refactor findings:

1. Worker-generated code still needs stronger maintainability and readability pressure. The current prompts and review flow can produce working changes that are too small, too mechanical, or insufficiently shaped for long-term comprehension.
2. Worker and team-lead prompts should explicitly prefer readable structure, clear module boundaries, direct naming, bounded helper extraction, and removal of unhelpful single-use abstractions.
3. Parallel worker execution currently uses thread-based dispatch. That was adequate for subprocess-backed model/tool execution, but the system now needs an async execution path so worker teams, model calls, tool runs, locks, and trace events can be coordinated without making the control loop harder to reason about.
4. The latest fresh dogfood pass proved the PM-to-worker path can run from a clean project, but it also exposed a result-reporting gap: final synthesis can claim detailed findings in model output while persisted worker artifacts retain only compact notes.
5. The latest dogfood proposals were bounded and useful, especially around domain-layout tests, model-call taxonomy enforcement, model-call helper deduplication, output-check helper consolidation, invocation failure classification, and skipped-live-test clarity.
6. Architecture drift review and benchmarking remain important, but they should not be implemented immediately. They need real workflow evidence from at least 2-5 satisfactory dogfood iterations with completed code changes, local review, retries, and final acceptance.

Immediate priorities:

1. Update worker, team-lead, and engineering-lead prompts for maintainability and readability.
   - Require changes to leave code easier to navigate than before.
   - Require workers to explain file/module placement when creating or moving code.
   - Require workers to prefer cohesive modules over scattered helpers.
   - Require workers and reviewers to flag low-value single-use functions, vague names, excessive option surfaces, mixed responsibilities, and hard-to-trace execution flow.
   - Keep the prompt focused on actionable code quality, not version or phase labels.
2. Fix worker result persistence/reporting.
   - Preserve structured execution notes, findings, proposed follow-up tasks, and deferred themes when the model output contains them.
   - Ensure CLI/server inspection shows enough detail for the operator to decide whether to accept, request changes, or promote follow-up tasks.
   - Add regression tests using the dogfood-shaped result where synthesis details must not be dropped.
3. Strengthen immediate dogfood findings in tests.
   - Tighten `tests/test_domain_layout.py` around documented domain exceptions and stale test-domain detection.
   - Keep model-call tests under `tests/model_calls`.
   - Make dry-run, replay, invocation, and live model-call test categories explicit through folder names and assertions.
   - Add targeted tests for invocation failure classification and skipped live-model behavior.
4. Plan and implement async worker-team dispatch.
   - Keep subprocess-backed model/tool execution behind clients/adapters.
   - Introduce async orchestration around worker teams, internal worker tasks, model-call timeouts, tool-call timeouts, lock acquisition, and trace emission.
   - Preserve deterministic gates and existing storage contracts during the transition.
   - Avoid changing the graph semantics while changing the execution mechanism.
5. Defer architecture drift review and benchmarking until the system has completed 2-5 satisfactory dogfood iterations.
   - A satisfactory iteration means the system starts from PM or approved task input, decomposes work, executes worker changes, handles local review/retry, records useful evidence, and reaches an operator-visible acceptance point without manual repair of the control flow.
   - Drift and benchmark work resumes after those iterations provide enough baseline evidence to measure meaningful behavior.
