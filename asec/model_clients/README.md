# Model Clients Domain

The model clients domain owns LLM provider boundaries, response classification, and invocation records.

## Start Here

- `base.py`: provider-neutral request, response, and client protocols.
- `codex_cli.py`: live Codex CLI subprocess client and timeout behavior.
- `dry_run.py`: deterministic test client.
- `errors.py`: model-specific error classification and guidance.
- `invocations.py`: durable invocation recording, artifacts, audit events, and trace events.
- `invocation_events.py`: broker event shape for invocation publishing.
- `token_usage.py`: deterministic token estimates used when providers do not report usage.

## Modules

`models.py`

- Owns model-client-domain create dataclasses for persisted invocation results.

`base.py`

- Defines provider-neutral model request, response, and client protocols.

`codex_cli.py`

- Calls the Codex CLI subprocess.
- Applies model-call timeout behavior.
- Returns raw model output in the shared response shape.

`dry_run.py`

- Provides deterministic model responses for tests and model-call tests.

`errors.py`

- Classifies model responses into discrete error classes.
- Maps each class to retry and resolution guidance.

`invocations.py`

- Persists model invocation results.
- Stores prompt, output, and stderr payloads as artifacts.
- Emits audit and trace events for each invocation.

`token_usage.py`

- Preserves provider-reported usage when available.
- Otherwise estimates prompt and completion tokens from serialized UTF-8 payloads
  at four bytes per token.
- Marks the record metadata with `token_usage_source: "estimated"`; estimates are
  for trends and budget statistics, not billing.

## Execution

This domain executes whenever a node or model-call test needs model output. Callers construct a `ModelRequest`, pass it through a `ModelClient`, classify the returned `ModelResponse`, and record the invocation result when durable inspection is needed.

## Boundaries

May call:

- Monitoring for artifacts, audit events, and trace events.
- Monitoring-domain repositories for invocation rows.
- Provider subprocess or API clients.

Must not contain:

- Graph routing decisions.
- Task state transitions.
- Prompt-domain business policy.
- Tool permission policy.

## Refactor Direction

Keep provider implementations small and interchangeable. Error classes and invocation records should remain shared infrastructure for all future model providers.
