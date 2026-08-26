# Testing Taxonomy

ASEC has one testing surface: `pytest` under `tests/`.

Tests may cover ordinary Python behavior, prompt contract checks, known model-like responses, mocked model-call paths, live model integrations, and model invocation persistence. None of those are a separate application domain.

## Code Behavior Tests

Code behavior tests verify deterministic Python behavior:

- domain state transitions
- storage adapters and repositories
- graph edges and node sequencing
- tool permissions and execution
- code intelligence providers
- CLI parsing and command handlers

These tests must not call a real model unless explicitly marked as live model tests.

## Prompt Contract Tests

Prompt contract tests inspect prompt files and fixture shape without calling a model.

They verify that prompt text still contains required contract markers and that model-call fixture inputs are structurally usable.

## Replay Response Tests

Replay response tests check saved outputs against known inputs.

```text
fixture input + saved output -> parser/scorer -> pass/fail + model error classification
```

They do not call a model. They answer whether known good and known bad response records are still interpreted correctly.

## Dry-Run Model-Call Tests

Dry-run model-call tests use a fake deterministic model client.

```text
fixture input -> fake model client -> synthetic response -> parser/scorer/storage -> pass/fail
```

They test request construction, runner control flow, response handling, error classification, and invocation recording without using a live provider.

## Live Model Integration Tests

Live model tests call a real model provider.

They are integration tests, like optional third-party provider tests for LSP, embeddings, or other external systems. They must be opt-in because they depend on provider availability, credentials/configuration, latency, and cost.

Live model tests keep compact JSON records under `tests/model_calls/records/live/<role>/<run_name>/`. Verbose process transcripts are written under ignored `.asec/artifacts/live-model-transcripts/<role>/<run_name>/` and linked from the compact record through `transcript_ref`, so committed records stay useful without carrying large provider/debug text.

## Invocation Persistence Tests

Invocation persistence tests verify output-side observability for model calls.

```text
model response + invocation metadata -> invocation row + artifacts + trace/audit events
```

They are not prompt-quality tests. They check that outputs from model-call paths are recorded and inspectable.

## Product Scenario Tests

Product scenario tests verify useful-work outcomes, not internal node success. They use
bounded repo-task scenarios such as refactoring one module, adding regression coverage,
fixing a failing test, implementing a small feature slice, or improving bounded error
handling. These tests should assert observable evidence: changed files, verification
commands, acceptance-criteria coverage, or a structured blocker. See
`docs/refactor/product-validation-plan.md`.

## Ownership

- `tests/` owns all pytest modules.
- `tests/model_calls/records/replay/` owns saved response records used by replay response tests.
- `tests/model_calls/records/live/` owns compact generated live run records; ignored `.asec/artifacts/live-model-transcripts/` owns full live process transcripts.
- `tests/model_calls/fixtures/` owns model-call input fixtures grouped by role.
- `tests/model_calls/` owns reusable model-call execution helpers and deterministic output checks.
- `tests/policies/test_product_scenarios.py` owns the initial useful-work scenario
  contract tests.
- `tests.prompt_contracts.checks` owns reusable prompt and output contract checks for prompt-contract and model-call tests. Runtime prompt registration assumes prompts have already been validated by the development/test process.
- Runtime domain code must not depend on `tests.model_calls`.
