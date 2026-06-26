# Phase 0 Implementation Slice

This is the smallest useful implementation slice for Phase 0.

## Objective

Create a local, supervised control plane that can define projects, tasks, capabilities, tool requests, tool results, reviews, failures, and audit artifacts.

The implementation should prove that the system can persist and transition work safely before introducing sophisticated agents.

## Suggested First Build

1. Define schemas for Phase 0 entities.
2. Implement a state transition validator.
3. Implement permission classification for tool requests.
4. Implement path ownership checks for workspace writes.
5. Implement append-only audit logging.
6. Implement a unified model-client interface.
7. Implement a minimal CLI for creating a project and task.
8. Implement a dry-run tool executor that validates and logs requests.
9. Implement a real read-only tool execution path.
10. Implement a real test-command execution path with timeout.
11. Implement review and failure records.
12. Register prompt seeds as versioned, non-production role prompt candidates.
13. Implement a Codex CLI adapter behind the model-client interface.

## Minimal CLI Commands

```text
asec project create
asec task create
asec task show
asec task transition
asec capability check
asec tool request
asec tool approve
asec tool run
asec audit show
```

`asec` means agentic software engineering company. The name is only a placeholder.

## Storage Recommendation

Start with SQLite plus artifact files.

Reasons:

1. It is local and simple.
2. It gives real schema constraints.
3. It can support transactional state transitions.
4. It keeps the migration path to Postgres clear.
5. It avoids premature infrastructure work.

Suggested layout:

```text
.asec/
  state.db
  artifacts/
    prompts/
    model-outputs/
    tool-results/
    diffs/
    test-logs/
    reviews/
    failures/
    stubs/
    summaries/
```

File-only persistence would mean storing state directly as JSON, YAML, Markdown, or similar files. It is useful for human-readable artifacts, but it is weaker than SQLite for transactions, locks, resumability, and querying. For that reason, Phase 0 should use SQLite for structured state and files for large artifacts.

## Workflow Recommendation

Start with LangGraph for workflow orchestration. Keep project/task state, state transitions, and persisted records independent of LangGraph-specific objects so the workflow layer can be replaced or optimized later.

## Git Workspace Note

This workspace has been initialized as a git repository and can be used as the first dogfood repo. The current process may need either a local `safe.directory` override on git commands or an explicit git safe-directory configuration before automated worker execution.

## First Acceptance Tests

1. A project can be created and persisted.
2. A task can be created with acceptance criteria and owned paths.
3. A task without acceptance criteria is rejected.
4. A task cannot move from `planned` to `ready` if required capabilities are missing.
5. A workspace write request outside owned paths is denied.
6. A destructive tool request is denied by default.
7. A test execution request is logged with command, exit code, duration, and output refs.
8. Every state transition creates an audit artifact.
9. A failed task can be classified into one of the failure categories.
10. A review can block a merge.
11. Prompt seeds can be listed with role, source path, version/status, and validation status.

## Phase 0 Non-Goals

1. No PM interview implementation yet.
2. No architecture council implementation yet.
3. No parallel worker execution yet.
4. No AST parser yet.
5. No embedding system yet.
6. No deployment automation.
7. No external client dashboard.
