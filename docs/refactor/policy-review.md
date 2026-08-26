# Policy Review

This document inventories the current policy surface and proposes where each policy
type should live before broader autonomy is expanded.

## Current Policy Surfaces

### Prompts

Prompt files define role boundaries, quality bars, and output contracts:

- `prompts/project_manager.md`: requirement completeness, client-question behavior,
  and PM role limits.
- `prompts/software_architect.md`: architecture proposal scope, ADR quality, security,
  API boundary, testing strategy, and approval limits.
- `prompts/sprint_planner.md`: sprint task packaging, owned paths, capabilities, and
  no-microtask rules.
- `prompts/team_and_team_lead.md`: team decomposition, local review, path expansion
  judgment, maintainability/readability review, and aggregation.
- `prompts/general_software_engineer.md`: worker behavior, supervised tool use,
  deliverable evidence, maintainability checks, coverage expectations, and blocker
  reporting.
- `prompts/engineering_lead.md`: architecture review, worker review, blocker triage,
  code audit, follow-up proposal, merge-readiness review, and failure triage.
- `prompts/architecture_reentry_gate.md`: architecture re-entry decision behavior.

Prompt policy should stay advisory or role-defining. It should not be the only place
where safety, state transitions, ownership, tool execution, or merge gates are enforced.

### Prompt Contract Tests

`tests/prompt_contracts/checks.py` validates prompt text markers and expected output
schemas.

These checks are prompt-development tests. They should verify that prompts ask for the
right structure, but they should not become runtime policy. Runtime code may use the
same schema expectations only through explicit parsers/validators owned by the relevant
domain.

### Control State Gates

`asec/control/states.py` owns task lifecycle invariants:

- allowed task status transitions;
- missing capability checks;
- explicit capability waiver rules;
- required context bundle before worker execution;
- approved sprint plan evidence before dispatch;
- approved review and test evidence before merge.

These are hard deterministic gates and should remain in code. Interfaces and model
nodes should call these services rather than reimplementing the same checks.

### Tool Policy

Tool policy is split across:

- `asec/tools/schemas.py`: argument schema validation.
- `asec/tools/permissions.py`: broad permission class classification.
- `asec/tools/allowlist.py`: exact allowlist policy for `test_command`.
- `asec/tools/execution.py`: workdir normalization, tool routing, stale-map marking,
  lock keys, and execution error classification.
- `asec/worker/tool_loop.py`: worker-facing supervised tool-loop interpretation, outside
  repo mutation blocking, narrow read enforcement, missing-file correction, and trace
  shaping.

Hard safety belongs in `tools/` and `control/`: outside-repo writes, arbitrary command
execution, schema validity, locks, and allowlist constraints. Worker-facing retry advice
can remain in `worker/tool_loop.py`, but should be treated as review feedback, not the
source of truth for permission.

### Worker Local Review

`asec/worker/subloop_reviews.py` turns triage into local team-lead review decisions.
It enforces:

- result evidence requirements;
- deliverable consistency;
- no-change acceptance conditions;
- blocked/request-changes/approve mapping;
- regression coverage expectations for code changes;
- maintainability-related pressure through task intent checks.

This is currently a mix of hard evidence checks and team-lead review policy. It should
be split conceptually:

- evidence invariants: deterministic code;
- review recommendations: team-lead policy module;
- model-assisted maintainability judgment: prompt/model node, with deterministic checks
  only for impossible claims.

### Worker Triage

`asec/review/triage_policy.py` classifies worker results into actions:

- transport or missing artifact failures;
- unclear requirements;
- ownership blockers;
- tool policy blockers;
- tool contract errors;
- result contract errors;
- blocker follow-up relations;
- implementation review eligibility.

This is a deterministic classifier and should become part of a generalized policy
package. It is not operator policy by itself; it should produce recommended actions and
explanations for graph nodes, team leads, and future control-plane review surfaces.

### Path Expansion Policy

`asec/worker/path_expansions.py` handles:

- requested path normalization;
- inside-repo checks;
- already-owned-path denial;
- active lock/conflict checks;
- pending expansion conflicts;
- active task ownership conflicts;
- model-assisted team-lead argument review;
- expiration/revocation.

This is the clearest existing hybrid policy:

- deterministic conflict/scope checks belong in code;
- argument sufficiency belongs to the team-lead model review;
- operator-required status is appropriate when model review is unavailable or conflicts
  cannot be resolved locally.

### Merge And Quality Gates

`asec/review/merge_readiness.py` owns deterministic merge readiness:

