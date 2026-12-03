# ASEC

ASEC is a local, single-user control plane for supervised software-engineering
agents. A case takes one explicit serial path:

```text
inspect → implement → verify → repair (only when verification has evidence of failure)
```

It provides:

1. Local SQLite state for projects, tasks, cases, model invocations, approvals,
   traces, artifacts, and logs.
2. A CLI, local HTTP API/dashboard, and MCP server.
3. Supervised Codex CLI and Claude CLI model adapters.
4. Evidence-based verification and bounded repair runs.
5. A tool approval lifecycle, path ownership checks, and audited tool requests.
6. Benchmark fixtures and observed run metrics.
7. A safe plugin discovery contract for locally installed tool extensions.

The old nested graph, worker-team, and subloop runtime has been removed. The
current runtime intentionally favors a small, inspectable decision graph over
additional orchestration layers.

## Development Setup

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest
```

Optional Docker-based development infrastructure is available:

```bash
docker compose up --build
```

The compose environment is optional for development. A normal self-hosted
installation uses SQLite under `.asec/`; when configured, ASEC can use the
PostgreSQL adapter instead.

## Local Usage

Run a task against a repository through the serial decision graph.  A declared
verifier is required for a live run, so the case can progress through
`inspect → implement → verify → repair` and stop only on evidence:

```bash
python -m asec execute \
  --repo-path /path/to/repo \
  --task "Implement the requested change" \
  --test "python -m pytest"
```

Use `--prepare-only` to create the case and run only its initial inspection;
it does not need `--test` or dispatch a live worker.  `--max-ticks` bounds the
number of serial choices (default: 8).
Use `--model <model-id>` to pin every live Codex CLI invocation launched by the command to a specific model, for example `--model gpt-5-codex`.
Use `--provider claude` to run the same supervised serial case loop through a
locally authenticated Claude CLI instead.

Installed local tool plugins can be inspected without enabling them:

```bash
asec plugin discover
```

Plugin descriptors must still enter the custom-tool registry and pass the
normal operator approval lifecycle before execution. See `docs/plugin-sdk.md`.

Start the local dashboard/API after initializing a repository:

```bash
python -m asec init
python -m asec api serve
```

Open `http://127.0.0.1:8765/` to inspect cases, stages, model calls, tool
requests, artifacts, traces, and logs. The default server binds to loopback.

The benchmark ladder records pass/fail status, duration, model invocations,
tool requests, changed-file counts, and task-brief audit evidence. Run the
offline fixture checks with:

```bash
.venv/bin/python -m pytest tests/product/test_benchmark_task_fixtures.py tests/benchmarking/test_metrics.py
```

## Test Modes

Local pytest runs default to SQLite and should be run from the host:

```bash
.venv/bin/python -m pytest
```

Runtime database selection defaults to `auto`: it uses PostgreSQL when the
driver and server are available, otherwise it falls back to SQLite. Set
`ASEC_DATABASE_BACKEND=postgresql` to require PostgreSQL. PostgreSQL pytest
runs are explicit and must run inside the dev container. They use the separate `asec_test` database and reset its schema per test:

```bash
docker compose exec -T asec python -m pytest --asec-db-backend=postgres
```

ASEC does not treat model-call checks as a separate test category outside pytest. Prompt contract checks, replay response checks, dry-run model-call checks, live model integration checks, and invocation persistence checks all live under `tests/`. See `docs/refactor/testing-taxonomy.md`.

Runtime state is stored in `.asec/`. Runtime settings live in `.asec/config.toml`; `asec init` creates a local embedding default:

```toml
[embeddings]
provider = "local"
```

OpenAI-compatible embedding endpoints can be enabled explicitly:

```toml
[embeddings]
provider = "openai_compatible"
endpoint = "https://example.test/v1/embeddings"
model = "embedding-model"
api_key_env = "EMBEDDING_API_KEY"
timeout_seconds = 30
```

