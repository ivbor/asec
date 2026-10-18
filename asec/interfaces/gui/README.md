# Local GUI

The local GUI is a dependency-free browser dashboard served from the API
root. It reads status and queue data through the control-plane API and does
not contain graph transitions, policies, SQL, model calls, or tool calls.

It is intended for one local ASEC installation. Authentication, multi-user
access, public exposure, and production deployment are V3 concerns.

The current dashboard supports status/queue refresh, task or worker-team
inspection, evidence inspection, benchmark summaries, a graph tick, safe
worker-run review, worker-team review actions, and async dispatch
retry/recovery/abandon actions.

The design, component, and page-structure plan for the next local control
plane pass lives in `docs/v2/local-gui.md`. GUI changes should follow that
plan unless the plan is updated first.

## Frontend Validation Tooling

Frontend validation and picture-based frontend repair are tested through the
supervised tool lifecycle rather than through a dashboard tab. The
`frontend_plan`, `browser_automation`, and `visual_analysis` tools are available
to workers as separate steps: plan, capture/score, and interpret visual
evidence.

The tests should prove five things:

1. A worker/model response can request `browser_automation`.
2. The request is persisted as a `tool_requests` row and is visible in traces.
3. Execution is blocked until the operator approves the tool request.
4. Required dependencies are resolved through the tool dependency graph before
   execution: a local server is required, browser automation runtime is
   required, and container or local-process runtimes can satisfy the local
   server dependency.
5. Approved execution returns per-viewport quality scores from browser
   observations, including nonblank checks, overlap counts, page-level
   pixel mean-delta, heatmap hot regions, and required artifact completeness.

The pixel-perfect plans in `plans/` define the artifact and validation
expectations. A live browser runner can later provide real observations; current
contract tests use deterministic observation fixtures to validate the tool
boundary and scoring behavior. Mean delta is treated as a headline score only;
the useful diagnostic evidence is the heatmap image plus `top_diffs`, which
rank the regions with the largest visual mismatch.

The current integration harness is
`tests/model_calls/fixtures/worker/frontend_from_reference_image_tool_chain.json`.
It gives the worker placeholder mobile and desktop reference-image references
for the pipeline progression panel and requires the worker to request
`frontend_plan` first and `visual_analysis` second. The harness forbids browser
automation and file edits until visual analysis has returned guidance.

A real frontend implementation or repair task is still required. That task
should provide actual reference images or screenshots, the target route/state,
the GUI files in scope, expected behavior, and the metric or review threshold
that determines when the loop is done.

Model/tool-choice coverage is split deliberately:

1. Deterministic worker model-call scoring requires frontend validation plans to
   choose `browser_automation` and rejects ad hoc `test_command`, `write_file`,
   or `edit_file` browser-script plans.
2. Deterministic worker model-call scoring requires supplied visual evidence to
   choose `visual_analysis` and rejects browser recapture or image scripts.
3. Deterministic worker model-call scoring requires picture-to-frontend work to
   choose `frontend_plan -> visual_analysis` before edits.
4. A gated live Codex canary,
   `tests/model_calls/test_worker_live_model_calls.py`, runs the frontend
   fixtures against a real model when `ASEC_RUN_LIVE_MODEL_TESTS=1` is set. It
   answers whether the model actually chooses the supervised tools.
