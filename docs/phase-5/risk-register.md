# Phase 5 Risk Register

| ID | Risk | Severity | Early Signal | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| P5-R001 | Codebase map claims support for unsupported language areas | High | Unsupported files appear as successfully mapped | Persist unsupported paths and adapter gaps explicitly | Platform |
| P5-R002 | Generated or vendored files pollute context | Medium | Large dependency/build directories dominate inventories | Add deterministic ignore/generated-path rules and operator corrections | Platform |
| P5-R003 | Stubs drift after file edits | High | Context bundle references old signatures or imports | Mark affected records stale after write/edit tools and content-hash changes | Platform |
| P5-R004 | Adapter logic becomes language-specific spaghetti | Medium | New language support changes core scanner modules | Use adapter registry and language-specific modules | Engineering Lead |
| P5-R005 | Summaries overstate behavior not present in exact syntax | Medium | Summary claims cannot be traced to symbols or dependencies | Build exact stubs first; require source references for summaries | Engineering Lead |
| P5-R006 | Dependency graph is treated as complete too early | Medium | Dynamic imports or unresolved imports are omitted silently | Store unresolved edges and partial-support warnings | Platform |
| P5-R007 | Existing repo onboarding chooses wrong roots | Medium | Tests or source directories are misclassified | Add scan review output and correction hooks | Operator |
| P5-R008 | New projects lack code intelligence records | Low | Map-dependent logic errors on empty repos | Initialize empty codebase map during project creation | Platform |
| P5-R009 | Embedding work distracts from deterministic extraction | Medium | Vector search is added before stubs/maps are reliable | Use deterministic local embeddings only after exact extraction and staleness are tested; keep external providers optional and injected | Product |
| P5-R010 | Model-generated summaries introduce unclassified LLM failures | Medium | Summary jobs fail without monitoring-ready error classes | Reuse Phase 3 model error taxonomy for all summary invocations | Platform |
| P5-R011 | Optional provider complexity leaks into core code intelligence | Medium | Scanner requires `ctags` or LSP to run | Keep `ctags` and LSP behind optional provider boundaries with deterministic fallback; both are implemented as opt-in command integrations | Platform |
| P5-R012 | Code intelligence exists but workers bypass it | High | Worker planning relies on raw file search while maps are ready or stale | Context assembly now requires ready maps or explicit waiver and task execution readiness requires an assembled context bundle | Engineering Lead |
| P5-R013 | Symbol descriptions become expensive or misleading | Medium | Model descriptions are generated for every symbol or contradict source metadata | Use tiered descriptions, deterministic extraction first, lazy model generation only for ambiguous candidates, and source-hash invalidation | Platform |

## Immediate Rules

1. No task context should depend on code intelligence before a map exists.
2. No unsupported file should be represented as fully mapped.
3. No semantic summary should be trusted without source map/stub references.
4. No new language should bypass the adapter interface.
5. No mandatory external embedding provider in the first deterministic implementation slice.
6. All Phase 5 model calls, if introduced later, must reuse existing model error handling unless a new error class is justified, documented, and tested.
7. `ctags` and LSP support are optional late-Phase-5 providers, not mandatory runtime dependencies. Both are implemented as opt-in command providers.
8. Worker context assembly uses code intelligence by default through the context bundle gate; task execution requires an assembled context bundle.
9. Symbol descriptions must be source-linked and tiered; do not eagerly summarize every symbol with a model.
