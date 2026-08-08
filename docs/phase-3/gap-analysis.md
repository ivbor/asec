# Phase 3 Gap Analysis

This document tracks missing pieces before Phase 3 implementation.

## Missing Product Decisions

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| Sprint size is undefined | Generated plans may be too large or too small | Start with 3-7 tasks per sprint |
| Task granularity is undefined | Workers may receive broad or vague work | Require one clear owner, owned path set, acceptance criteria, and tests per task |
| Approval context is undefined | Human approver may lack enough evidence | Include architecture link, task list, risks, capability gaps, and test strategy |
| Capability waiver rules are undefined | Resolved: missing capabilities block task execution unless explicitly waived; waiver should drive implementation or alternative analysis | Implement execution gate and waiver handling |
| Architecture versioning is undefined | Sprint plans may point to stale architecture | Add package revision/version and supersession links |

## Missing Technical Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| No architecture versioning | Implemented with package revision records, project-local versions, approval links, requirements history links, and supersession references | Link sprint plans to revisions |
| No LLM-specific error taxonomy | Implemented with `asec/model_clients/errors.py` and deterministic classifier tests | Reuse these classes in later phases unless a new tested failure mode appears |
| LLM-specific error classification is not integrated into all model-call test outputs | Implemented for PM, architecture, and sprint-planning replay/live model-call test outputs | Reuse classifier output in future model-output paths |
| No model invocation result ledger | Implemented with SQLite metadata rows plus JSON artifacts for prompt, output, and stderr payloads | Reuse the ledger for future persisted workflow model calls |
| Live model-call test model calls are not stored in the invocation ledger | Implemented for PM, architecture, and sprint-planning live model-call tests | Use broker-backed storage for future model invocation producers |
| No broker/pub-sub collection path for model invocation events | Implemented with local broker abstraction, `model_invocation.completed` events, and a SQLite/artifact storage subscriber | Add external broker adapters only when cross-process collection is needed |
| No deterministic Phase 3 infrastructure gap remains | Phase 3 deterministic sprint planning, worker readiness path, model-call test-output error reporting, live model-call test invocation storage, broker infrastructure, and invocation event emission are implemented | Phase 3 is closed |

## Missing Prompt/Model-Call Test Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| Sprint planner prompt is undefined | Implemented with `prompts/sprint_planner.md` and a static contract check | Keep prompt changes gated by model-call tests |
| No sprint planner fixtures | Implemented with static/replay fixtures for approved architecture to sprint-plan transitions | Add more fixtures only when new transition types appear |
| No operator-facing sprint-planning model-call test command | Implemented with `.venv/bin/pytest tests/model_calls/test_*_model_calls.py` | Use static and replay modes for deterministic checks |

## Build Readiness

Phase 3 is closed. It provides deterministic sprint plan persistence, task validation, capability checks, approval gates, model invocation storage, local broker event collection, and LLM error classification.

Deferred/non-blocking work:

1. More sprint-planning replay fixtures only when new architecture-to-sprint transition types appear.
2. Optional live sprint-planning model-call test smoke runs when intentionally sampling current model behavior.
3. External broker adapters only when cross-process workers need event collection.
4. Full lifecycle semantic drift checks belong to Phase 8, after implementation, review, and feedback loops exist.
