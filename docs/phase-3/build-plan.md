# Phase 3 Build Plan

This plan records the implemented Phase 3 sprint planning and worker readiness scope.

## Build Principles

1. Do deterministic schema and lifecycle work before model-generated sprint plans.
2. Require approved architecture readiness before sprint planning.
3. Link sprint plans to exact architecture package revisions.
4. Keep task candidates structured and auditable.
5. Require human sprint approval before worker dispatch.
6. Reuse approval ledger, artifacts, audit events, team boundaries, and capability records.
7. Keep Phase 3 independent from autonomous merge or deployment.
8. Treat missing capability waivers as authorization to implement the missing capability or analyze alternatives, not as permission to ignore the gap.
9. Classify model/LLM failures deterministically before they reach monitoring or operator review.
10. Later phases must reuse existing LLM error classes unless they introduce a new tested failure mode.

## Proposed File Tree

```text
asec/
  architecture_versions.py
  events.py
  evals/invocation_storage.py
  evals/sprint_planning_runner.py
  evals/sprint_planning_scoring.py
  model_errors.py
  model_invocations.py
  sprint_plans.py
  sprint_tasks.py
  capability_reports.py
  models.py
  cli.py
  schema.sql
tests/
  test_architecture_versions.py
  test_events.py
  test_model_errors.py
  test_model_invocations.py
  test_sprint_planning_evals.py
  test_sprint_plans.py
  test_sprint_tasks.py
  test_capability_reports.py
```

## Schema Additions

`architecture_package_revisions`

Recommended fields:

1. `id`
2. `architecture_package_id`
3. `project_id`
4. `version`
5. `supersedes_package_id`
6. `requirements_history_id`
7. `approval_id`
8. `created_at`

`sprint_plans`

Recommended fields:

1. `id`
2. `project_id`
3. `architecture_package_id`
4. `architecture_revision_id`
5. `number`
6. `goal`
7. `status`
8. `task_candidate_ids`
9. `capacity_budget`
10. `token_budget`
11. `approved_by`
12. `approved_at`
13. `created_at`
14. `updated_at`

`sprint_task_candidates`

Recommended fields:

1. `id`
2. `sprint_plan_id`
3. `project_id`
4. `team_boundary_id`
5. `title`
6. `goal`
7. `owner_role`
8. `owned_paths`
9. `dependencies`
10. `required_capabilities`
11. `acceptance_criteria`
12. `test_expectations`
13. `risk_notes`
14. `status`
15. `created_at`
16. `updated_at`

`capability_check_reports`

Recommended fields:

1. `id`
2. `sprint_plan_id`
3. `project_id`
4. `available_capabilities`
5. `missing_capabilities`
6. `waived_capabilities`
7. `ready`
8. `created_at`
Implemented.

`model_invocation_results`

Recommended fields:

1. `id`
2. `project_id`
3. `task_id`
4. `role`
5. `prompt_definition_id`
6. `model`
7. `exit_code`
8. `error_class`
9. `retryable`
10. `resolution_strategy`
11. `provider_error_code`
12. `prompt_ref`
13. `output_ref`
14. `stderr_ref`
15. `token_usage`
16. `metadata`
17. `created_at`

Implemented with SQLite metadata rows and JSON/text artifacts for prompt, output, and stderr payloads.

## LLM Error Taxonomy

Phase 3 should introduce deterministic LLM error classes:

| Error Class | Meaning | Default Retryable | Default Resolution |
| --- | --- | --- | --- |
| `none` | Model call and validation succeeded | no | continue |
| `transport_error` | CLI/API process failed, network failed, or provider endpoint was unavailable | yes | retry_same_task |
| `auth_error` | Missing credentials, invalid key, or permission denied | no | ask_human |
| `rate_limited` | Provider throttling or quota wait condition | yes | retry_same_task |
| `timeout` | Model call exceeded configured runtime | yes | retry_same_task |
| `context_overflow` | Prompt/input exceeded model context limits | no | split_task |
| `empty_output` | Model call returned successfully but content was empty | yes | retry_same_task |
| `malformed_output` | Content could not be parsed as required JSON or envelope | yes | reformulate_task |
| `schema_invalid` | Parsed content failed deterministic output schema or model validation | no | reformulate_task |
| `policy_blocked` | Provider refused or blocked the request | no | ask_human |
| `quality_regression` | Structurally valid output failed deterministic eval expectations | no | reformulate_task |
| `unknown_model_error` | Failure did not match a known class | no | ask_human |

