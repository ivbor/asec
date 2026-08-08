# Phase 5 Gap Analysis

This document tracks missing pieces before Phase 5 implementation.

## Existing Baseline

| Area | Current State | Phase 5 Need |
| --- | --- | --- |
| Repository records | Projects store repo paths, new project creation initializes an empty codebase map, scanner helper populates file inventory, `code-map` CLI supports init/scan/inspection, and operator correction rules adjust scans | Ownership hints are derived from approved architecture/team-boundary records; no separate ownership correction rules are planned for Phase 5 |
| Tool execution | Phase 4 local executor marks codebase maps and known files stale after successful `write_file` and `edit_file` results | Extend staleness only when new file-changing tools are introduced |
| Ownership | Tasks and team boundaries store owned paths, and context assembly derives ownership hints from approved team boundaries for selected paths | Done for Phase 5 |
| Audit events | Audit event storage exists | Record scan/map lifecycle events |
| Artifacts | Artifact storage exists, audit events and context bundles are artifact-backed, and code intelligence records are queryable in SQLite | Extra map/stub/dependency report snapshots are deferred because they duplicate current SQLite records and context-bundle artifacts |
| CLI | Many inspection commands exist | Add code intelligence map scan/show commands |
| Language support | Initial detector, adapter registry, scanner integration, Python AST symbol extraction, optional `ctags` and LSP symbol provider support, and Python import edge extraction with local target resolution exist | Add language-specific adapter depth later |

## Missing Technical Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| No codebase map schema | Implemented for map, file, symbol, and dependency records; scanner populates records and file-changing tools mark map/file records stale | Add summaries only after deterministic map/stub behavior is stable |
| No language detector | Implemented for Python extension/manifests and unsupported file extensions | Extend through scanner integration |
| No adapter interface | Initial protocol and registry are present | Add parser/stub/dependency methods as adapter behavior is implemented |
| No Python AST extraction | Implemented for imports, classes, functions, methods, constants, variables, signatures, parent links, and line spans | Extend only as new Python constructs become useful |
| No unsupported-file reporting | Implemented for scanner file inventory and map unsupported paths | Extend with adapter-specific unsupported construct reporting |
| No staleness tracking | Implemented for successful `write_file` and `edit_file` results, with audit events; stale paths remove file embedding records | Extend when generated summaries are introduced |
| No embeddings | Deterministic local file embeddings are implemented with `local_lexical_hash` artifacts linked from `code_summaries`; external embedding providers can be injected through the provider interface; OpenAI-compatible HTTP providers can be selected through `.asec/config.toml` | Provider-specific SDK clients remain optional future work |
| No enforced code intelligence usage | Implemented with context bundle assembly, ready-map requirement, explicit waiver fallback, task `context_bundle_id` linking, execution readiness enforcement, and deterministic context ranking | Done for Phase 5 |
| No tiered symbol descriptions | Implemented with `symbol_descriptions`, deterministic Python class/function/method docstring extraction, immediate leading comment extraction, type/signature metadata, constant value shapes, source-hash persistence, rescan replacement, lazy cached model descriptions for explicit candidate symbols, and integration into context ranking | Done for Phase 5 |
| No codebase map onboarding | Existing repos can be scanned and corrected with persisted `ignore`, `generated`, `source_root`, and `test_root` rules | Ownership remains sourced from architecture/team-boundary docs and records |
| No new-repo map initialization | Implemented for project creation with `empty` status and audit event | Extend if repository creation becomes separate from project creation |

## Missing Prompt/Model-Call Test Infrastructure

Phase 5 should not require model prompts for exact parsing, stubs, or dependency edges.

Prompts may be introduced later for:

1. Human-readable file/module summaries.
2. Domain summaries.
3. Architecture alignment notes.
4. Context bundle pruning recommendations.

Those prompts should depend on deterministic stubs and map records, not raw repo guesses.

## Closure

Phase 5 is closed. Further language depth, pruning policies, provider-specific SDK clients, dynamic tracing, and engineering-lead audit workflows belong to later phases.
