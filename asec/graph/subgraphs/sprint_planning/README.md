# Sprint Planning Subgraph

This subgraph is the graph-owned home for the sprint planning loop from `plan.md`.

## Flow

```text
review_project_goal
  -> review_architecture
  -> review_previous_sprint_results
  -> engineering_lead_generates_candidate_tasks
  -> pm_reviews_scope
  -> estimate_sprint_capacity
  -> assign_owners
  -> capability_requirement_extraction
  -> sprint_plan_approval
       needs_revision -> engineering_lead_generates_candidate_tasks
       approved -> END
```

## Boundaries

- Planning services own sprint plan, task candidate, capability report, and approval persistence.
- This subgraph owns sprint-planning sequencing, revision loops, and PM clarification handoff for scope ambiguity.
- PM-related sprint planning errors must create or reuse PM interview turns through the shared PM clarification service.
- Worker-team execution remains a separate subgraph; sprint planning produces candidate work, not worker attempts.
- `pm_reviews_scope` stops the subgraph and creates PM clarification turns when sprint planning state contains explicit `sprint_questions_for_pm`.
