# Graph Subgraphs

Subgraphs are nested execution flows owned by the runtime graph layer.

They should be used when a unit of work has its own local loop, local review, retry behavior, or aggregation before control returns to the main graph.

## Current Subgraphs

`worker_team/`

- Owns execution for one team slice selected by the main graph.
- The team lead prepares a scoped internal task.
- The worker subloop executes attempts and local review.
- The subgraph records the final team-task result before yielding control back to the main graph.

## Boundary Rule

A subgraph can decide its own internal next step, but it should not directly finalize unrelated main-graph work. Main task promotion, cross-team aggregation, and operator gates belong in the main graph or an explicit future sprint-level graph.
