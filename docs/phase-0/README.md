# Phase 0

Phase 0 establishes the local execution foundation for the agent-based software engineering company.

## Current Status

The local Phase 0 slice is implemented in the Python package.

Implemented:

1. SQLite state schema and initialization.
2. Project and task persistence.
3. Task lifecycle validation.
4. Capability, review, and failure records.
5. Audit events and artifact files.
6. Permission classification for supported tool requests.
7. Basic path ownership checks.
8. Safe Phase 0 tool execution for dry-run, read-only inspection, git status, allowlisted test commands, and controlled file writes/edits.
9. Prompt seed registration.
10. Codex CLI model-client adapter skeleton.
11. Single-host lock management for locked tool requests.
12. Approval ledger records and artifacts for tool and requirements decisions.
13. Controlled `write_file` tool execution with task ownership checks.
14. Controlled `edit_file` single-replacement execution with task ownership checks.
15. Merge guard requiring matching passing test evidence for tasks that declare test expectations.
16. CLI inspection commands for approvals and locks.

Deferred Phase 0+ work:

1. Git branch/worktree isolation for worker tasks.
2. Stronger rollback and merge evidence records.
3. Review package generation from actual worker outputs.

These are intentionally deferred until worker execution and merge/reconciliation flows are introduced.

Documents:

1. `foundations.md` defines state, lifecycle, permissions, locking, workspace isolation, and artifact storage.
2. `gap-analysis.md` lists missing product, technical, safety, execution, and review decisions.
3. `open-questions.md` contains the clarification questions with proposed defaults.
4. `risk-register.md` defines early risks and mitigations.
5. `implementation-slice.md` proposes the smallest buildable Phase 0 system.
6. `prompt-seeds.md` catalogs the existing root prompt files as seed material for future production prompts.
7. `build-plan.md` defines the concrete implementation file tree, module responsibilities, tests, and build order.

Recommended next step:

Use this foundation for the next roadmap slice: architecture artifacts, sprint planning, and eventually supervised worker execution.
