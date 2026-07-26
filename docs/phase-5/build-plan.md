# Phase 5 Build Plan

This plan defines the first implementation pass for language-aware code intelligence.

## Build Principles

1. Keep code intelligence modular by language.
2. Detect language/framework before choosing parsing or summarization behavior.
3. Prefer exact syntax/symbol extraction before semantic inference.
4. Treat unsupported languages as explicit gaps.
5. Build a codebase map for existing repositories before tasks depend on code intelligence.
6. Create an empty codebase map for new repositories by default.
7. Version generated stubs, summaries, and maps so regressions can be inspected.
8. Reuse Phase 3 model error taxonomy for any later model-generated summaries.
9. Integrate Phase 4 file-changing tool results with map/stub staleness.

## Language Adapter Model

Phase 5 should introduce a small adapter interface for language-specific behavior.

Required adapter responsibilities:

1. Detect whether the adapter supports a file or project root.
2. Parse files with language-native or proven parsers where available.
3. Extract imports, exports, classes, functions, methods, public variables, and constants.
4. Extract dependency edges.
5. Generate compact stubs.
6. Identify likely test files and entry points.
7. Mark unsupported or partially supported constructs explicitly.

Suggested modules:

```text
asec/code_intelligence/
  __init__.py
  adapters/
    __init__.py
    base.py
    python.py
  detector.py
  codebase_map.py
  stubs.py
  summaries.py
  dependencies.py
```

Start with one adapter, preferably Python for this repository, but keep the registry shape ready for TypeScript and other languages.

Optional late-Phase-5 providers can be added after the deterministic scanner, Python AST adapter, map persistence, and staleness behavior are working. `ctags` is the preferred first optional provider for broad symbol discovery and is available through an explicit Universal Ctags-compatible command configuration. LSP support is available as a stdio language-server symbol provider interface, not as required infrastructure.

Embedding generation follows the same optional-provider rule. The default provider is deterministic and local; external embedding providers plug in through the provider interface and must remain optional/configured, not implicit network dependencies. Runtime selection uses `.asec/config.toml`:

```toml
[embeddings]
provider = "local"
```

The first external integration is an OpenAI-compatible HTTP embedding endpoint:

```toml
[embeddings]
provider = "openai_compatible"
endpoint = "https://example.test/v1/embeddings"
model = "embedding-model"
api_key_env = "EMBEDDING_API_KEY"
timeout_seconds = 30
```

Optional `ctags` symbol extraction is disabled by default and selected with:

```toml
[ctags]
enabled = true
command = "ctags"
timeout_seconds = 10
```

The command must support JSON-lines output through `--output-format=json`.

Optional LSP symbol extraction is also disabled by default and selected with:

```toml
[lsp]
enabled = true
command = ["pyright-langserver", "--stdio"]
timeout_seconds = 10
```

Only one optional symbol provider should be enabled at a time. The LSP provider uses `textDocument/documentSymbol` and accepts both nested `DocumentSymbol` responses and flat `SymbolInformation` responses.

Recommended adapter protocol:

1. `supports_file(path, repo_root) -> bool`
2. `detect_project(repo_root) -> LanguageDetection`
3. `parse_file(path, content) -> ParsedCodeFile`
4. `extract_symbols(parsed) -> list[CodeSymbol]`
5. `extract_dependencies(parsed) -> list[DependencyEdge]`
6. `generate_stub(parsed) -> CodeStub`
7. `unsupported_reason(path, content) -> str | None`

Provider rules:

1. Core scanners depend on the adapter/provider interface, not directly on `ctags` or LSP.
2. Optional providers must report availability, version, and unsupported reasons.
3. Tests for optional providers should use fixture or mocked output unless the provider is a declared capability.
4. Missing optional providers must degrade to deterministic adapters rather than blocking Phase 5.

## Codebase Map

The codebase map should summarize repository structure before worker planning relies on code intelligence.

Recommended map contents:

1. Project/repository ID.
2. Detected languages and detection strength.
3. Framework/package manifests.
4. Source roots.
5. Test roots.
6. Ignored and generated paths.
7. File inventory.
8. Module inventory.
9. Symbol inventory.
10. Dependency edges.
11. Entry points.
12. Ownership hints from architecture/team boundaries.
    Done as derived context-bundle hints from approved team boundaries; code intelligence does not introduce a separate editable ownership map.
