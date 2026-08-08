# Phase 3 Open Questions

These questions should be resolved while implementing the deterministic sprint-planning slice.

## Sprint Planning

1. How many tasks should the first sprint contain?
   - Proposed default: 3-7 tasks.

2. Should sprint plans be generated manually first or by model prompt?
   - Proposed default: manual/operator-created deterministic records first, model-generated drafts after schema and model-call test fixtures exist.

3. Can one task span multiple team boundaries?
   - Proposed default: no. Split tasks by boundary unless there is a documented integration reason.

4. Should tasks be created immediately when a sprint plan is drafted?
   - Proposed default: create task candidates first, promote to tasks only after sprint approval.

## Architecture Versioning

5. Should architecture packages receive explicit version numbers?
   - Proposed default: yes. Use monotonically increasing integers per project.

6. Should supersession be a package field or a separate lineage table?
   - Proposed default: start with `supersedes_package_id`; move to a lineage table only if branching architecture histories appear.

7. Should existing approved packages be immutable?
   - Proposed default: yes after sprint plans reference them. New changes should create a new revision/package.

## Capability Gates

8. Should unavailable capabilities block sprint approval or worker dispatch?
   - Proposed default: block dispatch, warn during sprint approval.
   - Decision: sprint approval may proceed with a visible capability gap, but task execution must not proceed unless each unavailable required capability has an explicit waiver.

9. Can humans waive missing capabilities?
   - Proposed default: yes, with approval ledger evidence and risk metadata.
   - Decision: yes. A waiver is not permission to ignore the gap. It authorizes the system to create or run work that implements the missing capability. If the system is not allowed to implement or possess that capability, it must analyze the waiver reason and propose alternatives that fit the constraint.

## Human Approval

10. What does human sprint approval mean?
   - Proposed default: approval of sprint scope, task decomposition, ownership boundaries, risk notes, and capability readiness.

11. Should sprint approval expire when architecture changes?
   - Proposed default: yes. Stale architecture should invalidate or block sprint plans that reference it.

## Worker Execution

12. Should Phase 3 dispatch workers?
   - Proposed default: no autonomous dispatch in the first slice. Prepare approved task records and readiness checks first.

## LLM Error Handling

13. Should model/LLM errors reuse generic task failure categories?
   - Proposed default: no. Generic task failures remain useful, but model calls need a narrower monitoring taxonomy.
   - Decision: add LLM-specific error classes in Phase 3 and map them to retry/escalation behavior.

14. Should later phases define new LLM error categories ad hoc?
   - Proposed default: no.
   - Decision: later phases must reuse the Phase 3 LLM error taxonomy by default. A phase may introduce a new LLM error class only when that phase exposes a new failure mode, and it must add deterministic tests and documentation in the same implementation pass.

15. Should Phase 3 include full semantic drift checks across model calls?
   - Proposed default: no.
   - Decision: Phase 3 keeps deterministic traceability and state-continuity tests. Full lifecycle semantic drift checks are deferred to Phase 8 because they need implementation, review, and feedback loops to exist.
