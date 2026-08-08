# Code Intelligence Domain

The code-intelligence domain owns repository scanning, language detection, symbol extraction, dependency edges, code mapping rules, context bundle assembly, embeddings, and optional symbol descriptions.

## Start Here

- `codebase_map.py`: public code map lifecycle facade.
- `codebase_embeddings.py`: code-file embedding generation and listing.
- `codebase_scanning.py`: scanner support for inventory, path rules, file hashes, test/generated classification, and dependency-target resolution.
- `codebase_symbols.py`: symbol persistence and lazy model-generated symbol descriptions.
- `codebase_views.py`: row-to-dictionary view shaping for code maps, files, symbols, dependencies, rules, descriptions, and embeddings.
- `context_assembly.py`: context bundle creation and worker context enforcement.
- `context_ranking.py`: deterministic path and symbol ranking for assembled context.
- `detector.py` and `adapters/`: language detection and language-specific analysis.
- `ctags.py`, `lsp.py`, and `symbol_providers.py`: optional symbol-provider integrations.
- `embeddings.py`: local or external embedding providers.
- `storage/repositories/`: persistence entrypoints for this domain.

## Modules

`codebase_map.py`

- Public service facade for codebase map lifecycle operations.
- Creates, scans, refreshes, and lists codebase maps.
- Records files, symbols, dependency edges, mapping rules, summaries, and symbol descriptions through repository calls.

`codebase_embeddings.py`

- Generates code-file embeddings through the configured embedding provider.
- Stores embedding vectors as artifacts and records code-file summary rows for retrieval.
- Lists persisted code embeddings for a codebase map.

`codebase_scanning.py`

- Owns scanner support helpers for ignored/generated path rules, file inventory, content hashes, test/generated classification, and dependency-target resolution.
- Keeps low-level scanner mechanics out of the public codebase-map service facade.

`codebase_symbols.py`

- Persists extracted symbols and adapter-provided symbol descriptions during scans.
- Generates optional model-backed symbol descriptions lazily for selected candidate symbols.
- Records model invocations and generation audit events for traceability.

`codebase_views.py`

- Converts repository rows into public dictionaries returned by code-intelligence service functions.
- Keeps presentation payload shaping out of lifecycle and scanner code.

`context_assembly.py`

- Builds context bundles for executable tasks.
- Enforces code-intelligence usage before worker execution unless an approved waiver exists.

`context_ranking.py`

- Ranks selected paths and symbols without pruning in-scope context.
- Produces reason codes that explain why paths and symbols should receive worker attention.

`detector.py`

- Detects project languages and resolves file adapters.

`adapters/`

- Contains language-specific source analysis adapters.

`ctags.py`, `lsp.py`, `symbol_providers.py`

- Integrate optional symbol providers.

`embeddings.py`

- Integrates local or external embedding providers.

`storage/sql/`

- Stores code-intelligence SQL statements.

`storage/repositories/`

- Exposes code-intelligence persistence operations.

## Execution

This domain executes during project onboarding, codebase map scans, context-bundle creation, code intelligence refreshes, and worker prompt assembly.

## Boundaries

May call:

- Control-domain task/project records when assembling context or validating map ownership.
- Planning-domain team-boundary records when enriching context.
- Model clients for optional symbol descriptions.
- Shared storage infrastructure for database connections and transactions.
- Tracing and runtime logs.

Must not contain:

- Worker execution loops.
- Graph routing decisions.
- CLI presentation.
- SQL outside the code-intelligence storage package.

## Refactor Direction

Keep scanning, symbol extraction, context assembly, and provider integrations distinguishable. New code-intelligence SQL should be added to `code_intelligence/storage/sql/`, not to global storage.
