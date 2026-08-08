# Runtime Domain

The runtime domain owns interface-neutral application setup.

It builds configuration, selects database settings, prepares runtime directories, and exposes the application context used by CLI handlers, graph entrypoints, tests, and future interfaces.

## Files

- `app.py`: application context and graph/server entrypoint helpers.
- `config.py`: root resolution, TOML settings, database backend selection, and runtime directory setup.
- `constants.py`: cross-domain constants that have not yet moved to domain-local modules.
- `module.py`: small domain wiring surface for callers that need a runtime context.

Runtime code may call storage adapters and graph entrypoints. It must not own domain business rules, SQL query text, CLI parsing, model prompts, or tool execution policy.

## Start Here

- `config.py`: resolve roots, load TOML settings, select database backend, and prepare runtime paths.
- `app.py`: build the shared application context used by CLI, server ticks, tests, and future interfaces.
- `module.py`: small wiring surface for callers that need a context without knowing runtime setup details.
- `constants.py`: cross-domain constants that have not yet moved to narrower domain modules.
