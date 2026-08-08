# Phase 0 Gap Analysis

This document tracks Phase 0 decisions, implemented infrastructure, and deferred work for the agent-based software engineering company.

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
| Arbitrary `model-call test` | Not allowed; use typed tool/plugin interfaces |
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

## Safety Infrastructure Status

| Area | Current Status | Remaining Work |
| --- | --- | --- |
| Permission classifier | Implemented for supported Phase 0 tools and command patterns | Expand as new tools are added |
| Path ownership enforcement | Implemented as normalization/check helpers and wired into `write_file` and `edit_file` execution | Expand ownership checks as new mutable tools are added |
| Approval record | Implemented as approval ledger rows plus approval artifacts for tool and requirements decisions | Extend coverage as new human approval gates are added |
| Secrets boundary | Policy documented; no credential tools implemented | Add scoped credential adapters before any secret access |
| Destructive-action policy | Destructive commands are denied by default | Keep deny-by-default and add regression tests for new tool classes |

## Execution Infrastructure Status

| Area | Current Status | Remaining Work |
| --- | --- | --- |
| Git safe-directory handling | Local git-safe args are represented in config | Verify against worker branch/worktree execution |
| Artifact storage | Implemented under `.asec/artifacts/` | Add richer artifact types for diffs, review packages, and approvals |
| State database | Implemented under `.asec/state.db` | Add migrations/versioning before schema changes grow |
| Tool executor | Implemented for dry-run, read-only inspection, git status, allowlisted tests, controlled `write_file`/`edit_file`, and lock acquisition/release for locked requests | Expand tool coverage only behind permission, ownership, and audit checks |
| Lock manager | Implemented for single-host lock acquisition, conflict detection, expiry, release, and executor integration | Expand lock key coverage as new mutable tools are added |

## Review Infrastructure Status

| Area | Current Status | Remaining Work |
| --- | --- | --- |
| Mandatory test policy | Merge is blocked without matching passing test evidence when a task declares test expectations | Enforce before worker dispatch when worker execution is added |
| Review schema | Implemented with verdicts, findings, required changes, and reviewed tests | Build review package generation from worker outputs |
| Failure taxonomy | Implemented as failure records | Add routing actions: retry, split, reformulate, substitute, remove, ask-human |
| Rollback policy | Documented but not automated | Generate rollback task options for merges |
| Prompt hardening | PM prompt promoted to `pm-v1` draft with static model-call tests | Harden remaining role prompts after Phase 0-1 work |

## Phase 0 Build Status

Phase 0 planning decisions are complete. The local supervised implementation slice is present and covered by tests.

Current implementation choices:

1. Python orchestrator.
2. SQLite-first persistence plus artifact files.
3. LangGraph-first workflow orchestration.
4. Unified model-client abstraction.
5. Codex CLI adapter first.
6. This workspace is the git-backed dogfood repo.

Deferred Phase 0+ focus:

1. Add branch/worktree task isolation.
2. Add review package and rollback task generation.

These depend on future worker execution and merge/reconciliation flows, so they are not blockers for the current Phase 0/1 control-plane slice.