## LLM Error Implementation Plan

1. Add `asec/model_errors.py`.
   - Define `MODEL_ERROR_CLASSES`.
   - Define `ModelErrorClassification`.
   - Implement `classify_model_response(response, validation=None, score=None)`.
   - Map classes to `retryable` and `resolution_strategy`.
   - Done.

2. Extend model/eval result records.
   - Keep `ModelResponse` provider-neutral.
   - Add optional `error_class`, `retryable`, and `resolution_strategy` fields to eval output JSON.
   - Preserve raw `exit_code`, `stderr`, `model`, and `token_usage`.
   - Done for PM eval replay/live outputs.
   - Done for architecture eval replay/live outputs.
   - Done for sprint-planning eval replay/live outputs.

3. Classify current exposed model paths.
   - PM eval live runs. Done.
   - PM eval replay runs. Done.
   - Architecture eval live runs. Done.
   - Architecture eval replay runs. Done.
   - Sprint-planning eval live runs. Done.
   - Sprint-planning eval replay runs. Done.
   - Replay scoring paths when output is malformed, schema-invalid, or quality-regressed. Done.

4. Add deterministic tests.
   - `exit_code != 0` with stderr auth wording maps to `auth_error`.
   - `exit_code != 0` with rate-limit wording maps to `rate_limited`.
   - timeout wording maps to `timeout`.
   - context-limit wording maps to `context_overflow`.
   - empty content maps to `empty_output`.
   - invalid JSON maps to `malformed_output`.
   - parseable JSON that fails schema/model validation maps to `schema_invalid`.
   - valid schema that fails eval expectations maps to `quality_regression`.
   - unknown nonzero failures map to `unknown_model_error`.

5. Update documentation.
   - Add the taxonomy to Phase 3 docs.
   - Add a roadmap rule: later phases reuse these error classes or add new classes with tests in the same phase.

6. Keep out of scope for this pass.
   - No dashboard aggregation.
   - No provider-specific SDK adapter beyond string-based stderr/exit-code classification.
   - No automatic retry scheduler.

7. Add `model_invocation_results` persistence.
   - Store queryable metadata in SQLite.
   - Store full prompt, output, and stderr payloads as artifacts.
   - Link rows to prompt/output/stderr artifact IDs.
   - Record audit events when invocations are stored.
   - Done.

8. Integrate live eval storage.
   - PM live evals persist model invocation rows. Done.
   - Architecture live evals persist model invocation rows. Done.
   - Sprint-planning live evals persist model invocation rows. Done.
   - Run JSON records link to `model_invocation_id`. Done.

9. Add broker/pub-sub collection.
   - Future model invocation producers should emit events.
   - The SQLite/artifact ledger should become a persistence sink subscriber.
   - Local broker abstraction with topic and wildcard subscriptions. Done.
   - Storage subscriber integration. Done.
   - Live eval invocation producers emit `model_invocation.completed`. Done.

## Module Responsibilities

`asec/architecture_versions.py`

1. Create package revision records. Done.
2. Link package revisions to approvals and requirements history. Done.
3. Record supersession relationships. Done.

`asec/sprint_plans.py`

1. Create/list/show sprint plans. Done.
2. Validate sprint approval readiness. Done.
3. Approve sprint plans through the approval ledger. Done.
4. Block stale architecture.

`asec/sprint_tasks.py`

1. Create/list task candidates. Done.
2. Validate owner, paths, acceptance criteria, tests, and dependencies.
3. Promote candidates to executable tasks only after sprint approval. Done.

`asec/capability_reports.py`

