# Merge Readiness Evals

Merge-readiness evals validate the Phase 7 engineering-lead review contract for deterministic merge-readiness checks.

Current modes:

1. `static` validates the engineering-lead prompt markers and fixture shape.
2. `replay` checks saved engineering-lead merge-readiness review outputs and classifies model-specific errors.
3. `live` can run the fixtures through a configured model client, with dry-run behavior available through the CLI.

Real Codex CLI live coverage is opt-in through `ASEC_RUN_LIVE_MODEL_TESTS=1 .venv/bin/pytest tests/test_phase7_live_model_evals.py -q`.
