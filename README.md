# ASEC

ASEC is a local supervised control plane for an agent-based software engineering company.

It currently provides local supervised primitives:

1. SQLite-backed project and task state.
2. Audit events and artifact files.
3. Task lifecycle validation.
4. Capability, review, and failure records.
5. Permission classification and path ownership checks.
6. Safe Phase 0 tool execution with locks, approval records, and owned-path write/edit tools.
7. Prompt seed registration.
8. PM interview turns, deterministic requirements updates, requirements history, and a requirements gate.
9. Test-evidence merge guards for tasks with declared test expectations.
10. Static prompt tests, replay response tests, and dry-run model-call tests for PM behavior.
11. A model-client interface with a Codex CLI adapter.
12. Worker run/result records, engineering-lead review, operator decisions, code audits, follow-up proposals, merge-readiness checks, post-merge validation, runtime logs, and model-facing tests.

The current implementation covers the pragmatic MVP: local supervised state, requirements, architecture, sprint planning, hardened tool execution, deterministic code intelligence, supervised worker execution, engineering-lead review/audit workflows, merge readiness, failure triage, reconciliation proposals, post-merge validation, runtime logging, and dogfoodable server ticks.

The MVP can execute real supervised repository work, but the loop is slow. V2 focuses on bringing the runtime closer to the original `plan.md` graph with faster worker subloops, better task packaging, architecture drift control, and benchmarks.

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

The compose stack starts:

1. `asec`: a dev container with this repo mounted at `/workspace`.
2. `broker`: Redis for future cross-process pub/sub event collection.
3. `postgres`: PostgreSQL for the future durable store adapter path.
4. `logging`: a stdout/file logging sidecar subscribed to Redis channel `asec.runtime.logs`.

The tool checks for PostgreSQL at the known dev address `postgres:5432` and falls back to SQLite under `.asec/` when PostgreSQL is unavailable or the optional PostgreSQL driver is not installed. The compose environment installs the PostgreSQL extra and exposes `ASEC_BROKER_URL` and `ASEC_DATABASE_URL` for the dev topology.

## Local Usage

Run a task against a repository through the main graph:

```bash
python -m asec execute --repo-path /path/to/repo --task "Implement the requested change"
```

Use `--prepare-only` to stop after project/task creation, code-map scanning, context assembly, and readiness promotion without dispatching live worker models.
Use `--model <model-id>` to pin every live Codex CLI invocation launched by the command to a specific model, for example `--model gpt-5-codex`.

```bash
python -m asec init
python -m asec database status
python -m asec project create --name "ASEC Dogfood" --description "Build Phase 0" --repo-path .
python -m asec prompt register-seeds
python -m asec prompt list
python -m asec pm ask --project-id <project-id>
python -m asec pm answer <turn-id> --answer "..."
python -m asec requirements check --project-id <project-id>
python -m asec requirements history --project-id <project-id>
python -m asec approval list --project-id <project-id>
python -m asec lock list
python -m asec worker run list --task-id <task-id>
python -m asec lead worker triage --worker-run-id <run-id> --sprint-plan-id <plan-id>
python -m asec worker blocker propose-follow-up --worker-run-id <run-id> --sprint-plan-id <plan-id>
python -m asec code-audit trigger list --project-id <project-id>
python -m asec server status --project-id <project-id>
python -m asec server tick --project-id <project-id>
python -m asec runtime-log list --project-id <project-id>
.venv/bin/pytest tests/model_calls/test_*_model_calls.py
```

The deterministic product benchmark suite exercises three real coding task fixtures: a simple bug fix, a substantial upgrade, and a greenfield client build. It records task pass/fail status, durations, model invocations, tool requests, and changed-file counts:

```bash
.venv/bin/python -m pytest tests/product/test_e2e_task_execution.py tests/benchmarking/test_metrics.py
```

## Test Modes

Local pytest runs default to SQLite and should be run from the host:

```bash
.venv/bin/python -m pytest
```

PostgreSQL pytest runs are explicit and must run inside the dev container. They use the separate `asec_test` database and reset its schema per test:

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
