# Worker Evals

Worker evals validate the Phase 6 implementation-worker prompt and replay saved worker outputs against deterministic expectations.

Current modes:

1. `static` validates prompt markers and fixture shape.
2. `replay` scores saved output records and classifies model-specific errors.

Live worker model calls are intentionally not wired in this slice.
