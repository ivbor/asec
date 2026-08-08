# Phase 0 Open Questions

These questions block or shape implementation choices for Phase 0 and Phase 1. User answers are recorded where provided. Proposed defaults remain only where the answer is still open.

## Product and Operating Model

1. Who is the first operator of the system?
   - Proposed default: a technical founder/developer supervising every approval gate.
   - Decision: technical founder/developer supervising every approval gate.

2. Is the first user internal only, or should the system be designed for external clients from the start?
   - Does not really matter, one client per launch.
   - Decision: design for one active client/project per launch. Avoid multi-tenant complexity in MVP.

3. Should the first version optimize for building new apps, modifying existing repos, or improving itself?
   - Again, does not matter. It should be able to work equally well on small repos and on itself, since the project itself is a small repo.
   - Decision: support both self-improvement and small-repo work. The project itself is treated as a small repo for dogfooding.

4. What is the acceptable level of autonomy for the first release?
   - Proposed default: supervised autonomy with human approval for requirements, architecture, sprint plans, merges, dependency installs, credentials, network access, and deployment.
   - Decision: explicitly confirmed.

5. What is the first success metric?
   - Proposed default: complete and merge small bounded tasks with audit logs, tests, and lower context usage than full-file prompting.
   - System has to be checked against a set of success criteria, including the DoD for the project determined initially, size of the code base, duplicated functionality, dead code, optimization vs readability of the code, docs and tests coverage. 
   - Decision: success metrics must include project DoD, codebase size, duplicated functionality, dead code, optimization/readability tradeoff, documentation coverage, comment coverage, and test coverage. Token cost is only one metric.

## Technical Stack

6. Should the orchestrator be implemented in Python or TypeScript?
   - Orchestrator in python, tools in the appropriate language, the slowest parts of the orchestrator will require a future benchmark and consideration of rewriting parts on different language.
   - Decision: Python orchestrator. Tool implementations may use the most appropriate language. Performance-sensitive parts can be benchmarked and rewritten later.

7. Should the workflow engine be a library/framework or a custom explicit state machine?
   - Proposed default: explicit state machine first, with a clean interface that can later move to LangGraph or Temporal.
   - I would consider exactly opposite, so reason your default proposal. I think it is better to start making workflow with a framework like langgraph or any other free alternative, and only then rewrite it deeper using FSM and other patterns should benchmarking show drop in performance or some tools appear impossible to implement them with given stack.
   - Revised recommendation: start with a workflow framework if it stays inspectable and does not hide state transitions. LangGraph is a reasonable first candidate for a Python orchestrator. Keep the domain state schema independent from the framework so a later FSM/Temporal rewrite is possible.
   - Decision: LangGraph-first, while keeping the domain state schema framework-independent.

8. What is the first supported target language for AST parsing?
   - AST stubbing can be done on later iterations when program will be able to create and manage bigger repos to prevent the explosion of context and costs.
   - Decision: defer AST stubbing until after the core management loop can handle bigger repositories.

9. Should persistence start with files, SQLite, or Postgres?
   - Proposed default: SQLite for local MVP, with schema discipline compatible with Postgres later.
   - What do you mean by persistence by files?
   - Clarification: file persistence means storing state as JSON/YAML/Markdown files rather than a database. It is simple and human-readable but weaker for transactions, querying, locks, and resumability. Revised recommendation remains SQLite for structured state plus artifact files for large logs/diffs/prompts.
   - Decision: SQLite-first with artifact files.

10. Should embeddings be included in Phase 0 implementation or deferred to the code intelligence phase?
   - Proposed default: defer embeddings; design the `embedding_ref` field now.
   - Same solution as for AST stubbing.
   - Decision: defer embeddings until later code intelligence iterations.

## Agent Runtime

11. Which agent runtime should workers use first?
   - Create unified abstract modelclient to substitute models with no harm, but design the system with cli bot by default.
   - Decision: create a unified abstract model client, design around CLI bot operation by default, and implement the Codex CLI adapter first.

12. Should agents run synchronously, asynchronously, or both?
   - Proposed default: synchronous task execution first; sprint-level parallelism later.
   - Decision: explicitly confirmed.

