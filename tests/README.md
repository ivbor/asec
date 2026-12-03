# Tests

ASEC tests cover both ordinary code behavior and model-facing behavior.

## Code Behavior Tests

These verify deterministic Python behavior such as storage, graph execution, tools, workers, planning, review, and CLI parsing.

## Domain Layout

Runtime tests are grouped to match the `asec` package domains, so a single domain can be tested quickly:

- `tests/core/`: app context and local development infrastructure.
- `tests/control/`: projects, tasks, approvals, capabilities, ownership, and state gates.
- `tests/planning/`: requirements, architecture, sprint planning, sprint tasks, task packaging, and team boundaries.
- `tests/review/`: architecture reviews, engineering-lead behavior, code audits, merge readiness, failure triage, reconciliation, and post-merge validation.
- `tests/code_intelligence/`: code maps, context assembly, symbols, embeddings, ctags, and LSP providers.
- `tests/model_clients/`: model clients, model errors, invocation persistence, and invocation events.
- `tests/monitoring/`: audit events, local events, runtime logs, and observability persistence.
- `tests/storage/`: database selection, migrations, adapters, and repositories.
- `tests/tools/`: tool contracts, permissions, locks, and execution.
- `tests/worker/`: worker execution, dispatcher, subloops, teams, and worker records.
- `tests/graph/`: graph runner, main graph nodes, and worker-team subgraph nodes.
- `tests/interfaces/`: CLI parsing and command handlers.
- `tests/tracing/`: trace context and recorder behavior.
- `tests/integration/`: cross-domain orchestration and phase integration checks.
- `tests/prompt_contracts/`: prompt seed contract checks and reusable model-output validators used by model-call tests.

Domain layout exceptions are explicit:

- `asec/runtime` is tested under `tests/core/` because runtime owns app context, config, and bootstrap behavior rather than a product workflow domain.
- `tests/model_calls/` is test-only infrastructure for model-call fixtures, replay records, dry-run records, live records, execution helpers, and deterministic output checks. It is not a runtime `asec` package domain.
- `asec/prompt_contracts` is tested under `tests/prompt_contracts/`, but those helpers are also shared by `tests/model_calls/`, so prompt contracts are treated as prompt-test infrastructure rather than a strict runtime-domain folder in the layout guard.

Fast examples:

```bash
.venv/bin/python -m pytest tests/planning -q
.venv/bin/python -m pytest tests/worker -q
.venv/bin/python -m pytest tests/model_calls -q
```

## Core Gates

The suite is moving toward explicit gates. During the transition, markers are
registered in `pyproject.toml` and broad markers are applied automatically from
test paths in `tests/conftest.py`. Add explicit markers to individual tests when
path-level classification is too coarse.

Fast local gate:

```bash
.venv/bin/python -m pytest -m "unit or contract" -q
```

Execution-kernel cutover gate:

```bash
make test-collect
make kernel-contracts
```

Core gate:

```bash
.venv/bin/python -m pytest -m "unit or contract or integration or replay_model or dry_run_model" -q
```

Product gate:

```bash
.venv/bin/python -m pytest -m product -q
```

GUI gate:

```bash
.venv/bin/python -m pytest -m gui -q
```

Provider gate:

```bash
ASEC_RUN_LIVE_MODEL_TESTS=1 .venv/bin/python -m pytest -m live_model
```

Backend gate:

```bash
docker compose exec -T asec python -m pytest --asec-db-backend=postgres -m postgres
```

Live model, backend, broad product, and other slow tests stay outside the fast
local gate unless explicitly selected.

## Model-Call Tests

These verify prompt text, known response records, mocked model-call paths, live model integrations, and model invocation persistence.

Model-facing test helpers live under `tests/model_calls/`. They are pytest support code, not a product runtime domain.

## Model-Call Layout

- `tests/model_calls/fixtures/<role>/`: human-maintained model-call inputs.
- `tests/model_calls/records/replay/<role>/`: committed known model outputs used by replay tests.
- `tests/model_calls/records/dry_run/<role>/<run_name>/`: generated outputs from mocked model clients.
- `tests/model_calls/records/live/<role>/<run_name>/`: compact generated outputs from real model calls.
- `tests/model_calls/execution_helpers/`: pytest helpers that build requests and route records.
- `tests/model_calls/output_checks/`: deterministic output checks.

## Mode Boundaries

`dry-run` tests validate client request construction and model-call plumbing with mocks. They read inputs from `fixtures/<role>/`, write generated JSON records to `records/dry_run/<role>/<run_name>/`, and also exercise invocation persistence when the execution helper records a model-call result.

`replay` tests validate model outputs. They read inputs from `fixtures/<role>/` and committed output records from `records/replay/<role>/`. They do not call a model and should not write records.

`invocation` tests validate result saving. They write and inspect SQLite rows, artifacts, audit events, and trace events for model invocation results. Invocation data is runtime persistence, not a fixture tree.

`live` tests call a real model provider. They read inputs from `fixtures/<role>/`, write compact generated JSON records to `records/live/<role>/<run_name>/`, and persist invocation rows/artifacts. Verbose live process transcripts are written to ignored `.asec/artifacts/live-model-transcripts/<role>/<run_name>/` and linked from the compact record through `transcript_ref`. Live tests are optional integration tests and must remain explicitly gated.

## Naming Rule

Fixture filenames describe input scenarios. Replay record filenames describe known output records. Dry-run and live record directories describe generated run names.
