# Phase 2 Risk Register

| ID | Risk | Severity | Early Signal | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| P2-R001 | Architecture proceeds from unapproved requirements | High | Package created for pending/rejected requirements | Require approved requirements before package creation | Platform |
| P2-R002 | ADRs are shallow | High | Decisions omit alternatives or consequences | Enforce ADR quality fields before approval | Architect |
| P2-R003 | Architecture package becomes stale | High | Requirements change after architecture approval | Link to requirements history and mark package for review | Platform |
| P2-R004 | Model-generated architecture is over-trusted | High | Architecture passes without critique | Require engineering-lead review and human approval | Engineering Lead |
| P2-R005 | Team boundaries overlap | Medium | Multiple teams claim same modules/interfaces | Require explicit responsibilities and owned paths | Engineering Lead |
| P2-R006 | Security assumptions are vague | High | Architecture omits auth, secrets, data risk, or permission concerns | Require security assumptions before approval | Architect |
| P2-R007 | Testing strategy is too generic | Medium | Sprint tasks lack concrete verification path | Require test strategy tied to workflows and risk areas | Engineering Lead |
| P2-R008 | Architecture becomes too detailed too early | Medium | Package tries to design every implementation detail | Keep Phase 2 at decision/boundary level; leave task detail for sprint planning | Architect |
| P2-R009 | PM constraints are ignored | Medium | Product constraints do not appear in architecture package | Require PM constraints review artifact | PM |
| P2-R010 | Architecture approval bottlenecks progress | Low initially | Many small changes require full reapproval | Use package statuses and supersession rather than ad hoc edits | Product |

## Immediate Rules

1. No architecture approval without approved requirements.
2. No architecture approval without engineering-lead review.
3. No ADR without alternatives and consequences.
4. No team boundary without responsibilities and interfaces.
5. No sprint planning from stale architecture.
