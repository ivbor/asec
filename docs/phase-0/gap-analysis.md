# Phase 0 Gap Analysis

This document lists the missing pieces that must be resolved before implementation of the agent-based software engineering company can start cleanly.

## Resolved or Partially Resolved Decisions

| Decision | Current Position |
| --- | --- |
| Customer mode | One active client/project per launch; avoid multi-tenant complexity in MVP |
| First operator | Technical founder/developer supervising every approval gate |
| First work target | Both self-improvement and small-repo work; this project can be used as a small dogfood repo |
| First autonomy level | Supervised autonomy with human approval for requirements, architecture, sprint plans, merges, dependency installs, credentials, network access, and deployment |
| Success criteria | Use project DoD, codebase size, duplicated functionality, dead code, readability, documentation/comment coverage, tests, and task/retry outcomes |
| Orchestrator language | Python |
| Tool language | Use the appropriate language per tool |
| Persistence | SQLite-first with artifact files |
| Workflow engine | LangGraph-first, with framework-independent domain state |
| Agent runtime direction | Unified model-client abstraction, with CLI bot as the default operating mode |
| First runtime adapter | Codex CLI adapter first |
| Agent execution mode | Synchronous task execution first; sprint-level parallelism later |
| Attempt limit | 3 attempts per task |
| AST stubbing | Deferred until the system can manage larger repositories |
| Embeddings | Deferred with schema placeholders retained |
| Worker questions | MVP may ask operator directly; later route through lead/engineering-lead reconciliation and human approval |
| Arbitrary `eval` | Not allowed; use typed tool/plugin interfaces |
| Default command approvals | Read-only inspection, git status/diff/log, configured tests, and writes inside owned workspaces can run without approval |
| Risky tool approvals | Dependency installs, network access, credential access, and deployment require approval; deployment automation is not in MVP |
| Secrets | Raw secrets are never exposed to agents; approved adapters receive scoped credentials |
| Workspace isolation | Branch/worktree isolation plus possible folder/domain locks for larger codebases |
| Merge approval | Engineering lead reviews and recommends; human approves or rejects |
| Merge checks | Tests, lint/typecheck where available, diff review, architecture alignment, path ownership, documentation/comment coverage, and TOC upkeep where relevant |
| Editing outside owned paths | No direct edits; task must request scope expansion |
| Rollback | Every task merge is traceable to a branch and can be reverted with a generated rollback task |
| Cost control | Retry control and task decomposition are primary early controls; token cost is tracked but not the main gate |
| Cost-analysis logs | Model, prompt tokens, completion tokens, tool calls, attempts, wall-clock time, and outcome |
| Benchmarks | Use the same multidimensional criteria as project success |

## Missing Safety Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| No permission classifier exists | Tool calls cannot be safely automated | Implement deterministic classifier before agent execution |
| No path ownership enforcement exists | Agents may edit unrelated files | Require `owned_paths` on every task |
| No approval ledger exists | Human decisions are not auditable | Store approval records as artifacts |
| No secrets boundary exists | Agents may request or expose credentials | Agents never see raw secrets; tools receive scoped credentials |
| No destructive-action policy exists | Generated commands could damage state | Deny destructive actions by default |

## Missing Execution Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| Git safe-directory configuration may be required | Git commands may fail with dubious-ownership warnings in this environment | Use local `safe.directory` override or configure the repo as safe before worker execution |
| No artifact storage exists | Prompts, diffs, logs, and reviews cannot be reconstructed | Use `.asec/artifacts/` |
| No state database exists | Tasks cannot resume or be audited | Use `.asec/state.db` |
| No tool executor exists | Agents cannot safely run commands | Start with dry-run and read-only execution |
| No lock manager exists | Concurrent tasks can conflict | Single-host lock table in SQLite |

## Missing Review Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| No mandatory test policy exists | Worker success cannot be verified | Require task-specific test expectations |
| No review schema exists | Engineering lead review becomes subjective | Use structured verdicts and findings |
| No failure taxonomy implementation exists | Failed work cannot be routed reliably | Use categories from `foundations.md` |
| No rollback policy exists | Bad merges are harder to recover from | Every merge creates a traceable rollback task option |
| Production prompts do not exist yet | Role behavior may be inconsistent across runs | Treat root `prompts/` files as seeds; add schemas, tests, versioning, and role contracts |

## Phase 0 Build Readiness

Phase 0 planning decisions are complete. Implementation can start after confirming the git safe-directory handling for the execution environment.

Current implementation choices:

1. Python orchestrator.
2. SQLite-first persistence plus artifact files.
3. LangGraph-first workflow orchestration.
4. Unified model-client abstraction.
5. Codex CLI adapter first.
6. This workspace is the git-backed dogfood repo.
