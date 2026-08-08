# Phase 6 Open Questions

These questions should be resolved while implementing supervised worker execution and engineering-lead review.

## Worker Execution

1. Should Phase 6 add a new `worker_runs` table?
   - Proposed default: yes, because task state alone cannot represent multiple implementation attempts.

2. Can a task have multiple worker runs?
   - Proposed default: yes. Keep attempts explicit and ordered.

3. Which task states can start a worker run?
   - Proposed default: `ready` or `running`, with existing readiness gates enforced before execution.

4. Should worker planning be required before tool execution?
   - Proposed default: yes. Store a plan artifact, even if the first implementation uses a manual/static plan.

5. Can workers execute tools directly?
   - Proposed default: no. Workers create Phase 4 tool requests and the existing executor runs them.

## Review and Acceptance

6. Who reviews worker output?
   - Decision direction: engineering lead provides structured recommendation; operator makes the final accept/reject/request-changes decision by default.

7. Should engineering-lead review block completion?
   - Proposed default: yes. No task completion without review evidence.

8. Should operator approval be represented as an approval record or task transition metadata?
   - Proposed default: use approval records for explicit decisions and task transitions for lifecycle state.

9. Should review findings create follow-up tasks automatically?
   - Proposed default: create proposed follow-up task candidates, not active tasks, unless the operator approves.
   - Decision: agents may create or refine draft candidates/proposals inside their role boundary, but only the operator can promote them into executable queued tasks.

10. Who owns executable task queue admission after parallel dispatch exists?
   - Decision: the operator owns queue admission. PM, architect, sprint planner, engineering lead, failure triage, and reconciliation may feed the queue through draft candidates or proposals according to role, but promotion to `ready` remains operator-approved.

11. How should workers escalate missing scope, missing tools, or broken tools?
   - Decision: workers submit a structured `blocker_report` inside the worker result. The report can include a suggested draft task candidate, but the engineering lead or operator must explicitly convert it into a linked draft candidate and the operator must still promote it before execution.

12. How should engineering lead distinguish unrelated tasks from duplicate or related blocker chains?
   - Decision: give engineering lead a compact related-work packet, not the whole project state. Include source task lineage, sibling worker runs, existing blocker reports, proposed/draft/promoted candidates with overlapping owned paths, blocker type, required capabilities, and current task status. Engineering lead may classify relationships and propose consolidation, supersession, retry, or separate handling, but operator promotion remains the queue gate until that responsibility is explicitly moved.

## Code Audits

13. When should engineering-lead code audits trigger?
   - Proposed default: after a configurable number of accepted worker runs, large changed-file count, large diff size, cross-ownership changes, phase close, or manual operator request.

14. Should code audits inspect the full repo?
   - Proposed default: no by default. Use changed files since last audit plus dependency neighbors and ownership areas.

15. Should audit findings block new worker runs?
   - Proposed default: only for high-severity findings or operator-approved freeze conditions.

16. Should audits include single-use abstractions and dead-code candidates?
   - Decision direction: yes, but findings should be recommendations until backed by tests and operator approval.

## Model Use

17. Is model-assisted worker planning required in the first Phase 6 slice?
   - Proposed default: no. Implement deterministic run/result records first.

18. Should engineering-lead review be model-assisted?
   - Proposed default: optional after deterministic review package shape exists.

19. How are worker/review model errors handled?
   - Proposed default: reuse Phase 3 error classes. Add new classes only with tests and docs in the same pass.

## Boundaries

20. Can a worker modify files outside task `owned_paths`?
   - Proposed default: no. Existing ownership checks remain mandatory.

21. Can a worker waive missing capabilities?
   - Proposed default: no. Missing-capability waivers require explicit operator approval and must follow existing waiver semantics.

22. Can worker execution use raw search without code intelligence?
   - Proposed default: only with an explicit code-intelligence waiver already supported by Phase 5.
