# Planning Domain

The planning domain owns the traceable path from project intent to executable work.

## Start Here

- `pm.py`: project-manager intake and requirements questioning.
- `requirements.py`: requirement lifecycle, approval, rejection, and invalidation.
- `architecture.py`: architecture package lifecycle.
- `architecture_approval_flow.py`: human architecture approval handoff into sprint-planning-ready revisions.
- `architecture_generation.py`: model-backed architecture proposal and engineering-lead review persistence.
- `architecture_reentry.py`: architecture-council re-entry gate for repeated planning ticks.
- `sprint_planning.py`: readiness checks for sprint planning.
- `sprint_approval_flow.py`: human sprint approval handoff into executable queued tasks.
- `sprint_generation.py`: model-backed draft sprint plan, task candidate, and capability-report persistence.
- `sprint_plans.py` and `sprint_tasks.py`: sprint plan and candidate task lifecycle.
- `task_packaging.py`, `team_boundaries.py`, and `team_plans.py`: convert related work into team-sized packages.
- `team_plan_modeling.py`, `team_plan_specs.py`, `team_plan_ledger.py`, and `team_plan_views.py`: engineering-team planning prompt, parser, sizing contract, package spec, coordination ledger, and public row views.
- `storage/repositories/`: persistence entrypoints for this domain.

## Modules

`models.py`

- Owns planning-domain create/update dataclasses for requirements, PM interview turns, architecture packages, sprint plans, sprint task candidates, architecture reviews, and team boundaries.

`pm.py`

- Creates and answers PM interview turns.
- Derives deterministic missing-field questions.
- Applies known answers to requirements.
- Unanswered PM turns do not block later planning once requirements have already been approved.

`requirements.py`

- Creates, updates, summarizes, approves, rejects, and checks requirements.
- Invalidates approved architecture when requirements materially change.

`requirements_history.py`

- Records meaningful requirements changes with before/after values.

`architecture.py`

- Creates architecture packages and decisions.
- Exposes an explicit latest-package lookup for code paths that must distinguish newest draft state from historical packages.
- Handles architecture approval and invalidation.

`architecture_approval_flow.py`

- Approves a generated architecture package for sprint planning after human/operator decision.
- Creates or reuses the architecture package revision required by sprint planning.
- Keeps the action idempotent so repeated operator approvals do not create duplicate revisions.

`architecture_generation.py`

- Builds model requests from approved requirements.
- Parses software-architect and engineering-lead JSON responses.
- Persists draft architecture packages, ADRs, team boundaries, model invocation records, and engineering-lead architecture reviews.
- Does not approve architecture; human approval remains a separate gate.

`architecture_reentry.py`

- Decides whether the architecture council should run again after a package already exists.
- Allows first-run architecture generation.
- Evaluates the latest architecture package while treating any approved package as complete for architecture-council purposes.
- Blocks re-entry while architecture PM clarification turns are unanswered.
- Requires answered architecture PM clarifications before model-backed re-entry review.
- Calls the architecture re-entry gate prompt to decide whether answered PM clarifications require another architecture-council run.
- Supports three gate outcomes: rerun architecture, send the existing draft package to operator decision, or keep the current path without a rerun.
- Sends draft packages to operator decision when the model gate says PM answers clarify approval tradeoffs but do not require architecture edits.
- Treats approved packages as complete for architecture-council purposes.

`architecture_reviews.py`

- Records architecture review outcomes.

`architecture_versions.py`

- Creates architecture package revisions.
- A project with an approved architecture revision proceeds to sprint planning before architecture re-entry is considered.

`sprint_planning.py`

- Validates whether sprint planning can start.

`sprint_generation.py`

- Builds model requests from approved architecture packages, architecture revisions, and team boundaries.
- Parses sprint-planner JSON output.
- Persists draft sprint plans and draft sprint task candidates.
- Creates capability check reports from the persisted candidates instead of trusting model-provided capability status.
- Does not approve sprint plans or promote task candidates.

`sprint_plans.py`

- Creates, approves, lists, and validates sprint plans.

`sprint_approval_flow.py`

- Approves a generated sprint plan for execution after human/operator decision.
- Promotes draft sprint task candidates into executable queued tasks.
- Keeps the handoff idempotent by reusing already promoted task IDs on repeated calls.
- Does not dispatch workers; dispatch remains controlled by the main graph/server options.

`sprint_tasks.py`

- Creates, lists, and promotes sprint task candidates into executable tasks.

`task_packaging.py`

- Assesses whether related task candidates should be packaged or split.

`team_boundaries.py`

- Records team ownership and responsibility boundaries.

`team_plans.py`

- Public service facade for engineering-team package plans.
- Ensures one active team plan for a parent task.
- Starts/completes team packages and updates coordination state.

`team_plan_modeling.py`

- Builds the engineering-lead team-plan prompt.
- Parses and validates model output into package specs.
- Owns the worker-slice sizing contract used by engineering-team planning.

`team_plan_specs.py`

- Owns the `EngineeringTeamPackageSpec` dataclass shared by team-plan creation and modeling.

`team_plan_ledger.py`

- Builds the initial compact coordination ledger for a parent task and its team packages.
- Updates package progress, completed evidence, unresolved blockers, and ledger timestamps.

`team_plan_views.py`

- Converts engineering-team plan and package rows into public dictionaries.
- Keeps row parsing and JSON decoding out of lifecycle code.

`storage/sql/`

- Stores planning-domain SQL statements for requirements, architecture, sprint readiness, sprint work, and team plans.

`storage/repositories/`

- Exposes planning-domain persistence operations.

## Execution

This domain executes during PM intake, requirements approval, architecture, sprint planning, task candidate promotion, and team package creation. It also executes when review or worker domains create follow-up task candidates.

## Boundaries

May call:

- Control-domain services for approvals and task creation.
- Its own `storage/repositories/` modules.
- Shared storage infrastructure for database connections and transactions.
- Audit/artifact helpers.
- Model clients through provider-neutral interfaces.
- Code intelligence facts when planning needs repository context.

Must not contain:

- Worker attempt execution.
- Tool runtime details.
- Database adapter differences.
- Hidden server-tick sequencing.

## Refactor Direction

Keep the planning workflow traceable in this order: PM intake -> requirements -> architecture -> sprint plan -> task candidates -> team boundaries/packages. Split large files only along those workflow boundaries. New planning-domain SQL should be added to `planning/storage/sql/`, not to global storage.
