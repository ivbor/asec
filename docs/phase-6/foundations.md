# Phase 6 Foundations and Constraints

Phase 6 turns approved tasks into supervised implementation attempts. A worker may plan and execute bounded actions, but deterministic gates and human supervision remain the authority.

## Phase 6 Goal

Build a supervised worker execution and engineering-lead review loop that can produce auditable implementation results without allowing unrestricted autonomy.

## Core Invariants

1. A worker run must be linked to an existing task.
2. A worker run must require an assembled Phase 5 context bundle.
3. A worker run must respect task state, sprint approval, capabilities, owned paths, and tool permissions.
4. Worker tool execution must use the Phase 4 tool request/result path.
5. Worker model calls, if used, must reuse Phase 3 model error taxonomy unless a new error class is introduced with docs and tests in the same phase.
6. Worker results must include evidence: changed files, tool traces, tests run or skipped, failures, and unresolved questions.
7. Engineering-lead review must happen before operator acceptance.
8. Operator approval remains the final decision by default.
9. Code audits are engineering-lead review activities triggered by accumulated changes, not part of code intelligence storage.
10. Phase 6 must not bypass Phase 5 ranking by falling back to raw repository search without an explicit waiver.
11. The executable task queue contains only operator-approved promoted tasks.
12. Agents may create or refine draft task candidates only within their role boundary; they may not silently promote candidates into executable tasks.

## Worker Definition

A worker is a supervised task executor composed of:

1. A task record.
2. An owner role.
3. An assembled context bundle.
4. Allowed tools and required capabilities.
5. Owned-path boundaries.
6. Tool request/result records.
7. Optional model invocations.
8. Worker run/result records.

A worker is not a free-running process with unrestricted repository access.

## Supervisor Model

1. Program gates enforce hard constraints.
2. Engineering lead reviews worker outputs and scheduled audit findings.
3. Operator approves, rejects, waives, or redirects.
4. Worker executes only inside the approved task boundary.

## Operator Authority

The operator owns scope expansion and final acceptance:

1. Approve new tools, capability changes, and missing-capability waivers.
2. Approve additional dependencies that affect install, security, licensing, runtime, or deployment assumptions.
3. Promote draft task candidates or follow-up proposals into executable queued tasks.
4. Accept, request changes, or reject reviewed worker results.
5. Make the final code-review decision after engineering-lead recommendation and deterministic merge-readiness evidence.

Agents can propose, refine, review, classify, and execute scoped approved work. They cannot admit work into the executable queue without operator approval.

## Task Candidate Authority

1. Product manager may refine requirements-derived candidate intent, acceptance criteria, and open questions, but does not create executable tasks.
2. Software architect may propose coarse implementation slices and ownership hints as architecture planning input, but does not create sprint tasks.
3. Sprint planner creates bounded draft sprint task candidates from approved architecture.
4. Engineering lead creates or refines draft follow-up candidates from reviews, audits, failures, and maintainability findings.
5. Failure triage and reconciliation paths may create draft remediation candidates linked to evidence.
6. Workers may only report follow-up suggestions, blockers, and unresolved questions in worker results. A blocker report may include a suggested draft task candidate, but the supervisor stores it as evidence for engineering-lead/operator review rather than letting the worker mutate the executable queue.
7. Operator promotion is required before any candidate becomes a ready queued task.

## Worker Lifecycle

```text
planned task
  -> worker_run.created
  -> planning
  -> executing
  -> blocked | submitted_for_review
  -> engineering_reviewed
  -> operator_accepted | changes_requested | rejected
```

## Engineering Lead Scope

Phase 2 introduced engineering-lead review for architecture packages. Phase 6 expands that role into implementation review:

1. Review worker plans when requested.
2. Review worker result packages.
3. Recommend accept, request changes, reject, or escalate.
4. Trigger or perform code audits after substantial accumulated changes.
5. Propose follow-up cleanup or hardening tasks.

The engineering lead role should be implemented as a coordinator over narrower review nodes rather than one crowded prompt:

1. Implementation review node: reviews changed files, tool evidence, tests, and acceptance criteria.
2. Blocker triage node: classifies structured blockers, transport failures, missing owned paths, missing capabilities, and broken tools.
3. Related-work reconciliation node: compares compact lineage, blocker, candidate, and owned-path evidence to classify unrelated, related, duplicate, superseding, or superseded work.
4. Code audit node: reviews maintainability, dead code, abstraction, testing, and ownership risks after accumulated changes.
5. Merge-readiness node: checks reviewed work against merge, ownership, tool, and validation gates.

The first deterministic sub-node slice is implemented as compact related-work packet assembly and worker-result triage. It is intentionally bounded so future live model calls do not receive an unbounded project task dump.

## Code Audit Scope

Code audits should use Phase 5 code intelligence as input but should not be implemented inside the code intelligence scanner.

Audit candidates include:

1. Inefficient or legacy code.
2. Dead or unreachable-looking modules.
3. Single-use abstractions.
4. Missing abstractions where duplication is clear.
5. Dependency cycles or oversized modules.
6. Code with weak or stale test evidence.
7. Ownership ambiguity.

## Storage

Reuse existing tables where possible:

1. `tasks`
2. `tool_requests`
3. `tool_results`
4. `model_invocation_results`
5. `approvals`
6. `audit_events`
7. `artifacts`
8. `reviews`

Add worker-specific tables only when they remove ambiguity from run/result lifecycle.

## Out of Scope

1. Unsupervised merge.
2. Deployment automation.
3. Long-horizon semantic drift scoring.
4. Cross-process worker orchestration.
5. Automatic code deletion from audit findings.
6. Model-only approval of worker output.
