# Phase 5 Implementation Slice

This is the smallest useful deterministic implementation slice for Phase 5.

## Objective

Build a language-aware codebase map for this repository, starting with Python exact extraction and explicit unsupported-file reporting.

## Suggested First Build

1. Add codebase map schema and models. Done for map, file, symbol, and dependency storage.
2. Initialize an empty codebase map for new projects. Done for project creation.
3. Add a repository scanner that inventories files under the project root.
   Done for file inventory population.
4. Add deterministic ignore/generated-path defaults.
   Done for initial scanner defaults.
5. Add language detection from file extension and manifests.
   Done for deterministic Python and unsupported-file detection.
6. Add an adapter registry.
   Done for the initial Python adapter registration boundary.
7. Add a Python adapter using standard-library `ast`.
   Done for symbol extraction.
8. Extract Python imports, classes, functions, methods, constants, and line spans.
   Done for imports, classes, functions, methods, constants, variables, signatures, parent links, and line spans.
9. Persist dependency edges for imports.
   Done for Python import edges, including deterministic local target resolution when a repository file matches.
10. Persist unsupported files and unresolved edges.
   Done.
11. Add scan/show helpers or CLI commands.
   Done for `code-map init`, `scan`, `show`, `list`, `list-files`, `list-symbols`, and `list-dependencies`.
12. Mark map/file records stale after successful file-changing tool executions.
   Done for successful `write_file` and `edit_file` results.
13. Add operator correction rules for ignored paths, generated paths, source roots, and test roots.
   Done with persisted `code_mapping_rules`, scanner integration, and `code-map rule add/list`.
14. Add deterministic local file embeddings.
   Done with `local_lexical_hash` embeddings stored as artifacts and linked through `code_summaries.embedding_ref`.
15. Add an embedding provider interface for optional external providers.
   Done with injectable `EmbeddingProvider` support and config-selected OpenAI-compatible HTTP provider support.
16. Add optional `ctags` symbol provider support.
   Done with config-selected Universal Ctags-compatible JSON output parsing and scanner injection.
17. Add optional LSP symbol provider interface.
   Done with config-selected stdio language-server command support and `textDocument/documentSymbol` parsing.
18. Enforce code intelligence as the default navigation layer for worker/task context assembly.
   Done with `assemble_task_context`, context bundle artifacts, task `context_bundle_id` linking, missing/stale map blocking, explicit waiver fallback, and task execution readiness enforcement.
19. Add tiered symbol metadata and descriptions.
   Done with `symbol_descriptions`, deterministic Python class/function/method docstring extraction, immediate leading comment extraction, richer deterministic metadata, source-hash invalidation, rescan replacement, explicit lazy model-generated descriptions for candidate symbols, `code-map list-symbol-descriptions`, and deterministic context ranking.
20. Add integration coverage from project creation or existing repo onboarding to codebase map readiness.
   Done with an end-to-end Phase 5 integration test covering empty map creation, scan readiness, context bundle assembly, symbols, dependencies, descriptions, ownership hints, artifacts, and audit events.
21. Add deterministic context ranking.
   Done for paths and symbols with reason codes. Ranking does not prune in-scope context in Phase 5.

## Minimal CLI Commands

```text
asec code-map init
asec code-map scan
asec code-map show
asec code-map list-files
asec code-map list-symbols
asec code-map list-dependencies
```

The exact command names should follow the current `asec` CLI structure.

## Storage Recommendation

Use SQLite plus artifacts.

Recommended tables:

1. `codebase_maps`
2. `code_files`
3. `code_symbols`
4. `code_dependency_edges`
5. `code_summaries`
6. `code_mapping_rules`

Recommended artifacts:

1. Map snapshot JSON. Deferred because SQLite map records and context bundles cover current replay needs.
2. Stub snapshot JSON. Deferred because persisted symbols, signatures, descriptions, optional LSP/ctags output, and ranking supersede the first-slice need.
3. Unsupported-path report JSON. Deferred because unsupported paths are persisted and included in context bundles.
4. Dependency graph snapshot JSON. Deferred because dependency edges are persisted and included in context bundles.

## First Acceptance Tests

1. New project creation initializes an empty codebase map. Done.
2. Existing repository onboarding creates a ready map.
   Done through `code-map init` and `code-map scan`.
3. Language detection selects Python for `.py` files.
   Done.
4. Unsupported files are persisted as unsupported, not ignored silently.
   Done for scanner file inventory.
5. Python adapter extracts imports, classes, functions, methods, constants, and signatures.
   Done.
6. Dependency edges are extracted for imports.
   Done for Python imports.
7. Unresolved imports are stored as unresolved edges.
   Done for Python imports that do not map to a local repository file.
8. Generated/ignored paths are excluded or marked according to deterministic rules.
   Done for initial scanner defaults.
9. Operator-corrected roots and ignored/generated paths affect scans.
   Done for `ignore`, `generated`, `source_root`, and `test_root` path-prefix rules.
10. Successful `write_file` and `edit_file` executions mark affected code intelligence records stale.
   Done.
11. CLI/helper output can replay the map, files, symbols, and dependency edges.
   Done.

## Phase 5 Non-Goals

1. No broad language support in the first slice.
2. No credentialed external embedding client in the first slice.
3. No model-generated summaries before exact extraction is implemented.
4. No worker autonomy based solely on generated summaries or symbol descriptions.
5. No dynamic runtime tracing.
6. No full semantic drift scoring.
7. No separate stub snapshot implementation unless context-size measurements prove persisted symbols are insufficient.
8. No extra map/dependency artifact snapshots beyond SQLite records and context-bundle/audit artifacts in Phase 5.
