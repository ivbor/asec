# Phase 3 Risk Register

| ID | Risk | Severity | Early Signal | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| P3-R001 | Sprint plan is created from stale architecture | High | Architecture package status is not approved or requirements changed after approval | Require sprint-planning readiness guard and architecture revision link | Platform |
| P3-R002 | Tasks are too broad for safe worker execution | High | Task spans many owned paths or acceptance criteria are vague | Enforce task candidate validation and split oversized work | Engineering Lead |
| P3-R003 | Team boundaries are ignored | Medium | Multiple task candidates write to overlapping paths | Use team boundary IDs and owned path checks | Engineering Lead |
| P3-R004 | Capability gaps are discovered after dispatch | High | Worker immediately blocks on missing tools, credentials, or services | Run capability readiness report before dispatch and require availability or explicit waiver before task execution | Platform |
| P3-R005 | Human approves sprint without enough context | Medium | Approval record lacks task list, risks, or architecture reference | Require approval metadata and sprint snapshot artifact | Product |
| P3-R006 | Architecture versioning is ambiguous | Medium | Sprint plans reference package IDs that later change meaning | Add explicit package versions and supersession links | Platform |
| P3-R007 | Model-generated sprint plan is over-trusted | High | Generated tasks bypass deterministic validation | Validate model output against sprint task schema and require human approval | Engineering Lead |
| P3-R008 | Token/capacity budgets are unrealistic | Medium | Sprint exceeds practical model/runtime budget | Start with conservative task counts and capture actual usage | Product |
| P3-R009 | Worker dispatch starts before approval | High | Task status moves to ready/running from unapproved sprint | Enforce sprint approval gate before dispatch | Platform |
| P3-R010 | Dependencies are not represented | Medium | Tasks fail because prerequisite work is missing | Require task dependencies and topological readiness checks | Engineering Lead |
| P3-R011 | Developer-owned prompt changes weaken sprint planning behavior | Medium | Prompt/schema edits keep required markers but no longer preserve capability-gap or task-decomposition intent | Treat prompt changes as tool-development changes; update deterministic static/replay tests with the same change before accepting it | Platform |
| P3-R012 | Full semantic drift cannot be measured from a partial lifecycle | Medium | Requirement-to-task checks appear green but there is no implementation/review/feedback loop yet | Defer long-horizon semantic drift checks to Phase 8 and keep Phase 3 limited to deterministic traceability and state continuity | Platform |

## Immediate Rules

1. No sprint planning without approved architecture readiness.
2. No sprint approval without task ownership, acceptance criteria, and test expectations.
3. No dispatch without sprint approval.
4. No task execution with missing capabilities unless a human waiver exists.
5. A missing capability waiver must result in capability implementation work, or alternative analysis when implementation/possession is not allowed.
6. No sprint plan should reference an unversioned or stale architecture package once versioning is implemented.
7. Prompt edits are developer-owned and should be reviewed with deterministic fixture updates, not hidden behind a live model gate.
8. Full lifecycle semantic drift controls belong to Phase 8, after worker execution, review, and feedback loops exist.
