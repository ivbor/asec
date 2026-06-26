# Phase 0 Foundations and Constraints

This document defines the first implementation boundary for the agent-based software engineering company described in `plan.md` and `roadmap.md`.

Phase 0 does not build the full autonomous company. It establishes the minimum durable substrate needed before PM agents, architecture agents, sprint planners, and worker agents can operate safely.

## Phase 0 Goal

Create the execution model, state model, audit model, and safety boundaries for a supervised agentic engineering organization.

The system should be able to represent work, persist state, execute gated tool calls, isolate worker changes, and produce an audit trail before any complex multi-agent sprint automation is attempted.

## Baseline Assumptions

These assumptions should be confirmed or revised before implementation:

1. The first version runs on one host.
2. The first version is supervised by a human operator.
3. The first version supports one project repository at a time.
4. The first version supports one primary implementation stack at a time.
5. Parallelism is limited to sprint worker branches or worktrees, not distributed infrastructure.
6. All risky external actions require human approval.
7. The system can dogfood on its own repository once the basic loop exists.
8. Generated code is not trusted until reviewed and tested.
9. Token and cost savings are hypotheses that must be measured.
10. The orchestrator must keep enough stable state to resume after interruption.
11. The orchestrator is implemented in Python unless later benchmarks justify rewriting specific components.
12. AST stubbing and embeddings are deferred until the core management loop can handle larger repositories.
13. Prompts in the root `prompts/` folder are seed material, not production prompts.

## Core Entities

### Project

Represents a client or internal software goal.

Required fields:

1. `id`
2. `name`
3. `description`
4. `repo_path`
5. `status`
6. `created_at`
7. `updated_at`
8. `owner`
9. `current_phase`
10. `active_sprint_id`

Recommended statuses:

1. `initialized`
2. `requirements`
3. `architecture`
4. `planning`
5. `executing`
6. `reviewing`
7. `blocked`
8. `delivered`
9. `archived`

### Requirements

Represents structured product understanding.

Required fields:

1. `project_id`
2. `confirmed_requirements`
3. `assumptions`
4. `open_questions`
5. `acceptance_criteria`
6. `non_functional_requirements`
7. `out_of_scope`
8. `approval_status`
9. `approved_by`
10. `approved_at`

### Architecture Decision

Represents a decision made by the architecture council.

Required fields:

1. `id`
2. `project_id`
3. `title`
4. `context`
5. `decision`
6. `consequences`
7. `alternatives_considered`
8. `status`
9. `owner`
10. `created_at`
11. `supersedes`

Recommended statuses:

1. `proposed`
2. `approved`
3. `rejected`
4. `superseded`

### Sprint

Represents a planned execution interval.

Required fields:

1. `id`
2. `project_id`
3. `number`
4. `goal`
5. `status`
6. `task_ids`
7. `capacity_budget`
8. `token_budget`
9. `started_at`
10. `completed_at`

Recommended statuses:

1. `planned`
2. `approved`
3. `running`
4. `blocked`
5. `review`
6. `complete`
7. `cancelled`

### Task

Represents a bounded unit of work assigned to an agent or human.

Required fields:

1. `id`
2. `project_id`
3. `sprint_id`
4. `title`
5. `goal`
6. `owner_role`
7. `status`
8. `dependencies`
9. `owned_paths`
10. `allowed_tools`
11. `required_capabilities`
12. `context_bundle_id`
13. `acceptance_criteria`
14. `test_expectations`
15. `max_attempts`
16. `attempt_count`
17. `created_at`
18. `updated_at`

Recommended statuses:

1. `planned`
2. `blocked`
3. `ready`
4. `running`
5. `needs_review`
6. `changes_requested`
7. `failed`
8. `merged`
9. `superseded`
10. `cancelled`

### Capability

Represents an integration, tool, credential, command, or environment requirement.

Required fields:

1. `id`
2. `name`
3. `kind`
4. `status`
5. `scope`
6. `risk_level`
7. `approval_required`
8. `configured_by`
9. `last_checked_at`

Recommended kinds:

1. `filesystem`
2. `shell`
3. `git`
4. `package_manager`
5. `test_runner`
6. `model_provider`
7. `external_api`
8. `database`
9. `deployment`
10. `secrets`

Recommended statuses:

1. `available`
2. `missing`
3. `expired`
4. `blocked`
5. `requires_approval`

### Tool Request

Represents a requested action from an agent.

Required fields:

1. `id`
2. `project_id`
3. `task_id`
4. `requesting_agent`
5. `tool_name`
6. `arguments`
7. `working_directory`
8. `permission_class`
9. `schema_validation_status`
10. `lock_keys`
11. `approval_status`
12. `status`
13. `created_at`
14. `started_at`
15. `completed_at`

Recommended statuses:

1. `requested`
2. `validated`
3. `waiting_for_lock`
4. `waiting_for_approval`
5. `running`
6. `succeeded`
7. `failed`
8. `cancelled`
9. `denied`

### Tool Result

Represents the completed result of a tool request.

Required fields:

1. `tool_request_id`
2. `exit_code`
3. `stdout_ref`
4. `stderr_ref`
5. `result_summary`
6. `artifacts`
7. `error_class`
8. `duration_ms`
9. `token_usage`

