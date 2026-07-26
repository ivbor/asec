# Code Audit Evals

Code-audit evals validate the Phase 6 engineering-lead audit contract for accumulated worker changes.

Current modes:

1. `static` validates the engineering-lead prompt markers and fixture shape.
2. `replay` checks saved code-audit outputs and classifies model-specific errors.

Live model calls are intentionally not wired in this slice.