13. Should worker agents be allowed to ask the operator questions mid-task?
   - Proposed default: yes, through a structured `ask_human` failure/blocker path. In MVP version - okay, but later defer questions of workers to reconciliation phase to ask lead/engineering lead to give suggestion. And even then ask for human approval of the lead recommendation first.
   - Decision: MVP may allow structured worker questions. Later versions should route worker questions to lead/engineering lead reconciliation first, then request human approval of the lead recommendation.

14. How many implementation attempts should be allowed per task?
   - Proposed default: 3 attempts, matching `plan.md`.
   - Decision: explicitly confirmed.

## Security and Tooling

15. Is arbitrary `model-call test` allowed anywhere?
   - Proposed default: no. Use typed tool/plugin interfaces instead.
   - Decision: explicitly confirmed.

16. Which commands should be allowed without approval?
   - Proposed default: read-only inspection, git status/diff/log, test commands listed in project config, and writes inside owned workspaces.
   - Decision: explicitly confirmed.

17. Should dependency installation require approval?
   - Proposed default: yes.
   - Decision: explicitly confirmed.

18. Should network access require approval?
   - Proposed default: yes.
   - Decision: explicitly confirmed.

19. Should deployment exist in MVP?
   - Proposed default: no deployment automation in MVP.
   - Decision: explicitly confirmed.

20. How should secrets be handled?
   - Proposed default: never expose raw secrets to agents; tools receive scoped credentials through approved adapters only.
   - Decision: explicitly confirmed.

## Workspace and Review

21. Should isolation use branches or git worktrees?
   - Proposed default: worktrees if multiple workers run concurrently; branches are enough for single-worker MVP.
   - Also folder-based domains can be considered a lighter options on a bigger code bases (no more than 1 agent allowed to work on domain folder), so that no costly branching or checkouts required.
   - Decision: support branch/worktree isolation, and consider folder/domain locks as a lighter concurrency option for larger codebases. Domain locks must still be backed by ownership checks and merge/review gates.

22. Who approves merges?
   - Lead does review, gives suggestions on risks, then human receives suggestions and code, reviews or rejects.
   - Decision: engineering lead reviews and recommends; human approves or rejects merge.

23. Can a task edit files outside `owned_paths`?
   - Proposed default: no direct edits. It can request scope expansion.
   - Decision: explicitly confirmed.

24. What checks are mandatory before merge?
   - Proposed default: relevant tests, lint/typecheck if available, diff review, architecture alignment check, and path ownership check. Also commentaries coverage and docs coverage. Good docs and commentaries coverage with keeping up table of contents can be powerful code intelligence tools before ast-based stubs and embeddings.
   - Decision: mandatory checks should include relevant tests, lint/typecheck if available, diff review, architecture alignment, path ownership, documentation coverage, comment coverage, and table-of-contents upkeep where docs are part of code intelligence.

25. What is the rollback strategy?
   - Proposed default: every task merge is traceable to a branch and can be reverted with a generated rollback task.
   - Decision: explicitly confirmed.

## Cost and Model-Call Testing

26. What token/cost budget should a task have?
   - Proposed default: define budgets per task size after collecting baseline metrics from the first 10 tasks. But I think, retries control and task decomposition are more important and can be more reliable checkpoints than actual token cost.
   - Decision: prioritize retry control and task decomposition as primary checkpoints. Track token cost, but do not use it as the main control metric early.

27. What data should be logged for cost analysis?
   - Proposed default: model, prompt tokens, completion tokens, tool calls, attempts, wall-clock time, and outcome.
   - Decision: explicitly confirmed.

28. What benchmark should validate the system after dogfooding starts?
   - I think that answer to the question 5 is perfectly applicable here.
   - Decision: benchmark with the same multidimensional success criteria from question 5.

## Remaining Phase 0 Decisions

All core Phase 0 planning questions are answered.

Implementation caveat:

1. The workspace has been initialized as a git repository, but the current process sees it as a dubious-ownership repository unless `safe.directory` is configured or commands pass a local `safe.directory` override.