### Task Result

Represents a worker attempt outcome.

Required fields:

1. `id`
2. `task_id`
3. `attempt_number`
4. `status`
5. `changed_files`
6. `diff_ref`
7. `test_results`
8. `review_notes`
9. `failure_reason`
10. `created_at`

Recommended statuses:

1. `success`
2. `partial`
3. `failed`
4. `blocked`

### Review

Represents engineering lead or automated review.

Required fields:

1. `id`
2. `task_id`
3. `reviewer_role`
4. `verdict`
5. `findings`
6. `required_changes`
7. `tests_reviewed`
8. `architecture_alignment`
9. `created_at`

Recommended verdicts:

1. `approve`
2. `request_changes`
3. `block`
4. `needs_human`

### Failure

Represents a classified failure.

Required fields:

1. `id`
2. `task_id`
3. `category`
4. `summary`
5. `root_cause`
6. `owner`
7. `resolution_strategy`
8. `created_followup_tasks`
9. `status`

Recommended categories:

1. `missing_credentials`
2. `unclear_requirements`
3. `architecture_conflict`
4. `implementation_error`
5. `test_failure`
6. `tool_failure`
7. `scope_too_large`
8. `dependency_blocked`
9. `context_missing`
10. `merge_conflict`

Recommended resolution strategies:

1. `retry_same_task`
2. `reformulate_task`
3. `split_task`
4. `substitute_task`
5. `remove_task`
6. `ask_human`
7. `request_integration`

### Code Summary

Represents compressed code context.

Required fields:

1. `id`
2. `project_id`
3. `scope_type`
4. `scope_path`
5. `source_hash`
6. `summary`
7. `stub_ref`
8. `dependencies`
9. `dependents`
10. `embedding_ref`
11. `generated_at`

Recommended scope types:

1. `file`
2. `module`
3. `domain`
4. `architecture`

### Prompt Definition

Represents a versioned role prompt candidate or production prompt.

Required fields:

1. `id`
2. `role`
3. `source_path`
4. `version`
5. `status`
6. `input_schema_ref`
7. `output_schema_ref`
8. `evaluation_status`
9. `notes`

Recommended statuses:

1. `seed`
2. `draft`
3. `validated`
4. `deprecated`

## Permission Model

Tool permissions should be deterministic before model judgment is used.

| Permission Class | Examples | Default Gate |
| --- | --- | --- |
| `read_only` | read files, inspect git status, list tasks | allow and log |
| `workspace_write` | edit files inside assigned workspace | allow if task owns path |
| `test_execution` | run tests, lint, type checks | allow with timeout |
| `dependency_install` | install packages | require approval |
| `network_access` | call external APIs, package registries | require approval |
| `credential_access` | read or use secrets | require approval and scope check |
| `git_branching` | create branches/worktrees | allow and log |
| `git_merge` | merge task branch | require review approval |
| `deployment` | deploy or modify infrastructure | require explicit human approval |
| `destructive` | delete data, reset branches, drop databases | deny by default |

## Tool Execution Flow

```text
agent
  -> tool_request
  -> schema validation
  -> permission classification
  -> ownership/path check
  -> lock acquisition
  -> approval gate if required
  -> execute with timeout
  -> store result and artifacts
  -> update task state
  -> return result summary to agent
```

## Locking Model

The first version can use single-host locks.

Lock keys:

1. `repo:{project_id}`
2. `path:{project_id}:{path}`
3. `tool:{tool_name}`
4. `task:{task_id}`
5. `capability:{capability_id}`
6. `merge_queue:{project_id}`

Rules:

1. Reads usually do not need exclusive locks.
2. Writes require path-level locks.
3. Merges require the project merge queue lock.
4. Tool-specific locks are used for tools with shared mutable state.
5. Locks must have timeouts and owner metadata.

## Workspace Isolation

Recommended MVP model:

1. One git branch or worktree per task.
2. Worker receives only the context bundle and allowed path list.
3. Worker may propose changes outside owned paths, but cannot apply them without review.
4. Merge happens only through engineering lead review.
5. Post-merge checks run before the sprint is marked successful.

Branch naming:

```text
task/{sprint_number}-{task_slug}-{task_id}
```

## Artifact Storage

Artifacts should be append-only where practical.

Required artifact types:

1. `prompt`
2. `model_output`
3. `tool_request`
4. `tool_result`
5. `diff`
6. `test_log`
7. `review_report`
8. `failure_report`
9. `stub`
10. `summary`
11. `architecture_decision`
12. `prompt_definition`

Minimum metadata:

1. `id`
2. `project_id`
3. `task_id`
4. `artifact_type`
5. `content_ref`
6. `content_hash`
7. `created_by`
8. `created_at`

## Phase 0 Exit Criteria

Phase 0 is complete when:

1. The state model is approved.
2. The task lifecycle is approved.
3. Permission classes and default gates are approved.
4. Workspace isolation rules are approved.
5. Audit artifact types are approved.
6. Open questions are answered or explicitly deferred.
7. The initial risk register has owners and mitigations.