13. Last scan timestamp and scan status.

Recommended storage:

1. Use normalized SQLite tables for map, file, symbol, and dependency queries.
2. Store JSON artifact snapshots for replayable map/stub reports.
3. Store content hashes so stale records can be detected without reading every artifact.
4. Keep unsupported paths queryable.
5. Persist operator correction rules separately from scanner defaults.
6. Mark maps stale when correction rules change.

## Existing Repository Onboarding

For existing repositories, Phase 5 should provide a mapping command or helper that:

1. Scans the repository.
2. Detects supported languages and manifests.
3. Builds the initial codebase map.
4. Records unsupported language areas.
5. Lets the operator review or correct roots, ignored paths, generated paths, and ownership hints.
   Done for roots, ignored paths, and generated paths. Ownership remains sourced from architecture/team-boundary records instead of separate code-map correction rules.
6. Stores the map before context bundles depend on it.

## New Repository Default

For newly created repositories or projects, Phase 5 should create an empty codebase map by default.

The map should then update when:

1. Files are generated.
2. Files are edited.
3. Dependencies/manifests change.
4. Architecture/team boundaries change.
5. Operator-corrected mapping rules change.

## Phase 4 Integration

Phase 5 should subscribe to or be called from successful file-changing tool execution paths.

Required behavior:

1. A successful `write_file` marks the target file and codebase map stale.
   Done.
2. A successful `edit_file` marks the target file and codebase map stale.
   Done.
3. Failed tool executions do not mark code intelligence stale unless a changed hash is detected during the next scan.
   Done for current executor failure paths.
4. Test and read-only tools do not mark code intelligence stale.
5. Staleness events should be auditable.

## Code Intelligence Usage Enforcement

Code intelligence should become the default navigation layer before workers plan or edit repository code.

Required behavior:

1. Before task planning or implementation context assembly, load the project codebase map.
2. If no map exists, create an empty map and require a scan before relying on repository context.
3. If the map is stale, require a refresh or an explicit operator waiver before worker context is assembled.
4. Use code files, symbols, dependency edges, ownership hints, unsupported paths, and embeddings to select candidate files before falling back to raw repository search.
   Done for deterministic ranking metadata over selected paths and symbols. The first pass ranks without pruning.
5. Record the map ID, map status, scan timestamp, and selected paths/symbols in the task context artifact.
   Done, with derived ownership hints added from approved team boundaries.
6. When unsupported paths intersect the task scope, surface them explicitly instead of hiding them behind fallback search.
7. Allow direct file search as a fallback only when the map is missing, incomplete, or waived, and record the reason.

Acceptance tests:

1. Worker/task context assembly refuses to rely on a missing or stale map without refresh or waiver.
2. Context assembly uses code symbols and dependencies to select relevant files for a task.
3. A waiver records why code intelligence could not be used and which fallback was used.
4. Unsupported paths in the selected task scope are reported in the context artifact.

## Symbol Metadata and Descriptions

Symbol descriptions should be generated in tiers so the system improves navigation without spending model calls on every small symbol.

Tier 1 is deterministic syntax metadata and is already part of the symbol inventory: name, qualified name, symbol type, signature, line span, visibility, parent symbol, file path, and language.

Tier 2 should be deterministic extracted descriptions:

1. Python docstrings for modules, classes, functions, and methods.
   Done for class, function, and method symbols.
2. Leading comments when they are adjacent to a symbol and clearly attached.
   Done for immediate leading comments on Python classes, functions, methods, constants, and variables.
3. Type annotation and signature detail.
   Done for Python function parameters, return annotations, and annotated assignments.
4. Constant value shape where useful and safe to represent.
   Done for Python literal/category shapes without storing raw values.
5. Source hash for invalidation.
   Done for persisted symbol descriptions.

Tier 3 should be lazy model-generated descriptions:

1. Generate only for candidate symbols during ambiguous context selection.
   Done through an explicit candidate-symbol helper; ranking integration remains separate.
