# Phase 7 Open Questions

These questions should be resolved while implementing review, merge, and failure triage.

## Merge Readiness

1. Should Phase 7 add a new `merge_readiness_checks` table?
   - Proposed default: yes, because merge readiness is a distinct decision from worker acceptance.

2. Can a worker run have multiple merge-readiness checks?
   - Proposed default: yes. Rechecks should be explicit after fixes, rerun tests, or conflict resolution.

3. Does operator acceptance mean merge approval?
   - Proposed default: no. Operator acceptance means the worker result is accepted for consideration; merge readiness still checks repository integration conditions.

4. Which task states can enter merge-readiness model-call testing?
   - Proposed default: accepted worker runs for tasks in `merged` or accepted-equivalent state, depending on existing lifecycle naming.

5. Should merge readiness execute merge commands?
   - Proposed default: no in the first slice. It records readiness and required evidence; actual git integration can be introduced behind explicit commands.

## Failure Triage

6. Should Phase 7 failure classes be stored separately from Phase 3 model errors?
   - Proposed default: yes. Phase 3 classifies model invocation failures; Phase 7 classifies engineering workflow failures.

7. Can a failure report recommend retry automatically?
   - Proposed default: it can recommend retry, split, reformulate, substitute, remove, or ask-human, but not start a worker run automatically.

8. Should repeated failures block new worker runs in the same area?
   - Proposed default: only after operator-visible escalation or high-severity classification.

9. Should test failures always block merge readiness?
   - Proposed default: yes unless there is an explicit operator waiver tied to the task's test expectations.

## Conflict and Reconciliation

10. Should conflict detection require real git integration in the first slice?
   - Proposed default: no. Start with changed-file overlap and ownership conflict detection; add real git merge simulation later if needed.

11. Should reconciliation tasks be active tasks or proposals?
   - Proposed default: proposals only, consistent with Phase 6 follow-up behavior.

12. Who owns conflict-resolution proposals?
   - Proposed default: engineering lead recommends owner/path scope; operator or sprint planner decides whether to accept the proposed task.

## Model Use

13. Should failure triage be model-assisted?
   - Proposed default: optional after deterministic failure reports exist.

14. How are model-assisted triage errors handled?
   - Proposed default: reuse Phase 3 model error classes. Add new classes only with docs and tests in the same pass.

15. Should live model acceptance be required to close Phase 7?
   - Proposed default: live checks are useful smoke tests, but deterministic static/replay tests remain the close criterion.
