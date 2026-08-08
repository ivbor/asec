# Storage Infrastructure

The storage package owns durable persistence infrastructure: database backend adapters, schema setup, and migrations.

Domain-specific persistence belongs inside the owning domain package. For example, planning SQL and repositories live under `asec/planning/storage/`, review SQL and repositories live under `asec/review/storage/`, and control SQL and repositories live under `asec/control/storage/`.

## Start Here

- `db.py`: backend selection, connection helpers, schema initialization, and transaction helpers.
- `postgres.py`: PostgreSQL adapter with SQLite-like repository interface.
- `migrations.py`: migration runner.
- `migration_steps/`: grouped schema changes.
- `schema.sql`: base schema used during initialization.

## Modules

`db.py`

- Selects the active database backend.
- Opens SQLite or PostgreSQL-compatible connections.
- Initializes schema and migration state.
- Provides transaction helpers.

`postgres.py`

- Wraps PostgreSQL connections behind the SQLite-like interface used by repositories.
- Translates placeholder syntax and a small set of SQLite compatibility queries.

`schema.sql`

- Contains the base schema applied during storage initialization.

`migrations.py`

- Applies migration steps.

`migration_steps/`

- Groups migration steps by schema area.

## Execution

Storage infrastructure executes during application startup, test setup, graph ticks, model invocation recording, tool execution, and every domain operation that reads or writes durable state.

## Boundaries

May call:

- Database adapter helpers.
- JSON serialization helpers.
- Runtime config for database paths and backend selection.

Must not contain:

- Graph routing decisions.
- Model prompts or provider calls.
- Worker execution loops.
- CLI formatting.
- Quality or planning decisions.
- Domain-specific SQL for domains that already own a `storage/` package.

## Refactor Direction

Keep backend adapters and migrations inside this package. Domain-specific SQL and repositories belong inside the owning domain so each module follows a local service/repository/SQL boundary instead of a central SQL dumping ground.