2. Prefer public/exported symbols, large symbols, command handlers, adapters, workflows, and service boundaries.
3. Skip generated files, tiny private helpers, simple assignments, and symbols with sufficient deterministic docstrings unless requested.
4. Cache by symbol ID and source hash.
   Done for generated model descriptions.
5. Reuse Phase 3 model error taxonomy for failures.
   Done for model description generation failures.
6. Mark descriptions stale when the owning file changes.

Recommended storage:

```text
symbol_descriptions
- id
- code_symbol_id
- source_hash
- description
- source_type: docstring | comment | model
- source_quality: formal | conventional | generated
- metadata
- generated_at
```

Acceptance tests:

1. Python docstrings are extracted deterministically into symbol descriptions.
   Done for class, function, and method symbols.
2. Changing a file marks affected symbol descriptions stale or invalidates them by source hash.
   Done through source-hash persistence and rescan replacement.
3. Model-generated descriptions are requested only for selected candidate symbols, not for the full repository.
   Done through explicit `candidate_symbol_ids`.
4. Description generation failures are classified through the model error taxonomy.
   Done.

## First Acceptance Tests

1. Language detection chooses the Python adapter for this repository.
   Done for deterministic file/project detection.
2. Unsupported file types are reported explicitly.
   Done for deterministic file detection.
3. A Python file produces imports, classes, functions, and method signatures.
   Done for imports, classes, functions, methods, constants, variables, signatures, parent links, and line spans.
4. Dependency edges are extracted for supported imports.
   Done for Python imports, including deterministic local target resolution when a repository file matches.
5. A codebase map can be created for an existing repository.
   Done through scanner helper and `code-map` CLI.
6. A new project/repository creates an empty codebase map by default. Done for project creation.
7. Updating a file marks affected map/stub/summary records stale.
   Done for map/file records after successful `write_file` and `edit_file`.
8. CLI/helper inspection can replay map, file, symbol, dependency, and unsupported-path records.
   Done for helpers and CLI.
9. Model-generated summary code, if introduced, classifies failures through the existing model error taxonomy.
10. Operator correction rules affect scanner output and are auditable.
   Done for `ignore`, `generated`, `source_root`, and `test_root`.
11. Deterministic local file embeddings can be generated and replayed.
   Done with `local_lexical_hash` embedding artifacts linked from `code_summaries`.
12. Optional external embedding providers can be injected without changing scanner behavior.
   Done for the provider interface, artifact metadata, config selection, and OpenAI-compatible HTTP provider. Provider-specific SDK clients remain future work.
13. Optional `ctags` symbol provider can be configured without becoming a scanner dependency.
   Done for command availability checks, JSON-lines parsing, config selection, and scanner injection.
14. Optional LSP symbol provider can be configured without becoming a scanner dependency.
   Done for stdio command configuration, availability checks, `textDocument/documentSymbol` parsing, config selection, and scanner injection through the shared symbol-provider resolver.
15. Code intelligence is enforced as the default worker navigation layer before task context assembly.
   Done with context bundle assembly, ready-map requirement, waiver fallback recording, selected path/symbol/dependency capture, unsupported-path reporting, task `context_bundle_id` linking, and execution readiness enforcement.
16. Tiered symbol metadata and descriptions improve symbol selection without eager full-repo model summarization.
   Done for deterministic Python docstrings, immediate leading comments, type/signature metadata, constant value shapes, source-hash storage, rescan replacement, lazy model-generated candidate descriptions, model-error classification, CLI inspection, and context-ranking integration.
17. End-to-end project onboarding, scan readiness, and context assembly are covered by Phase 5 integration tests.
   Done.
18. Context ranking guides worker attention without dropping in-scope context.
   Done with deterministic path/symbol ranks and reason codes in context bundles.

## Non-Goals

1. No broad language support in the first slice.
2. No semantic-only code understanding before exact extraction exists.
3. No hidden fallback that pretends unsupported languages are fully mapped.
4. No worker autonomy based solely on generated summaries.
5. No mandatory `ctags` or LSP runtime dependency in Phase 5.
6. No mandatory external embedding runtime dependency in Phase 5.
7. No separate stub snapshot implementation unless context-size measurements show the existing symbol map is insufficient.
8. No extra map/dependency artifact snapshots beyond existing SQLite records and context-bundle artifacts in Phase 5.
