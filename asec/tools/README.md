# Tools Domain

The tools domain owns supervised tool requests, permission classification, lock coordination, execution, and result records.

## Start Here

- `executor.py`: public facade for supervised tool lifecycle calls.
- `tool_requests.py`: create, validate, approve, and inspect tool requests.
- `tool_runner.py`: run admitted requests with gates, locks, logging, traces, and result persistence.
- `execution.py`: dispatch built-in tool behavior.
- `adapters/`: one file per concrete built-in tool.
- `dependency_graph.py`: declares required tool dependencies, optional providers, and dependency resolution results.
- `permissions.py`, `schemas.py`, `registry.py`, and `locks.py`: request classification and coordination.
- `storage/repositories/`: persistence entrypoints for this domain.

## Modules

`models.py`

- Owns tool-domain create dataclasses for supervised tool requests.

`schemas.py`

- Validates arguments for supported tool requests.

`registry.py`

- Lists supported tool names and their execution metadata.

`dependency_graph.py`

- Models tool prerequisites as inspectable nodes and edges.
- Resolves reported dependency state into blocked or satisfied execution readiness.
- Supports provider relationships such as `container_runtime` or `local_process_server` satisfying `local_server`.

`permissions.py`

- Classifies tool requests into permission classes.
- Marks requests that require approval or are denied by default.

`locks.py`

- Acquires, releases, and expires execution locks.
- Emits trace events for lock lifecycle changes.

`executor.py`

- Provides the stable public facade for supervised tool APIs.
- Re-exports request lifecycle and execution lifecycle functions for existing callers.

`tool_requests.py`

- Creates and approves tool requests.
- Applies schema, permission, and lock-key classification at request time.
- Exposes trace and summary inspection helpers.

`tool_runner.py`

- Runs admitted tool requests.
- Applies readiness gates, locks, artifact/result persistence, audit events, traces, runtime logs, and stale code-intelligence marking.
- Delegates concrete tool behavior to `execution.py`.

`execution.py`

- Dispatches built-in tools after the supervised request lifecycle has admitted them.
- Owns execution helper policy shared by request creation and result classification.
- Marks edited paths stale for code-intelligence refresh after successful writes.

`adapters/`

- Contains one file per built-in tool: `dry_run.py`, `read_file.py`, `list_files.py`, `write_file.py`, `edit_file.py`, `git_status.py`, `test_command.py`, and `code_intelligence_query.py`.
- Keeps concrete filesystem, subprocess, and code-intelligence query behavior out of the lifecycle coordinator.
- Provides `command_runner.py` for subprocess-backed tool adapters.
- Provides `browser_automation.py` for approval-gated GUI validation using dependency-graph readiness, screenshot/diff/heatmap artifact contracts, and per-viewport scoring.
- Provides `visual_analysis.py` for read-only interpretation of supplied visual evidence into repair-oriented findings.
- Keeps navigation outputs bounded; for example `list_files.py` skips runtime/vendor/cache directories and truncates large listings.

`results.py`

- Provides the structured tool execution result shape.

`views.py`

- Shapes tool request rows, result rows, approvals, audit events, and summaries into dictionaries for CLI/API-style callers.
- Keeps presentation payload construction out of the lifecycle coordinator.

`telemetry.py`

- Records tool request runtime logs, permission-decision traces, tool execution traces, and execution runtime logs.
- Keeps trace/log payload construction out of the lifecycle coordinator.

`storage/sql/`

- Stores tool-domain SQL statements for requests and results.

`storage/repositories/`

- Exposes tool-domain persistence operations.

## Execution

This domain executes during worker tool loops, manual/debug tool commands, and future graph-owned tool calls. Callers create a tool request, validate permissions and scope, acquire locks for write-sensitive paths, run the implementation, then persist the result.

## Boundaries

May call:

- Its own `storage/repositories/` modules for tool requests and results.
- Control-domain lock repositories through `locks.py`.
- Shared storage infrastructure for database connections and transactions.
- Monitoring for audit, trace, runtime log, and artifact records.
- Control state gates for task readiness.
- Code intelligence stale-path markers after writes.

Must not contain:

- Worker task decomposition.
- Graph routing decisions.
- Model provider calls.
- Business-domain planning or review policy.
- SQL outside the tool-domain storage package.

## Refactor Direction

Keep tool contracts and execution adapters modular so future interfaces can use the same supervised tool lifecycle without going through CLI-specific code. New tool-domain SQL should be added to `tools/storage/sql/`, not to global storage.

Frontend tool integration is checked through concrete worker fixtures rather
than generic availability alone. The current picture-to-frontend fixture,
`frontend_from_reference_image_tool_chain`, is a tool-choice harness: it
requires `frontend_plan` followed by `visual_analysis` before edits or browser
validation. A real frontend implementation or repair task with actual visual
assets and task-specific acceptance criteria still needs to be added. Separate
canaries cover browser validation through `browser_automation` and
supplied-evidence analysis through `visual_analysis`.
