# Planning Domain

The planning domain owns the traceable path from project intent to executable work.

## Start Here

- `pm.py`: project-manager intake and requirements questioning.
- `requirements.py`: requirement lifecycle, approval, rejection, and invalidation.
- `architecture.py`: architecture package lifecycle.
- `sprint_planning.py`: readiness checks for sprint planning.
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

`requirements.py`

- Creates, updates, summarizes, approves, rejects, and checks requirements.
- Invalidates approved architecture when requirements materially change.

`requirements_history.py`

- Records meaningful requirements changes with before/after values.

`architecture.py`

- Creates architecture packages and decisions.
- Handles architecture approval and invalidation.

`architecture_reviews.py`

- Records architecture review outcomes.

`architecture_versions.py`

- Creates architecture package revisions.

`sprint_planning.py`

- Validates whether sprint planning can start.

`sprint_plans.py`

- Creates, approves, lists, and validates sprint plans.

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
