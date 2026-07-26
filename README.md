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
10. Static, replay, and dry-run live PM prompt evaluations.
11. A model-client interface with a Codex CLI adapter.
12. Worker run/result records, engineering-lead review, operator decisions, code audits, follow-up proposals, and Phase 6 model evals.

The current implementation covers Phases 0-6: local supervised state, requirements, architecture, sprint planning, hardened tool execution, deterministic code intelligence, supervised worker execution, and engineering-lead review/audit workflows.

## Development Setup

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest
```

## Local Usage

```bash
python -m asec init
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
python -m asec code-audit trigger list --project-id <project-id>
python -m asec eval pm static
```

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
