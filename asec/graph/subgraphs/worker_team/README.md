# Worker-Team Subgraph

The worker-team subgraph runs one scoped team task inside a larger sprint or main task.

Its purpose is to keep worker retries, local review, and blocker handling close to the work instead of bouncing every attempt through the top-level operator loop.

## Nodes

`prepare_team_task`

- Selects or creates one scoped team task.
- Uses the team-lead model path where decomposition is required.

`execute_worker_subloop`

- Runs worker attempts until the subloop reaches a terminal status.
- Feeds local review feedback back into retries.

`record_team_result`

- Persists the result of the team task.
- Updates linked team-plan package state when the team task came from a package.

## Boundary Rule

This subgraph can retry and locally review worker attempts. It should not merge final product work or silently mutate unrelated parent task state.

The main graph may dispatch work into this subgraph, but worker attempt retry and local feedback loops stay here and in the worker subloop services. Do not add main graph edges that retry individual worker attempts.
