# Phase 0 Build Plan

This plan defines the first implementation pass for the local supervised control plane.

The goal is to create a small but real Python system that can persist projects and tasks, validate state transitions, classify tool requests, enforce basic path ownership, write audit records, register prompt seeds, and expose these capabilities through a CLI.

## Build Principles

1. Keep Phase 0 local and supervised.
2. Use SQLite for structured state and files for large artifacts.
3. Keep domain state independent from LangGraph-specific objects.
4. Put all risky execution behind deterministic permission checks.
5. Make every state-changing operation auditable.
6. Add the Codex CLI adapter behind an interface, but do not make autonomous worker execution a Phase 0 requirement.
7. Keep AST stubs, embeddings, PM interview, architecture council, and parallel workers out of this implementation slice.

## Proposed File Tree

```text
pyproject.toml
README.md
.gitignore
asec/
  __init__.py
  __main__.py
  cli.py
  config.py
  constants.py
  storage/db.py
  storage/schema.sql
  models.py
  states.py
  tools/permissions.py
  ownership.py
  audit.py
  artifacts.py
  prompts.py
  capabilities.py
  reviews.py
  failures.py
  tools/
    __init__.py
    executor.py
    registry.py
    results.py
  model_clients/
    __init__.py
    base.py
    codex_cli.py
  workflows/
    __init__.py
    task_lifecycle.py
tests/
  test_projects.py
  test_tasks.py
  test_permissions.py
  test_ownership.py
  test_audit.py
  test_prompts.py
  test_tool_executor.py
```

## File Responsibilities

### Root Files

`pyproject.toml`

Define the Python package, CLI entry point, dependencies, and test tooling.

Initial dependency direction:

1. Python 3.11+.
2. `typer` for CLI.
3. `pydantic` for data validation.
4. `pytest` for tests.
5. `langgraph` if available when dependencies are installed.

Keep `sqlite3`, `pathlib`, `subprocess`, `json`, `hashlib`, and `datetime` from the standard library.

`README.md`

Add concise local usage instructions for Phase 0:

1. Install package.
2. Initialize `.asec/`.
3. Create a project.
4. Create a task.
5. Register prompt seeds.
6. Request/run a dry-run or read-only tool call.
7. Run tests.

`.gitignore`

Ignore local runtime state:

```text
.asec/
.pytest_cache/
__pycache__/
*.pyc
.venv/
```

### Core Package

`asec/__init__.py`

Expose package version.

`asec/__main__.py`

Allow `python -m asec` to call the CLI.

`asec/cli.py`

Implement the initial `asec` CLI.

Commands:

```text
asec init
asec project create
asec project list
asec task create
asec task show
asec task transition
asec capability check
asec prompt register-seeds
asec prompt list
asec tool request
asec tool approve
asec tool run
asec audit show
```

Phase 0 behavior:

1. Commands should be explicit and boring.
2. Every state-changing command writes an audit event.
3. Commands should return readable terminal output plus stable IDs.

`asec/config.py`

Resolve runtime paths:

1. Project root.
2. `.asec/`.
3. `.asec/state.db`.
4. `.asec/artifacts/`.
5. Prompt source directory.

Also centralize git safe-directory command behavior. The implementation should prefer local command overrides over modifying global git config.

`asec/constants.py`

Store enum-like constants that should be shared across modules:

1. Project statuses.
2. Task statuses.
3. Permission classes.
4. Tool request statuses.
5. Review verdicts.
6. Failure categories.
7. Artifact types.
8. Prompt statuses.

`asec/storage/db.py`

SQLite connection and migration helpers.

Functions:

1. `connect(config)`.
2. `init_db(config)`.
3. `transaction(conn)`.
4. `fetch_one`.
5. `fetch_all`.
6. `execute`.

Keep this lightweight. Do not introduce an ORM in Phase 0.

`asec/storage/schema.sql`

Create the initial tables:

