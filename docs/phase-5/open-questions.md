# Phase 5 Open Questions

These questions should be resolved while implementing the deterministic code-intelligence slice.

## Language Support

1. Which language should be supported first?
   - Proposed default: Python, because this repository is Python and can dogfood the adapter immediately.

2. Should TypeScript be added in the first Phase 5 slice?
   - Proposed default: no. Keep the registry ready, but implement one language first.

3. Should unsupported languages block map creation?
   - Proposed default: no. They should be recorded as unsupported paths and warnings while supported files are still mapped.

## Parsing and Stubs

4. Should parsing use external libraries?
   - Proposed default: use Python standard-library `ast` for Python first. Add external parsers only when a language needs them.

5. How much symbol detail belongs in the first stub format?
   - Proposed default: imports, classes, functions, methods, constants, public variables, line spans, and signatures when available.

6. Should private/internal symbols be included?
   - Proposed default: include them with visibility markers, but let context bundling filter later.

## Codebase Map

7. Should map snapshots be stored as normalized tables, JSON artifacts, or both?
   - Proposed default: normalized tables for queries plus JSON artifact snapshots for replay.

8. Who corrects source roots, generated paths, and ignored paths?
   - Proposed default: operator correction through a future CLI/helper; deterministic defaults come first.

9. How are generated files detected?
   - Proposed default: known directories, common suffixes, and explicit operator mapping rules. Do not infer too aggressively.

10. Should new projects automatically create empty maps?
   - Proposed default: yes, linked to the project repo path at creation time.

## Staleness and Updates

11. What marks code intelligence stale?
   - Proposed default: successful `write_file` or `edit_file` tool results, changed content hashes during scan, and mapping-rule changes.

12. Should staleness be file-level or map-level?
   - Proposed default: both. Mark changed files stale and mark aggregate map stale until refreshed.

13. Should failed tool executions mark records stale?
   - Proposed default: no, unless a partial artifact was actually written and detected by hash.

## Summaries and Embeddings

14. Should embeddings be implemented in the first slice?
   - Decision: implement deterministic local file embeddings after scanner, AST extraction, map persistence, correction rules, and staleness are in place. External/model embedding providers are supported through an injection interface and `.asec/config.toml`; the first external path is an OpenAI-compatible HTTP endpoint.

15. Should model-generated summaries be accepted without review?
   - Proposed default: no. Store source references and allow deterministic freshness checks.

16. Should LLM errors reuse the Phase 3 model error taxonomy?
   - Proposed default: yes. Introduce new model error classes only if Phase 5 exposes a new model-specific failure mode and tests it in the same pass.

17. Should symbol descriptions be generated for every symbol?
   - Decision: no. Use tiered metadata. Extract deterministic docstrings/comments/signature detail during scan, then lazily generate model descriptions only for ambiguous candidate symbols during context selection.

## Optional Providers

18. Should `ctags` and LSP support be included in Phase 5?
   - Decision: yes, but only as late optional providers after deterministic scanning, Python AST extraction, persistence, and staleness are working. Done as optional providers; neither is a required runtime dependency.

19. Which optional provider should come first?
   - Decision: `ctags` should come first for broad symbol discovery because it is simpler operationally. Done as an optional Universal Ctags-compatible command provider. LSP is done as an optional stdio language-server symbol provider interface.

## Worker Usage

20. Should workers use code intelligence by default?
   - Decision: yes. Implemented through context bundle assembly and task execution readiness. Missing or stale maps require refresh or an explicit operator waiver, and fallback raw search records why code intelligence was unavailable or insufficient.
