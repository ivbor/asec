# CLI Interface

The CLI package contains command registration and command handlers for `asec`.

Expected shape:

- `asec/cli.py` builds the top-level parser and wires command groups.
- `registry.py` separates public workflow commands from detailed debug commands.
  Detailed commands are registered only under `debug`.
- Command-group modules register argparse subcommands.
- Handler modules contain CLI-specific output formatting and call domain services.
- Shared setup, database connections, serial case execution, model calls, and tool
  execution belong outside the CLI package.
- Public execution goes through `asec execute`; detailed case controls live under the
  explicit debug namespace while the API and MCP expose the same serial case contract.

Cleanup direction:

- Keep the top-level command surface small.
- Do not reintroduce a second public scheduler or worker-dispatch loop.
- Move operator/debug-heavy commands behind explicit debug or admin namespaces.
- Keep handlers thin enough that future API/UI interfaces can reuse the same services.
- Do not add new package-root CLI helper modules.