1. `projects`
2. `requirements`
3. `architecture_decisions`
4. `sprints`
5. `tasks`
6. `capabilities`
7. `tool_requests`
8. `tool_results`
9. `task_results`
10. `reviews`
11. `failures`
12. `code_summaries`
13. `prompt_definitions`
14. `artifacts`
15. `audit_events`
16. `locks`

Use text UUIDs for IDs. Store structured fields as JSON text for Phase 0 where relational modeling would slow the first slice down.

Domain-local `models.py` modules

Dataclass models for input validation:

1. `ProjectCreate`
2. `TaskCreate`
3. `TaskTransition`
4. `CapabilityRecord`
5. `ToolRequestCreate`
6. `ToolResultRecord`
7. `ReviewCreate`
8. `FailureCreate`
9. `PromptDefinition`
10. `AuditEvent`

`asec/states.py`

Task lifecycle validation.

Implement:

1. Allowed project status transitions.
2. Allowed task status transitions.
3. Guard: task cannot move to `ready` with missing capabilities.
4. Guard: task cannot move to `merged` without review approval.

`asec/tools/permissions.py`

Permission classification for tool requests.

Implement deterministic classifier:

1. Read-only file inspection -> `read_only`.
2. Git status/diff/log -> `read_only`.
3. Writes inside owned paths -> `workspace_write`.
4. Configured tests -> `test_execution`.
5. Dependency installs -> `dependency_install`.
6. Network calls -> `network_access`.
7. Secret access -> `credential_access`.
8. Git merge -> `git_merge`.
9. Deployment commands -> `deployment`.
10. Destructive commands -> `destructive`.

Default gates:

1. Allow and log: `read_only`, approved `workspace_write`, `test_execution`.
2. Require approval: dependency install, network, credential, git merge, deployment.
3. Deny by default: destructive.

`asec/ownership.py`

Path ownership checks.

Implement:

1. Normalize paths relative to project root.
2. Prevent path traversal.
3. Check requested write paths against `owned_paths`.
4. Support future domain/folder locks.

`asec/audit.py`

Append-only audit event creation.

Events to support first:

1. `project.created`
2. `task.created`
3. `task.transitioned`
4. `tool.requested`
5. `tool.approved`
6. `tool.denied`
7. `tool.executed`
8. `prompt.registered`
9. `review.created`
10. `failure.created`

`asec/artifacts.py`

Artifact writing and hashing.

Implement:

1. Create artifact directories.
2. Write JSON/text artifacts.
3. Compute content hash.
4. Store artifact record in DB.
5. Return artifact ID/ref.

`asec/prompt_contracts/registry.py`

Prompt seed registry.

Implement:

1. Scan root `prompts/*.md`.
2. Map filenames to candidate roles.
3. Register as `seed` prompt definitions.
4. Store runtime prompt identity and schema references only. Prompt validation belongs to the development/test process, not runtime prompt registration.

`asec/capabilities.py`

Capability records and checks.

Implement:

1. Create/list capabilities.
2. Mark capability available/missing.
3. Determine whether a task has missing required capabilities.

`asec/reviews.py`

Structured review records.

Implement:

1. Create review.
2. Check whether task has approval.
3. Support verdicts: `approve`, `request_changes`, `block`, `needs_human`.

`asec/failures.py`

Failure taxonomy records.

Implement:

1. Create failure.
2. Validate category and resolution strategy.
3. Attach failure to task.

### Tool Execution

`asec/tools/__init__.py`

Package marker.

`asec/tools/registry.py`

Define known Phase 0 tool types:

1. `dry_run`
2. `read_file`
3. `list_files`
4. `git_status`
5. `test_command`

`asec/tools/executor.py`

Execute only approved Phase 0 tool requests.

Phase 0 execution rules:

1. `dry_run` validates and logs without side effects.
2. `read_file` reads files under project root.
3. `list_files` lists files under project root.
4. `git_status` runs git with a local safe-directory override.
5. `test_command` runs an allowlisted command with timeout.
6. No shell string execution for arbitrary commands.
7. Destructive commands are denied.

`asec/tools/results.py`

Normalize tool results:

1. Exit code.
2. Stdout artifact.
3. Stderr artifact.
4. Duration.
5. Summary.
6. Error class.

