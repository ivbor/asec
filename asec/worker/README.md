# Worker Domain

The worker domain owns execution after planning and readiness gates produce runnable work.

## Start Here

- `worker_dispatcher.py`: sprint/task dispatch facade.
- `dispatch_selection.py`, `dispatch_execution.py`, and `dispatch_results.py`: dispatch selection, execution, and result aggregation.
- `dispatch_team_tasks.py`: create and route team-sized work slices.
- `team_decomposition.py`: model-backed team-lead decomposition.
- `worker_subloops.py`: public worker-subloop facade.
- `subloop_lifecycle.py` and `subloop_execution.py`: subloop state transitions and worker attempt execution.
- `worker_execution.py`: execute one worker task attempt.
- `worker_teams.py`: worker-team and internal team-task lifecycle facade.
- `storage/repositories/`: persistence entrypoints for this domain.

## Execution Path

The worker path is a nested execution flow. The main graph owns dispatch into work; the worker-team subgraph owns local execution and retry; the worker domain services own persistence, model calls, supervised tools, local review, and aggregation.

1. Dispatch starts in `worker_dispatcher.dispatch_parallel_workers`.
   - Loads candidate tasks with `dispatch_selection.candidate_tasks`.
   - Selects non-overlapping runnable work with `dispatch_selection.select_dispatchable_tasks`.
   - Acquires path locks through `dispatch_locks.py` and records sprint-worker-run start events.

2. Dispatch execution enters `dispatch_execution.execute_selected_tasks`.
   - Runs selected parent tasks through the worker-team graph.
   - If one broad task can be split, `execute_one_worker_team_parallel` asks the engineering/team-lead planning path for multiple team assignments.
   - Parallel branches are traced as `parallel.group.*` and `parallel.branch.*` events.

3. Team decomposition and team-task creation happen in `dispatch_team_tasks.py`.
   - Existing active teams are resumed first.
   - New engineering-team packages come from `planning.team_plans.ensure_engineering_team_plan`.
   - New worker-team internal task specs come from `team_decomposition.py` and `team_decomposition_parser.py`.
   - Ready internal tasks are marked running before graph execution.

4. Team task selection enters the worker-team subgraph.
   - `prepare_team_task` receives an already selected team task or creates one scoped team slice.
   - The subgraph boundary is documented in `asec/graph/subgraphs/worker_team/README.md`.

5. Worker attempts run in `subloop_execution.run_worker_subloop_until_terminal`.
   - `execute_worker_subloop_attempt` creates or resumes a subloop and calls `worker_execution.execute_worker_task`.
   - `worker_execution.py` builds the prompt, calls the worker model through `model_calls.py`, executes supervised tool requests through `tool_loop.py`, and stores result artifacts through `worker_execution_storage.py`.
   - The subloop may retry locally until it succeeds, blocks, or reaches its attempt limit.

6. Local review happens inside the worker-team subloop.
   - `subloop_local_review.py` chooses path-expansion review first when needed.
   - `subloop_path_expansion_reviews.py` handles scoped path expansion requests.
   - `subloop_reviews.py` validates result evidence, deliverables, blockers, and regression coverage expectations.
   - `subloop_retry.py` turns review critique into the next attempt's retry context.

7. Result aggregation returns control upward.
   - `dispatch_team_results.record_worker_team_slice_result` records one internal task result and completes the team when all internal tasks are terminal.
   - `team_results.py` aggregates team-level success, blockers, or failures.
   - `dispatch_results.dispatch_result_from_subloop_result` converts the subloop result into a dispatch result.
   - `worker_dispatcher.dispatch_parallel_workers` completes the sprint-worker-run record and releases locks.

The main graph may dispatch into the worker-team subgraph and later review submitted work, but it should not own worker-attempt retry edges. Retry, local feedback, path-expansion review, and task-slice aggregation stay inside the worker-team path.

## Modules

`worker_dispatcher.py`

- Selects ready work.
- Dispatches worker-team tasks, optionally in parallel.
- Aggregates sprint-level worker dispatch results.

`dispatch_selection.py`

- Loads candidate tasks for dispatch.
- Validates project/sprint grouping.
- Selects dispatchable non-overlapping tasks and records skip reasons.

`sprint_worker_runs.py`

- Creates, completes, gets, and lists sprint-level worker-run records.
- Records sprint-worker-run audit events.

`dispatch_execution.py`

- Executes selected dispatch tasks.
- Runs graph-backed worker-team branches.
- Handles single-task team fanout and parallel branch trace events.

`dispatch_results.py`

- Owns dispatch result dataclasses.
- Converts worker execution and worker-subloop results into dispatcher-level result records.
- Formats persisted sprint-worker-run rows for public callers.

`dispatch_locks.py`

- Builds worker path lock keys.
- Detects overlapping owned paths and existing lock conflicts for dispatcher scheduling.

`dispatch_team_tasks.py`

- Prepares worker-team task slices for graph execution.
- Creates decomposed worker teams and engineering-team package assignments.

`dispatch_team_selection.py`

- Selects ready engineering-team packages and internal team tasks without path overlap.

`dispatch_team_recovery.py`

- Detects resumable worker-team subloops.
- Reconciles terminal subloops back into running team-task state.

`dispatch_team_results.py`

- Records worker-team slice results.
- Completes and aggregates teams when all internal tasks are terminal.

`models.py`

- Owns worker-domain create dataclasses for worker runs, results, reviews, and operator decisions.
- Keeps worker validation close to worker lifecycle code instead of the package-root model aggregator.

`execution_results.py`

- Owns worker execution result, workspace snapshot, and tool trace dataclasses.

`tool_contracts.py`

