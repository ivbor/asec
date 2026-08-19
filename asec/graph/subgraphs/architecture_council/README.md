# Architecture Council Subgraph

This subgraph is the graph-owned home for the architecture council loop from `plan.md`.

## Flow

```text
pm_context_summary
  -> engineering_lead_analysis
  -> software_architect_proposal
  -> pm_constraints_review
  -> architecture_debate
  -> architecture_decision_record
  -> architecture_approval_gate
       unresolved -> architecture_debate
       approved -> END
```

## Boundaries

- Planning services own architecture package, ADR, revision, and approval persistence.
- Model clients/prompts own proposal and review text generation.
- This subgraph owns sequencing, edge decisions, and PM clarification handoff for architecture ambiguity.
- PM-related architecture errors must create or reuse PM interview turns through the shared PM clarification service, not bypass the PM loop.
- `pm_constraints_review` stops the subgraph and creates PM clarification turns when architecture review state contains explicit `architecture_questions_for_pm`.
