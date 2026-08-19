# PM Interview Subgraph

This subgraph restores the PM interview loop from `plan.md` inside graph-owned runtime code.

## Flow

```text
requirements_completeness_check
  -> receive_client_answer                  when unanswered PM turns exist
  -> ask_client_questions                   when requirements are incomplete and no unanswered turn exists
  -> summarize_requirements                 when requirements are complete but summary is missing
  -> wait_for_requirements_approval         when complete requirements need operator approval
```

Approved requirements have no PM action and return control to the main graph.

## Boundaries

- Planning services own requirement rows, interview turns, summaries, and approval state.
- This subgraph owns PM interview sequencing.
- CLI commands are only interfaces for creating answers or approvals.
- Existing task queues are not blocked by this first restoration slice; projects with already-created planned or ready tasks keep using the current task execution path.