- engineering review must approve;
- operator decision must accept;
- worker run status must be accepted;
- required test evidence must be present;
- changed files must respect owned paths;
- tool failures must be resolved;
- conflicts must route to reconciliation.

`asec/review/quality_benchmarks.py` owns initial regression coverage policy:

- ASEC repo uses the ASEC coverage command and minimum.
- external repos require repo-specific verification/coverage discovery or implementation.

These are hard gates or project-level benchmark definitions. They should not be moved
into prompts. Prompts should remind models to satisfy them and explain missing evidence.

### Model Error Policy

`asec/model_clients/errors.py` classifies model invocation failures:

- transport, auth, rate limit, timeout;
- input/context size;
- empty/malformed/schema-invalid output;
- provider policy block;
- quality regression;
- unknown errors.

This belongs in model clients. Graph/review policy should consume the classification and
decide whether to retry, split, reformulate, ask PM, or ask the operator.

### Control-Plane Autonomy

`asec/control_plane/autonomy.py` has a very narrow safe policy:

- approved worker review can be accepted;
- request_changes, needs_human, and block verdicts become request_changes;
- unknown/no review does nothing.

This is deliberately conservative. Broader autonomy should not grow here until policies
are generalized and reviewed.

## Proposed Policy Ownership

### Hard Invariants

Hard invariants must be deterministic and enforced in code:

- task state transitions;
- capability and waiver gates;
- context-bundle requirement before worker execution;
- ownership and path-root boundaries;
- tool schemas, command allowlists, and forbidden command classes;
- lock conflicts;
- merge readiness;
- result contract impossibilities.

Owners:

- `control/` for project/task lifecycle gates;
- `tools/` for tool permission and execution gates;
- `worker/` for worker-result contract checks;
- `review/` for merge readiness and failure classification;
- `model_clients/` for model invocation error classification.

### Advisory Model Policy

Advisory policy should live in prompts and model nodes:

- maintainability/readability judgment;
- architecture tradeoff judgment;
- sprint packaging judgment;
- path expansion argument sufficiency;
- blocker explanation quality;
- PM clarification sufficiency;
- code-audit recommendation quality.

The model can recommend, explain, and ask for clarification. It should not directly
override hard gates.

### Deterministic Recommendation Policy

Some policies are not hard safety invariants, but should still be deterministic because
they coordinate workflow:

- worker result triage;
- blocked vs failed classification;
- retry vs request changes vs follow-up creation;
- stale/redundant task relation handling;
- safe auto-application of already-reviewed decisions.

These are now grouped into an explicit policy area:

```text
asec/policies/
  README.md
  control_plane.py
  failure_reports.py
  merge_readiness.py
  outcomes.py
  path_expansions.py
  post_merge.py
  reconciliation.py
  tools.py
  worker_subloop.py
  worker_team.py
  worker_triage.py
```

Current status: normalized outcome wrappers are in place without changing behavior.
`asec/policies/` defines the shared outcome vocabulary and maps existing local action,
status, and verdict fields to normalized policy outcomes for:

- worker triage;
- worker-team parent review;
- worker-subloop local review;
- tool request, execution, and test-command allowlist decisions;
- control-plane safe decisions and async-job unblocks;
- path expansion request/review/revoke/expire decisions;
- merge readiness;
- failure reports;
- reconciliation proposals;
- post-merge validation.

Most operational fields still exist for domain-specific side effects and legacy
inspection, but selected consumers now read normalized outcomes directly. The policy
outcome is exposed in returned dictionaries, graph/action metadata, audit events,
worker-review rows, worker-team parent-review decisions, worker tool traces, or trace
events depending on the owning domain.

## Problems To Fix Before Broader Autonomy

1. Runtime branching still partly uses domain-local fields.
   - Examples: `status`, `verdict`, `recommended_action`, `error_class`.
   - Worker-run acceptance now uses persisted worker-review `policy_outcome`.
   - Control-plane safe review decisions and queue views now expose and consume review
     policy outcomes.
   - Tool-loop result blocking and merge-readiness tool-failure inspection now consume
     tool policy outcomes.
   - Graph side effects still require exact domain action labels for PM clarification,
     follow-up proposal creation, and team-review retry selection.

2. Policy ownership is mixed.
   - Tool-loop code both executes worker tool requests and shapes policy feedback.
   - Worker local review both validates impossible evidence and decides review outcome.
   - Engineering-lead prompt owns several domains at once.

