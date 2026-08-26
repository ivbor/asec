# Policies

The policies package owns shared decision vocabulary and adapters over existing
deterministic policy decisions.

Policy code should make workflow meanings explicit without taking over hard safety
gates from domain modules.

## Outcome Vocabulary

- `accept`: evidence satisfies the relevant gate.
- `request_changes`: the result is reviewable but incomplete or inconsistent.
- `retryable_block`: local retry is possible after correction.
- `hard_block`: execution cannot proceed until an external condition changes.
- `needs_operator`: human/operator decision is required.
- `needs_pm`: client/product clarification is required.
- `needs_capability`: a missing tool, dependency, command, or capability must be
  implemented, configured, approved, or waived.
- `failed`: execution failed without useful reviewable evidence.

## Ownership

- `control/` owns task lifecycle and capability gates.
- `tools/` owns tool schemas, permissions, allowlists, locks, and execution safety.
- `worker/` owns worker-result evidence contracts and local review assembly.
- `review/` owns merge readiness, failure classification, and existing worker triage.
- `model_clients/` owns model invocation error classification.
- `policies/` owns common outcome vocabulary and mappings across those domains.

## Current Scope

This package initially wraps existing behavior. It should not broaden autonomy or weaken
hard gates. Existing action strings remain available until graph and interface callers
are migrated deliberately.

## Product Acceptance

`product_acceptance.py` is the product-level check above node execution success. A node
can complete its own work while the product objective is still unsatisfied. Product
acceptance uses discrete statuses:

- `completed`: the worker result has deliverable evidence tied to the objective.
- `completed_with_minor_issues`: code changed, but verification evidence is incomplete.
- `blocked_with_actionable_reason`: the worker did not complete work, but produced a
  structured blocker.
- `failed_in_execution`: execution failed before producing reviewable product evidence.
- `failed_product_goal`: the worker result does not satisfy the product objective.
- `false_success`: the workflow marked an implementation task successful without code
  changes or a blocker.

The goal is to make product failures observable even when individual graph nodes report
successful internal execution.
