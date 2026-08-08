# Phase 3 Prompt Seeds

Phase 3 introduces sprint-planning prompts only after deterministic sprint plan schema, validation, and approval gates exist.

## Inventory

| File | Candidate Role | Current Status | Phase 3 Use |
| --- | --- | --- | --- |
| `prompts/engineering_lead.md` | Engineering lead | Draft, static/replay/live-capable model-call tests passing for architecture review | Candidate source for sprint decomposition critique |
| `prompts/sprint_planner.md` | Sprint planner | Draft, static/replay/live-capable model-call tests for architecture-to-sprint planning | Candidate source for model-generated draft sprint plans |
| `prompts/team_and_team_lead.md` | Team plus team lead | Seed | Candidate source for team task review after deterministic task schema exists |
| `prompts/general_software_engineer.md` | Software engineer | Seed | Candidate source for later worker execution, not first sprint-planning slice |

## Required Sprint Planner Output Contract

The sprint planner output should include:

1. Sprint goal.
2. Architecture package revision reference.
3. Task candidates.
4. Task owner roles.
5. Team boundary references.
6. Owned paths.
7. Dependencies.
8. Required capabilities.
9. Acceptance criteria.
10. Test expectations.
11. Risk notes.
12. Approval readiness.

## Required Engineering-Lead Sprint Review Contract

The engineering-lead sprint review should include:

1. Verdict.
2. Scope findings.
3. Ownership overlap findings.
4. Dependency concerns.
5. Capability gaps.
6. Required changes.
7. Dispatch readiness.

## Hardening Before Live Use

1. Define JSON output schemas. Done for sprint planner.
2. Add static prompt contract tests. Done for sprint planner.
3. Add replay fixtures from approved Phase 2 architecture package shapes. Done for approved platform and capability-gap transitions.
4. Require deterministic validation before accepting model-generated sprint plans. Done in model-call test scoring; persistence remains gated by existing sprint models.
5. Keep human approval before worker execution.
