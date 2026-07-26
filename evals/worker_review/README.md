# Worker Review Evals

Worker-review evals validate the Phase 6 engineering-lead review contract for worker result packages.

Current modes:

1. `static` validates the engineering-lead prompt markers and fixture shape.
2. `replay` checks saved engineering-lead review outputs and classifies model-specific errors.

Live model calls are intentionally not wired in this slice.
