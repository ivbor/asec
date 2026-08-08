# Phase 7 Risk Register

| ID | Risk | Severity | Trigger | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| P7-R001 | Operator acceptance is mistaken for merge safety | High | Worker run accepted without integration checks | Add distinct merge-readiness records and gates | Platform |
| P7-R002 | Bad output merges after weak evidence | High | Missing tests, unresolved tool failures, or unreviewed changes | Require review, tests, ownership, and tool evidence before readiness succeeds | Engineering Lead |
| P7-R003 | Failure classes become vague | Medium | Reports say only "failed" or "model failed" | Use stable Phase 7 workflow failure classes and Phase 3 model error classes | Platform |
| P7-R004 | Retry loops hide systemic issues | High | Repeated worker attempts without escalation | Store attempt-linked failure reports and require operator-visible recommendations | Engineering Lead |
| P7-R005 | Merge conflicts create undocumented work | Medium | Conflict is resolved manually without task trace | Create reconciliation proposals linked to source worker runs | Platform |
| P7-R006 | Reconciliation proposals become broad cleanup | Medium | Conflict proposal expands beyond affected files | Require owned paths, acceptance criteria, and test expectations | Engineering Lead |
| P7-R007 | Post-merge regressions are not captured | High | Pre-merge checks pass but integrated state fails | Add post-merge validation records | Platform |
| P7-R008 | Phase 7 drifts into Phase 8 architecture review | Medium | Merge review starts judging broad architectural direction | Keep Phase 7 focused on merge quality and direct conflicts; defer drift review to Phase 8 | Product |
| P7-R009 | Git integration becomes premature | Medium | Early work depends on branch/worktree automation before gates are stable | Start with deterministic records and conflict signals; add git-backed merge simulation later | Platform |
| P7-R010 | Model-assisted triage invents fixes | Medium | Prompt returns active work instead of recommendation | Use output contracts, replay model-call tests, and proposal-only remediation | Engineering Lead |

## Phase 7 Guardrails

1. No merge-readiness success without review and operator evidence.
2. No test failure waiver without explicit operator evidence.
3. No reconciliation task becomes active automatically.
4. No model-assisted prompt bypasses deterministic failure classes.
5. No Phase 8 architecture drift review in Phase 7.
