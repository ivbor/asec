# Interfaces

Interfaces are adapters between operators, tests, future APIs, or future UIs and the
application/domain layers.

They own input parsing, interface-specific validation, output formatting, and small
presentation helpers. They should not own workflow sequencing, model-provider details,
tool execution, SQL, or durable state transitions.

Current interface packages:

- `cli/`: the command-line interface.

Future API or UI surfaces should call the same app, graph, and domain services used by
the CLI instead of duplicating CLI command handlers.

## Start Here

- `cli/arguments.py`: top-level argument parser.
- `cli/registry.py`: command registration.
- `cli/core.py`: shared CLI context helpers.
- Domain-named CLI modules such as `cli/worker_runs.py`, `cli/review.py`, and `cli/tools.py`: presentation and command handlers only.