3. Some consumers still recompute from local fields instead of reading persisted
   outcomes.
   - Worker review rows now persist `policy_outcome`.
   - Worker tool traces now include `policy_outcome`.
   - Worker-team parent-review decisions now persist and emit `policy_outcome`.
   - Merge-readiness unresolved tool failures now include per-request/result
     `policy_outcome`.
   - Worker-triage graph actions now also expose stable `action_label` values while
     preserving the domain-specific `recommended_action` needed for side effects.
   - Tool-loop trace construction now uses shared helpers for sync and async paths.
   - The remaining cleanup is mostly richer evidence inputs for classifier decisions.

4. Some deterministic policies previously depended on string heuristics.
   - Worker-team task intent now uses explicit `task_intent` metadata:
     `task_kind`, `deliverable_types`, `requires_code_change`, `allows_no_change`,
     `requires_discovery`, and `scope_kind`.
   - Worker-result triage now uses structured `failure_records` with `error_class`,
     `source`, `retryable`, `operator_action`, and related request/status identifiers.
   - Narrow read enforcement now uses explicit `read_policy` metadata instead of
     title/goal marker words.
   - Unstructured worker failures are no longer parsed for hidden meaning; they are
     treated as result-contract problems requiring `failure_records` or a structured
     blocker report.

## Worker-Triage Action Labels

Stable action labels are now emitted alongside worker-triage recommendations:

- `needs_result` -> `worker_result_missing`
- `request_pm_clarification` -> `pm_clarification_required`
- `reject_attempt` -> `worker_attempt_rejected`
- `request_structured_blocker_or_follow_up` -> `structured_blocker_required`
- `request_denied_tool_command_correction` -> `denied_tool_command_correction_required`
- `request_tool_policy_remediation` -> `tool_policy_remediation_required`
- `request_tool_contract_correction` -> `tool_contract_correction_required`
- `request_result_contract_correction` -> `result_contract_correction_required`
- `implementation_review` -> `implementation_review_required`
- `needs_human_review` -> `human_review_required`
- `recheck_blocker_after_follow_up_completion` -> `blocker_recheck_required`
- `blocked_by_existing_follow_up` -> `existing_follow_up_blocks_retry`
- `create_follow_up_candidate` -> `follow_up_candidate_required`
- `needs_follow_up_candidate` -> `follow_up_candidate_missing`

The graph still branches on `recommended_action` because those values describe concrete
side effects. `action_label` is for logs, audit metadata, monitoring, and future control
plane views.

5. Model-assisted policy is uneven.
   - Path expansion uses a model for argument quality.
   - Maintainability/readability mostly lives in prompts plus deterministic evidence
     checks.
   - Broader autonomy should first define which judgments require a model and which are
     deterministic.

6. Safe control-plane autonomy is too narrow but correctly conservative.
   - It should not be broadened until worker triage, team-lead review, merge readiness,
     and operator review decisions share a common policy vocabulary.

## Recommended Next Steps

1. Define a shared policy vocabulary.
   - `hard_block`: cannot proceed until condition changes.
   - `retryable_block`: can retry after local correction.
   - `request_changes`: result is reviewable but insufficient.
   - `needs_operator`: human decision required.
   - `needs_pm`: client/product clarification required.
   - `needs_capability`: missing tool/dependency/capability must be implemented or waived.
   - `accept`: evidence satisfies gate.

   Status: initial vocabulary implemented in `asec/policies/outcomes.py`.

2. Create `asec/policies/README.md` and a thin policy facade.
   - Do not move all code at once.
   - Start by documenting existing owners and re-exporting current deterministic
     decisions.

3. Generalize worker triage outcomes.
   - Keep current behavior.
   - Replace ad hoc action strings with typed policy outcomes.
   - Preserve recommended operator action and reason.

   Status: first pass implemented as additive `policy_outcome` data on worker triage
   results. Existing `recommended_action` and `recommended_operator_decision` remain
   unchanged.

4. Split worker local review into:
   - evidence contract validation;
   - regression/benchmark validation;
   - review decision assembly.

5. Keep tool permission hard gates in `tools/`.
   - Move only policy vocabulary/adapters into `policies/`.
   - Do not weaken arbitrary command or outside-repo mutation blocks.

6. Review model-assisted judgments one by one.
   - Path expansion argument review is already model-assisted and should stay.
   - Maintainability/readability can become model-assisted through team-lead review, but
     deterministic result-control should still catch impossible claims.
   - Broad auto-acceptance should wait until merge-readiness and local-review outputs use
     the shared policy vocabulary.

## What Not To Do Yet

- Do not add broader auto-approval policies.
- Do not move hard safety checks into prompts.
- Do not add API/GUI behavior for policy decisions while API/GUI are postponed.
- Do not rewrite all triage and review logic in one pass.
- Do not remove operator gates until a specific policy outcome is proven safe by tests
  and dogfood runs.
