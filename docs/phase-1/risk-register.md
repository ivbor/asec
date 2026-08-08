# Phase 1 Risk Register

| ID | Risk | Severity | Early Signal | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| P1-R001 | Requirements are approved while still vague | High | Approval proceeds with empty or generic checklist fields | Deterministic completeness gate blocks incomplete approvals | PM |
| P1-R002 | PM invents facts | High | Requirements contain unconfirmed details after vague answers | Prompt requires separation of facts, assumptions, and unknowns | PM |
| P1-R003 | Interview answers update the wrong field | Medium | Answer appears under unrelated checklist field | Only deterministic known questions auto-map to fields | PM/Platform |
| P1-R004 | Requirements history becomes noisy | Medium | Duplicate/no-op updates flood history | Skip no-op history rows; keep audit for command traceability | Platform |
| P1-R005 | Approval invalidation is missed | High | Approved requirements change but status remains approved | Updates from approved state reset approval to pending and record history | Platform |
| P1-R006 | PM prompt appears production-ready too early | Medium | Live model output is trusted without model-call test evidence | Keep PM prompt as draft with static/replay/live-capable model-call tests | Product |
| P1-R007 | Open questions are ignored before architecture | Medium | Architecture starts with unresolved high-risk unknowns | Phase 2 must consume requirements status and open questions | Architect |
| P1-R008 | Requirements become append-only clutter | Medium | Operators cannot correct outdated values | Add explicit replacement/delete operations if workflow requires them | PM/Platform |

## Immediate Rules

1. No approval while checklist fields are missing.
2. No architecture work before human approval.
3. No PM output may hide uncertainty.
4. No meaningful requirements change happens without history.
5. No live model PM gate is required until replay/static model-call tests justify it.
