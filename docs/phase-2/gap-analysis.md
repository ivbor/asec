# Phase 2 Gap Analysis

This document tracks missing pieces before Phase 2 implementation.

## Missing Product Decisions

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| Architecture package approval flow is undefined | Sprint planning may consume weak architecture | Require engineering-lead review plus human approval |
| ADR minimum quality bar is undefined | Decisions may lack tradeoffs | Require context, decision, alternatives, consequences, and owner |
| Architecture package versioning is deferred | Requirement changes may leave multiple architecture iterations to compare later | Phase 2 marks approved packages `changes_requested`; Phase 3 should add explicit version/supersession links |
| Team boundary granularity is undefined | Sprint tasks may overlap ownership | Start with coarse domain/module boundaries |

## Missing Technical Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| Architecture package table | Implemented with create/list/show/update operations, approval guards, approval ledger records, package CLI access, invalidation on approved requirement changes, and sprint-planning readiness checkpoint | Add explicit versioning in Phase 3 |
| Architecture review table | Implemented with create/list operations, approval guard integration, and engineering-lead output contract | Add replay/live model-call tests before live model use |
| Team boundary table | Implemented with create/list operations and CLI access | Add sprint-planning consumption in Phase 3 |
| No architecture approval helper | Implemented with guarded status transition, audit event, approval ledger record, package approval CLI, and sprint-planning readiness checkpoint | Add replay/live model-call tests before live model use |
| No package invalidation logic | Implemented: approved packages move to `changes_requested` after approved requirements change | Add explicit supersession/versioning later if needed |

## Missing Prompt/Model-Call Test Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| Architect prompt output contract | Implemented as draft prompt plus static/replay/live-capable model-call tests | Add operational live model gate later if needed |
| Engineering-lead prompt output contract | Implemented as draft prompt plus static/replay/live-capable model-call tests | Add operational live model gate later if needed |
| No architecture replay fixtures | Implemented with architect and engineering-lead replay fixtures | Add more fixtures as real architecture examples accumulate |

## Build Readiness

Phase 2 can start with deterministic schema and lifecycle helpers before any model-generated architecture is introduced.

Recommended first implementation focus:

1. Phase 2 deterministic scope is complete. Move sprint planning and explicit package versioning to Phase 3.
