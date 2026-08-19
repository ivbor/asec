# Graph Subgraphs

Subgraphs are nested execution flows owned by the runtime graph layer.

They should be used when a unit of work has its own local loop, local review, retry behavior, or aggregation before control returns to the main graph.

## Current Subgraphs

`pm_interview/`

- Owns PM/client clarification sequencing.
- Creates missing questions, waits for answers, summarizes complete requirements, and reports approval waits.

`architecture_council/`

- Owns the architecture council sequencing from approved PM context through architecture approval.
- Routes architecture ambiguity back to PM/client through the shared PM clarification path.

`sprint_planning/`

- Owns sprint planning sequencing from project goal and approved architecture through sprint approval.
- Routes sprint scope ambiguity back to PM/client through the shared PM clarification path.

`worker_team/`

- Owns execution for one team slice selected by the main graph.
- The team lead prepares a scoped internal task.
- The worker subloop executes attempts and local review.
- The subgraph records the final team-task result before yielding control back to the main graph.

## Boundary Rule

A subgraph can decide its own internal next step, but it should not directly finalize unrelated main-graph work. Main task promotion, cross-team aggregation, and operator gates belong in the main graph or an explicit future sprint-level graph.
