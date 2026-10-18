# CLI Interface

The CLI package contains command registration and command handlers for `asec`.

Expected shape:

- `asec/cli.py` builds the top-level parser and wires command groups.
- `registry.py` separates public workflow commands from detailed debug commands.
  Detailed commands are registered only under `debug`.
- Command-group modules register argparse subcommands.
- Handler modules contain CLI-specific output formatting and call domain services.
- Shared setup, database connections, orchestration, model calls, tool execution, and
  graph transitions belong outside the CLI package.
- `server tick/run --execute-planning-models` is the explicit operator switch for live
  architecture-council, engineering-lead, and sprint-planning model calls.
- `server run --dispatch-workers` uses the background async worker dispatcher by default.
- `server tick --dispatch-workers` uses immediate async worker dispatch for a one-shot
  tick; supervised tool execution remains enabled unless `--allow-direct-edits` is set.
- Direct synchronous dispatch is kept in the debug worker dispatch command and in the
  lower-level runtime/API compatibility path, not as a public server CLI flag.

Cleanup direction:

- Keep the top-level command surface small.
- Move operator/debug-heavy commands behind explicit debug or admin namespaces.
- Keep handlers thin enough that future API/UI interfaces can reuse the same services.
- Do not add new package-root CLI helper modules.
