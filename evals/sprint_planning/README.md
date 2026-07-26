# Sprint Planning Evals

This directory contains deterministic and live-capable evaluation fixtures for the sprint planner prompt.

Static mode validates prompt and fixture structure without model calls.

Replay mode scores saved model outputs against the deterministic sprint planning output contract.

Live mode can call a model client, save outputs, and score them with the same deterministic checks.

Sprint planner output is not trusted directly. It must satisfy the prompt schema and the same `SprintPlanCreate` and `SprintTaskCandidateCreate` validation used by the deterministic lifecycle.
