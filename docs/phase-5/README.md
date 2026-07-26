# Phase 5

Phase 5 introduces code intelligence for context reduction and task targeting.

## Current Status

Phase 5 is closed.

Phase 5 delivered the deterministic code-intelligence layer used by worker/task context assembly. It now maps repository files, symbols, dependencies, descriptions, embeddings, optional symbol providers, ownership hints, and deterministic context ranking into auditable context bundles.

Key planning additions:

1. Code intelligence must be modular by language.
2. Language detection must select explicit parser, stub, dependency, and summary adapters.
3. Existing repositories need an onboarding codebase map before code-intelligence output is trusted.
4. New repositories should create an empty codebase map by default and update it as files are created or changed.
5. Unsupported languages and files must be recorded as explicit gaps.
6. Exact syntax and symbol extraction comes before semantic summaries or embeddings.

Target deliverables:

1. Language adapter interface and registry. Done.
2. Python adapter for the first supported language. Done.
3. Repository scanner with deterministic ignore/generated-path handling. Done.
4. Codebase map records for existing repositories. Done.
5. Empty codebase map initialization for new repositories. Implemented for project creation.
6. Stub records for imports, classes, functions, methods, constants, and public variables. Superseded by persisted symbols, signatures, descriptions, and context ranking.
7. Dependency edge extraction for supported imports. Done.
8. Staleness marking after file changes. Done.
9. CLI or helper command to inspect and rebuild the codebase map. Done.
10. Operator correction rules for ignored paths, generated paths, source roots, and test roots. Done.
11. Deterministic local file embeddings. Done.
12. Optional external embedding provider interface. Done.
13. Optional `ctags` symbol provider. Done.
14. Optional LSP symbol provider interface. Done.
15. Code intelligence usage enforcement for worker/task context assembly. Done.
16. Tiered symbol metadata and descriptions. Done.
17. Derived ownership hints from approved team boundaries. Done.
18. Deterministic context ranking for paths and symbols. Done.
19. End-to-end Phase 5 integration coverage. Done.

Documents:

1. `foundations.md` defines code intelligence boundaries, entities, and invariants.
2. `gap-analysis.md` tracks missing implementation pieces.
3. `open-questions.md` records decisions needed before and during implementation.
4. `risk-register.md` lists code intelligence risks and mitigations.
5. `implementation-slice.md` proposes the smallest useful Phase 5 build.
6. `prompt-seeds.md` records prompt needs, if any, for summary/review work.
7. `build-plan.md` defines the modular code-intelligence architecture and first implementation plan.

Recommended next step:

Begin Phase 6 planning for supervised worker execution and engineering-lead review/audit workflows.
