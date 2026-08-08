# Phase 3

Phase 3 turns approved architecture into sprint plans and supervised implementation work.

## Current Status

Phase 3 is closed as a deterministic implementation phase.

Implemented:

1. Phase 3 planning documents.
2. Architecture package revision schema and deterministic versioning helpers.
3. Sprint plan schema and model validation.
4. Sprint task candidate schema and model validation.
5. Sprint plan create/list/show lifecycle helpers with architecture revision guards.
6. Sprint task candidate create/list/show lifecycle helpers with sprint plan and team boundary guards.
7. Capability readiness report schema and deterministic create/list/show helpers.
8. Sprint approval readiness validation for task completeness, current architecture, and capability report context.
9. Sprint approval ledger integration and approved status mutation.
10. Task promotion from approved sprint task candidates to executable planned tasks.
11. Capability execution gate with explicit waiver handling for implementation or alternative analysis.
12. Sprint CLI commands for plan lifecycle, task candidates, promotion, and capability checks.
13. Worker dispatch readiness gate for sprint-approved promoted tasks.
14. Sprint planner prompt contract with static, replay, and live-capable model-call test scaffolding.
15. Deterministic architecture-to-sprint regression fixtures for typical platform and capability-gap transitions.
16. Operator-facing sprint-planning model-call test commands.
17. Shared LLM error taxonomy and deterministic classifier.
18. PM model-call test replay/live outputs include LLM error classification metadata.
19. Architecture model-call test replay/live outputs include LLM error classification metadata.
20. Sprint-planning model-call test replay/live outputs include LLM error classification metadata.
21. Model invocation result ledger with SQLite metadata and JSON artifact payloads.
22. Live PM, architecture, and sprint-planning model-call test invocations persist ledger rows and link run JSON to invocation IDs.
23. Local broker/pub-sub infrastructure for typed event collection.
24. Live model-call test invocation storage emits `model_invocation.completed` events and persists through a storage subscriber.

Target deliverables:

1. Sprint planning from an approved architecture package.
2. Task decomposition using team boundaries.
3. Capability checks before task dispatch.
4. Human approval for sprint plans.
5. Sprint task generation with ownership and dependency boundaries.
6. Worker execution readiness gates.

Documents:

1. `foundations.md` defines sprint planning entities, gates, and constraints.
2. `gap-analysis.md` tracks missing implementation pieces.
3. `open-questions.md` records decisions needed before implementation.
4. `risk-register.md` lists sprint-planning and execution-readiness risks.
5. `implementation-slice.md` proposes the smallest useful Phase 3 build.
6. `prompt-seeds.md` maps sprint-planning prompt needs.
7. `build-plan.md` defines proposed modules, tests, and build order.

Recommended next step:

Use Phase 4 for tool executor hardening, approval boundaries, execution result durability, and replayable audit trails.

Deferred to Phase 8:

1. Full lifecycle semantic drift checks across requirements, architecture, sprint planning, implementation, review, and feedback loops.
2. Long-horizon model-output comparison across repeated phase transitions.
3. Drift trend reporting after the system can complete and review full delivery loops.
