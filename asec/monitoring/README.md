# Monitoring Domain

The monitoring domain owns durable observability records that make execution traceable after the fact.

## Start Here

- `events.py`: in-process event broker and envelopes.
- `audit.py`: durable audit events and artifact payload links.
- `runtime_logs.py`: structured runtime log rows and payload summaries.
- `artifacts.py`: large JSON payload storage.
- `logging_service.py`: optional development logging sidecar.
- `storage/repositories/`: persistence entrypoints for this domain.

## Modules

`artifacts.py`

- Stores and reads large JSON payloads.
- Provides shared timestamp helpers.

`audit.py`

- Records and lists audit events.
- Links audit event payloads to artifacts.

`events.py`

- Provides the in-process event broker and event envelope.

`runtime_logs.py`

- Records runtime log rows.
- Stores full runtime log payloads as artifacts.
- Summarizes tool and node arguments for inspection.

`logging_service.py`

- Runs the optional dev logging sidecar.
- Subscribes to the configured Redis log channel.
- Writes broker-delivered log messages to stdout and a configured file.

`storage/sql/`

- Stores monitoring-domain SQL statements for artifacts, runtime logs, model invocation records, and trace events.

`storage/repositories/`

- Exposes monitoring-domain persistence operations.

## Execution

This domain executes throughout the app: project creation, planning, worker execution, tool execution, graph ticks, model invocation recording, review, model-call test storage, and CLI inspection.

## Boundaries

May call:

- Its own `storage/repositories/` modules.
- Shared storage infrastructure for database connections and transactions.
- Config for root/state location.

Must not contain:

- Domain decisions.
- Graph sequencing.
- Model provider calls.
- Tool implementation.
- SQL outside the monitoring-domain storage package.

## Refactor Direction

Unify audit events, runtime logs, model invocation records, tool traces, and graph trace lookup behind consistent inspection paths without moving decision logic into monitoring. New monitoring-domain SQL should be added to `monitoring/storage/sql/`, not to global storage.
