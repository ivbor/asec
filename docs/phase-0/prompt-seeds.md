# Prompt Seeds

The root `prompts/` folder contains role prompts that have worked in supervised manual use. They should be treated as seed material for real prompts, not as validated production prompts.

Production prompts should be versioned, tested, tied to role contracts, and evaluated against the system's task/review outcomes.

## Inventory

| File | Candidate Role | Current Strength | Phase 0 Status |
| --- | --- | --- | --- |
| `prompts/project_manager.md` | Project manager | Structured Phase 1 requirements clarification, completeness gate, and machine-checkable JSON output | Draft, static tests passing |
| `prompts/engineering_lead.md` | Engineering lead | Analyzes architecture, decomposes work, identifies risks and questions | Seed |
| `prompts/software_architect.md` | Software architect | Produces stack/architecture summary and acceptance criteria responsibilities | Seed |
| `prompts/team_and_team_lead.md` | Team plus team lead | Combines implementation with local review/approval loop | Seed |
| `prompts/general_software_engineer.md` | General software engineer | Strong proof-of-concept engineering loop with task reconstruction, discovery, plan, execution, validation, and risk reflection | Seed |

## How These Seeds Map to the System

| System Stage | Prompt Seed |
| --- | --- |
| PM interview and clarification | `project_manager.md` |
| Architecture council | `software_architect.md`, `engineering_lead.md` |
| Sprint planning | `engineering_lead.md` |
| Worker implementation | `team_and_team_lead.md`, `general_software_engineer.md` |
| Review and gap detection | `engineering_lead.md`, team lead section of `team_and_team_lead.md` |

## Required Hardening Before Production Use

1. Add explicit input and output schemas.
2. Add role boundaries and forbidden actions.
3. Add tool-use rules tied to the permission model.
4. Add artifact requirements, including where to write plans, reviews, and decisions.
5. Add escalation behavior for missing requirements, missing tools, failed tests, and scope conflicts.
6. Add acceptance criteria for each role's output.
7. Add prompt version identifiers.
8. Add model-call testing cases and expected outputs.
9. Separate "thinking process requested from the agent" from "artifact required for the system."
10. Remove assumptions that a repo contains only specific files unless the workflow stage guarantees that structure.

## Phase 0 Usage

During Phase 0 and Phase 1, these prompts can inform:

1. Role definitions.
2. State transition names.
3. Review artifacts.
4. Required question/answer loops.
5. Prompt model-call testing fixtures.

The PM prompt has been promoted to a tested draft. The remaining prompts should not yet be used as autonomous execution prompts without approval gates, tests, and audit logging.
