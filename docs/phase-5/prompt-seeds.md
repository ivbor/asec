# Phase 5 Prompt Seeds

Phase 5 does not require prompts for the first deterministic code-intelligence slice.

Exact code extraction should be implemented with parsers and deterministic logic first.

## Inventory

| Prompt Area | Current Status | Phase 5 Use |
| --- | --- | --- |
| File summary prompt | Deferred | Summarize files after stubs and dependency edges exist |
| Module summary prompt | Deferred | Summarize related files after codebase map readiness |
| Domain summary prompt | Deferred | Group modules into product/domain concepts after map review |
| Architecture alignment prompt | Deferred | Compare code map to architecture/team boundaries after deterministic extraction |
| Context pruning prompt | Deferred | Recommend compact task bundles after stubs and summaries are versioned |

## Required Summary Output Contract

If summary prompts are introduced later in Phase 5, output should include:

1. Source map ID.
2. Source file paths.
3. Source content hashes or stub versions.
4. Summary type.
5. Key symbols referenced.
6. Key dependencies referenced.
7. Known unsupported or unresolved areas.
8. Source quality and limitations.
9. Freshness status.

## Hardening Before Live Use

1. Define summary output schemas.
2. Reuse Phase 3 model error taxonomy for summary model calls.
3. Add replay fixtures before accepting model-generated summaries.
4. Reject summaries whose source map or stubs are stale.
5. Keep exact stubs and dependency edges as the source of truth.