- Owns worker tool-loop prompt contract constants, read budgets, scoped context limits, and tool-contract correction text.

`prompting.py`

- Builds worker execution prompts.
- Shapes scoped code-intelligence context for worker calls.
- Applies worker-team internal task scope before prompt assembly.

`result_reporting.py`

- Parses structured worker model output.
- Extracts tool requests, deliverables, path expansion requests, blocker reports, test status, and fallback notes.

`worker_teams.py`

- Public facade for worker-team and internal team-task lifecycle records.
- Starts and completes team tasks.

`team_views.py`

- Converts worker-team and internal task rows into dictionaries for service callers.

`team_validation.py`

- Validates worker-team task specs and dependency ordering before persistence.

`team_task_plans.py`

- Builds worker-team task plans from internal team-task records.

`team_results.py`

- Aggregates final team results and consolidates blocked or failed internal task artifacts.

`team_specs.py`

- Owns worker-team internal task specs and worker sizing constants.

`team_decomposition.py`

- Calls the team-lead model for parent-task and engineering-package decomposition.
- Records model invocations and returns worker-team task specs.

`team_decomposition_prompts.py`

- Builds parent-task and engineering-package decomposition prompts.

`team_decomposition_parser.py`

- Parses and validates team-lead decomposition JSON into worker-team task specs.

`worker_subloops.py`

- Public facade for worker-subloop lifecycle, execution, local review, and escalation.
- Keeps existing imports stable while implementation lives in focused subloop modules.

`subloop_lifecycle.py`

- Creates, fetches, lists, and completes worker subloops.
- Expires approved path expansions when a subloop succeeds.

`subloop_execution.py`

- Runs bounded worker attempt/review/retry loops.
- Keeps local retry behavior inside the worker-team flow before escalation.

`subloop_views.py`

- Shapes worker-subloop and attempt rows into dictionaries for public callers.

`subloop_attempts.py`

- Records worker attempts.
- Updates attempt review state and lists attempts for subloop orchestration.

`subloop_local_review.py`

- Runs local review for a worker-subloop attempt.
- Prioritizes path-expansion review, then falls back to worker-result triage.

`subloop_retry.py`

- Builds retry plans and deliverable-evidence repair checklists from local review critique.

`subloop_escalation.py`

- Builds terminal worker-subloop escalation payloads and result objects for the main graph/operator gate.

`subloop_path_expansion_reviews.py`

- Reviews pending path-expansion requests during local subloop review.
- Converts approved, denied, and operator-required path expansion outcomes into worker review records.

`subloop_results.py`

- Owns worker-subloop attempt, run, and escalation result dataclasses.

`subloop_reviews.py`

- Converts deterministic worker-result triage into local team-lead review decisions.
- Validates deliverable evidence and regression coverage expectations for subloop acceptance.

`worker_execution.py`

- Calls the worker model client.
- Runs supervised tool-loop execution.
- Submits worker results.
- Coordinates prompt, tool, model-invocation, and result-reporting helpers.

`worker_execution_payloads.py`

- Loads task and context-bundle payloads for worker execution.
- Checks whether changed paths are inside assigned scope.
- Builds basic execution failure messages.

`worker_execution_storage.py`

- Attaches model invocation IDs to worker runs.
- Records path-expansion requests and submits worker execution results.

`model_calls.py`

- Builds worker model requests.
- Calls the worker model client with trace events for requested and started invocation states.
- Normalizes worker model client exceptions into model responses.

`workspace_snapshots.py`

- Captures workspace content hashes before and after worker/model/tool activity.
- Copies owned changes back from isolated worker worktrees.
- Skips transient repository/cache directories from snapshot comparisons.

`tool_loop.py`

- Executes model-reported tool requests through the supervised tools domain.
- Classifies tool-request outcomes as blocking or correctable.
- Counts edit and read-file requests for worker loop budgets.
- Prevents non-read-only tool requests outside the project root.

`workers.py`

- Public facade for worker run creation, result submission, and operator decisions.

`worker_views.py`

- Converts worker-run and worker-review rows into dictionaries for service callers.

`worker_reviews.py`

- Links engineering-lead reviews to submitted worker runs.
- Lists worker reviews and finds the review attached to a worker run.

`worker_followups.py`

- Creates follow-up task candidates from worker blocker/review output.

`worker_blockers.py`

- Converts worker blocker reports into related follow-up task candidates.

`path_expansions.py`

- Handles requested owned-path expansion.
- Reviews, revokes, expires, and applies effective owned paths.

`git_worktrees.py`

- Creates temporary git worktrees for isolated worker execution.

`storage/sql/`

- Stores worker-domain SQL statements for runs, dispatch, team tasks, subloops, execution metadata, and path expansion.

`storage/repositories/`

- Exposes worker-domain persistence operations.

## Execution

This domain executes after the main graph dispatches ready work, inside worker-team subgraphs, and during worker attempts, local review, retries, blocker escalation, path expansion, and result submission.

## Boundaries

May call:

- Control-domain task state and ownership gates.
- Planning services for follow-up task candidates and team packages.
- Review services for local review, blockers, and benchmarks.
- Model clients.
- Tool execution.
- Its own `storage/repositories/` modules.
- Shared storage infrastructure for database connections and transactions.
- Tracing and runtime logs.

Must not contain:

- Main graph sequencing.
- CLI presentation.
- SQL outside the worker-domain storage package.
- Final merge decisions that bypass review gates.

## Refactor Direction

This package is now grouped by domain. Future cleanup should continue separating persistence-facing services, result aggregation, blocker handling, and path expansion into clear modules without moving retry behavior out of worker-team subgraphs. New worker-domain SQL should be added to `worker/storage/sql/`, not to global storage.
