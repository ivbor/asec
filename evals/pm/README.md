# PM Prompt Evals

This directory contains deterministic and live-capable evaluation fixtures for the project manager prompt.

## Modes

Static mode validates prompt and fixture structure without model calls:

```bash
python -m asec eval pm static
```

Replay mode scores saved outputs without model calls:

```bash
python -m asec eval pm replay --run-path evals/pm/runs/latest
```

Live mode calls the configured model client and records outputs before scoring:

```bash
python -m asec eval pm live --run-name latest
```

By default, live mode uses a dry-run Codex CLI client. Passing `--execute` allows the adapter to call the Codex CLI.

## Fixture Shape

Each fixture has:

1. `id`
2. `description`
3. `messages`
4. `expected`

Scoring checks JSON validity, PM output contract, completeness behavior, next action, forbidden phrases, and premature approval.

## Cost Control

Always prefer:

1. `static`
2. `replay`
3. small `live --limit N`
4. broader live runs only after failures are understood

Saved live outputs can be rescored repeatedly without additional model calls.

