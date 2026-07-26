# Architecture Prompt Evals

This directory contains deterministic and live-capable evaluation fixtures for the software architect and engineering-lead prompts.

## Modes

Static mode validates prompt and fixture structure without model calls:

```bash
python -m asec eval architecture static
```

Replay mode scores saved outputs without model calls:

```bash
python -m asec eval architecture replay --run-path evals/architecture/runs/latest
```

Live mode calls the configured model client and records outputs before scoring:

```bash
python -m asec eval architecture live --run-name latest
```

By default, live mode uses a dry-run Codex CLI client. Passing `--execute` allows the adapter to call the Codex CLI.

## Fixture Shape

Each fixture has:

1. `id`
2. `role`
3. `description`
4. `inputs`
5. `expected`

Scoring checks JSON validity, role output contract, required ADR/review quality fields, next action, readiness, and forbidden phrases.
