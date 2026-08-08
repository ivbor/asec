# Control Domain

The control domain owns core project state and execution gates.

## Start Here

- `projects.py`: create/list projects and run onboarding side effects.
- `tasks.py`: create/list top-level executable tasks.
- `states.py`: validate gates before dispatch and tool execution.
- `approvals.py`: record operator decisions.
- `capabilities.py` and `capability_reports.py`: manage execution capabilities and gaps.
- `ownership.py`: validate repo-relative owned paths.
- `storage/repositories/`: persistence entrypoints for this domain.

## Modules

`models.py`

- Owns control-domain create dataclasses for projects, tasks, approvals, and capability reports.

`projects.py`

- Creates and lists projects.
- Runs project-onboarding side effects such as the initial empty code map and initial quality benchmark records.

`tasks.py`

- Creates and reads top-level tasks.
- Keeps task creation tied to a known project.

`states.py`

- Defines task state transitions.
- Validates readiness for worker dispatch and tool execution.
- Checks capability, approval, dependency, and context-bundle gates.

`storage/sql/`

- Stores control-domain SQL statements.

`storage/repositories/`

- Exposes control-domain persistence operations.

`approvals.py`

- Records approval decisions.
- Writes approval artifacts.

`capabilities.py`

- Creates or updates available capabilities.
- Lists available capabilities for a project or globally.
- Delegates capability persistence to `control/storage/repositories/capabilities.py`.

`capability_reports.py`

- Creates capability-readiness reports for sprint plans.
- Compares required, available, missing, and waived capabilities.

`ownership.py`

- Normalizes repository-relative paths.
- Checks whether requested paths are inside owned task scope.

## Execution

This domain executes whenever a project, task, approval, capability, capability report, ownership check, or task state gate is created or inspected.

## Boundaries

May call:

- Its own `storage/repositories/` modules.
- Shared storage infrastructure for database connections and transactions.
- Audit/artifact helpers.
- Code intelligence onboarding during project creation.
- Quality benchmark initialization during project creation.

Must not contain:

- Worker attempt execution.
- Graph sequencing.
- CLI presentation.
- Model-provider calls.

## Refactor Direction

Keep control services in the top-level domain modules and persistence behind `control/storage/repositories/`. New control-domain SQL should be added to `control/storage/sql/`, not to global storage.