1. Compare task required capabilities against configured capabilities. Done.
2. Produce readiness reports. Done.
3. Track missing and waived capabilities. Done.
4. Feed execution gates that require availability or explicit waiver handling. Done.

`asec/cli.py`

Add `sprint` command group. Done.

`asec/model_invocations.py`

1. Persist model invocation metadata in SQLite. Done.
2. Store prompt, output, and stderr payloads as artifacts. Done.
3. Support query filters for role and error class. Done.
4. Record audit events for stored invocations. Done.

`asec/evals/invocation_storage.py`

1. Build `model_invocation.completed` events for eval model calls. Done.
2. Persist invocation events through `ModelInvocationStorageSubscriber`. Done.
3. Preserve run JSON links to stored invocation IDs. Done.

`asec/events.py`

1. Define typed event envelopes. Done.
2. Provide local synchronous topic subscriptions. Done.
3. Support wildcard subscribers for monitoring sinks. Done.
4. Support unsubscribe for lifecycle control. Done.

## Build Order

1. Add architecture package revision model and schema. Done.
2. Add sprint plan model and schema. Done.
3. Add task candidate model and schema. Done.
4. Implement sprint plan create/list/show. Done.
5. Implement task candidate create/list. Done.
6. Add capability readiness report. Done.
7. Add sprint approval guard. Done.
8. Add approval ledger integration. Done.
9. Add task promotion. Done.
10. Add capability execution gate with waiver handling. Done.
11. Add CLI commands. Done.
12. Add worker dispatch readiness gate. Done.
13. Add sprint-planner prompt contract and deterministic architecture-to-sprint eval fixtures. Done.
14. Add operator-facing sprint-planning eval commands. Done.
15. Add LLM-specific error taxonomy and classifier. Done.
16. Integrate LLM error classification into PM, architecture, and sprint-planning eval outputs.
    - PM eval output integration. Done.
    - Architecture eval output integration. Done.
    - Sprint-planning eval output integration. Done.
17. Add model invocation result ledger with SQLite metadata and artifact payloads. Done.
18. Integrate live eval model invocation storage. Done.
19. Add broker/pub-sub event collection infrastructure for model invocations. Done.
20. Refactor model invocation storage behind a broker subscriber. Done.
21. Add docs and tests.
    - Phase 1 -> Phase 2 -> Phase 3 integration tests. Done.
    - Local broker invocation/error handling integration tests. Done.

## Verification

Run:

```bash
python -m pytest --cov=asec --cov-report=term-missing
```

## Exit Criteria

1. Approved architecture can produce a draft sprint plan.
2. Sprint plans are linked to architecture package revisions.
3. Sprint approval is blocked until task candidates are complete.
4. Sprint approval creates audit and approval records.
5. Capability gaps are inspectable before dispatch.
6. Worker dispatch remains blocked without sprint approval. Done.
7. Sprint-planner prompt changes are checked by static and replay evals. Done.
8. Model/LLM failures have a shared monitoring-ready taxonomy. Done.
9. Model/LLM classifications are exposed in PM eval replay/live outputs. Done.
10. Model/LLM classifications are exposed in architecture eval replay/live outputs. Done.
11. Model/LLM classifications are exposed in sprint-planning eval replay/live outputs. Done.
12. Model invocation results can be persisted as queryable metadata plus prompt/output/stderr artifacts. Done.
13. Live eval model invocations are persisted and linked from run JSON. Done.
14. Local broker/pub-sub infrastructure can deliver invocation events to subscribers. Done.
15. Live eval invocation collection emits broker events and persists through a storage subscriber. Done.
16. Phase 1 -> Phase 2 -> Phase 3 integration tests verify requirements, architecture, sprint planning, capability readiness, approval, and task promotion continuity. Done.
17. Invocation and LLM error handling integration tests use the in-process broker path without an external broker client. Done.

## Deferred Scope

1. Full lifecycle semantic drift testing is deferred to Phase 8.
2. Phase 3 tests enforce deterministic traceability and state continuity, but they do not claim to measure long-horizon meaning preservation after implementation, review, and feedback loops.
3. External broker adapters are deferred until cross-process event collection is needed.