Optional `ctags` symbol extraction can be enabled explicitly when a Universal Ctags-compatible executable is installed:

```toml
[ctags]
enabled = true
command = "ctags"
timeout_seconds = 10
```

Optional LSP symbol extraction can be enabled with a stdio language server command:

```toml
[lsp]
enabled = true
command = ["pyright-langserver", "--stdio"]
timeout_seconds = 10
```

Only one optional symbol provider, `ctags` or LSP, should be enabled at a time.

Task-scoped worker execution requires an assembled code-intelligence context bundle. Context assembly records the codebase map status, selected files, symbols, dependency edges, unsupported paths, and any explicit waiver used for fallback navigation.

Worker `read_file` tool requests support focused source slices with optional 1-based inclusive `start_line` and `end_line` arguments, for example `{"path": "asec/tools/executor.py", "start_line": 458, "end_line": 496}`.

Worker tool-loop prompts include concrete Phase 4 argument contracts. In particular, `edit_file` requires `{"path": "...", "old": "exact current text", "new": "replacement text"}` and `test_command` requires `{"command": [".venv/bin/python", "-m", "pytest", "tests/test_file.py"]}` with optional `timeout_seconds` for longer supervised runs such as the repo coverage benchmark. Invalid tool schemas are classified as `tool_contract_error`, fed back to the worker for correction, and escalated to request-changes review if unresolved. The model may decide that coverage needs to be checked, but it does not execute coverage itself; it must request a `test_command`, and that tool execution has its own timeout.

Runtime server/node/tool activity is recorded in `runtime_logs` with compact queryable fields and full payload artifacts. Inspect it with `python -m asec runtime-log list` and `python -m asec runtime-log show <log-id>`.

In the Docker compose stack, the logging sidecar writes broker-delivered log records to stdout and to `/var/log/asec/runtime.log` in the `runtime-logs` volume. The in-process runtime logger remains the authoritative local path. Redis publishing is explicitly deferred until runtime logs have a real live consumer or task volume is high enough to require cross-process event collection.

Live Codex CLI worker calls run with `codex exec --ephemeral` and writable transient paths under `.asec/codex-cli/`. The Codex CLI client is live by construction; worker and server dispatch commands no longer use a fake Codex dry-run mode, while model-facing live test commands use a separate explicit dry-run model client unless `--execute` is passed. Use `--model <model-id>` to freeze live Codex invocations to a specific model, and use `--model-timeout-seconds` to configure each invocation timeout; this is separate from server tick duration, tool-loop rounds, and individual tool/test-command timeouts. The client strips outer-session runtime flags before spawning Codex and declares the transient runtime directory with `--add-dir`. Server-dispatched live workers default to `--model-sandbox danger-full-access` so Codex can initialize in normal host environments. Permissive model sandboxes require git worktree isolation when Phase 4 tool-loop enforcement is active. Repository writes are still accepted only through ASEC Phase 4 tool requests and owned-path checks. In managed environments where nested Codex initialization itself is blocked by the outer filesystem sandbox, run the ASEC command with the necessary host permission.

The server currently advances preparation, worker dispatch, deterministic engineering-lead implementation/triage review, and linked draft follow-up creation for structured worker blockers. Operator worker-run decisions and task promotion remain separate gates.

Python class, function, and method docstrings are stored as source-hashed symbol descriptions during code-map scans and can be inspected with:

```bash
python -m asec code-map list-symbol-descriptions <map-id>
```

## Planning Docs

Detailed phase docs live under:

1. `docs/phase-0/`
2. `docs/phase-1/`
3. `docs/phase-2/`
4. `docs/phase-3/`
5. `docs/phase-4/`
6. `docs/phase-5/`
7. `docs/phase-6/`
8. `docs/phase-7/`
9. `docs/phase-8/` deferred into V2 drift-control planning

V2 docs live under `docs/v2/`.