### Model Clients

`asec/model_clients/__init__.py`

Package marker.

`asec/model_clients/base.py`

Define abstract model client:

1. `ModelClient`
2. `ModelRequest`
3. `ModelResponse`

Do not bind orchestration logic to Codex directly.

`asec/model_clients/codex_cli.py`

Codex CLI adapter skeleton.

Phase 0 behavior:

1. Build command arguments.
2. Support dry-run mode.
3. Capture stdout/stderr/exit code.
4. Do not use it for autonomous implementation yet.

### Workflows

`asec/workflows/__init__.py`

Package marker.

`asec/workflows/task_lifecycle.py`

LangGraph-first workflow placeholder for task lifecycle.

Phase 0 requirement:

1. Keep it thin.
2. Use domain functions from `states.py`, `audit.py`, and `storage/db.py`.
3. Do not store core business state only inside LangGraph.

## Tests to Write First

`tests/test_projects.py`

1. DB initializes.
2. Project can be created.
3. Project creation writes audit event.

`tests/test_tasks.py`

1. Task can be created with acceptance criteria and owned paths.
2. Task without acceptance criteria is rejected.
3. Invalid task transition is rejected.
4. Task cannot move to `ready` with missing capabilities.

`tests/test_permissions.py`

1. Read-only tools classify as `read_only`.
2. Dependency install classifies as `dependency_install`.
3. Network command classifies as `network_access`.
4. Destructive command classifies as `destructive`.
5. Destructive command is denied by default.

`tests/test_ownership.py`

1. Write inside owned path is allowed.
2. Write outside owned path is denied.
3. Path traversal is denied.

`tests/test_audit.py`

1. Audit event is append-only.
2. Audit event stores actor, event type, target, and JSON metadata.

`tests/test_prompts.py`

1. Prompt seeds can be scanned.
2. Prompt seeds register as `seed`.
3. Prompt definitions include runtime identity metadata such as role, source path, version, status, and schema references.

`tests/test_tool_executor.py`

1. Dry-run tool request succeeds without side effects.
2. Read-only file request succeeds under project root.
3. Request outside project root is denied.
4. Git status uses safe-directory handling.
5. Test command logs stdout/stderr artifacts.

## Implementation Order

1. Add root package files: `pyproject.toml`, `.gitignore`, `README.md`.
2. Add package skeleton and constants.
3. Add config, artifacts, DB schema, and DB initialization.
4. Add models and validators.
5. Add project/task creation and audit events.
6. Add state transition validation.
7. Add capabilities and readiness checks.
8. Add permissions and ownership checks.
9. Add prompt seed registry.
10. Add tool request/result records.
11. Add dry-run/read-only tool executor.
12. Add test-command executor with timeout.
13. Add review and failure records.
14. Add model-client base and Codex CLI adapter skeleton.
15. Add LangGraph task lifecycle placeholder.
16. Add CLI commands over the implemented services.
17. Add tests incrementally as each module is built.

## Definition of Done for Phase 0 Implementation

1. `asec init` creates `.asec/state.db` and artifact directories.
2. A project can be created and listed.
3. A task can be created with owned paths and acceptance criteria.
4. Invalid task creation is rejected.
5. Task transitions are validated.
6. Missing capabilities block `ready`.
7. Tool requests are classified.
8. Destructive requests are denied by default.
9. Writes outside owned paths are denied.
10. Tool execution writes result artifacts.
11. Prompt seeds register as `seed`.
12. Reviews and failures can be recorded.
13. Codex CLI adapter exists behind the model-client interface.
14. LangGraph placeholder exists without owning domain state.
15. Tests cover the first acceptance criteria.

## Explicit Deferrals

1. No autonomous multi-agent sprint execution.
2. No PM interview graph implementation.
3. No architecture council graph implementation.
4. No AST parsing or stub regeneration.
5. No embeddings.
6. No distributed locks.
7. No deployment automation.
8. No external dashboard.
9. No arbitrary shell execution.
10. No raw secret exposure.
