# V2 Roadmap

V2 starts after the pragmatic MVP: the tool can plan, dispatch, execute, review, and merge supervised worker work, but the loop is too slow and too ceremonious for small implementation changes.

The purpose of V2 is to bring the MVP closer to the original graph in `plan.md`: sprint-level orchestration, parallel team worker subgraphs, fast local worker retry loops, architecture drift control, and project benchmarks.

## MVP Closure Statement

The MVP is considered complete when:

1. A project can move from requirements through architecture, sprint tasks, worker execution, review, operator decision, merge readiness, and post-merge validation.
2. Workers can make repository changes through the supervised tool loop.
3. Worker runs, model invocations, tool executions, audit events, runtime logs, reviews, and merge records are persisted.
4. The operator can inspect and gate important transitions.

Known MVP limitation: worker execution works, but too slowly. The current system often turns small implementation concerns into full lifecycle tasks, which creates too much loop overhead.

## V2 Goal

Make the MVP behave like the originally planned software-company graph rather than a sequence of tiny top-level tasks.

V2 should:

1. Treat sprint tasks as meaningful work packages.
2. Run quick worker subloops inside each task until success, exhaustion, or a real blocker.
3. Keep operator gates for promotions, final acceptance, new tools, dependencies, and high-risk decisions.
4. Move architecture drift control into a scheduled or threshold-triggered review layer.
5. Add project benchmarks so quality, speed, coverage, and loop overhead can be measured over time.

## Documents

1. `roadmap.md` defines the V2 roadmap.
2. `worker-subloops.md` defines the pivot from full-loop tiny tasks to fast worker subgraphs.
3. `task-packaging.md` defines V2.2 task sizing and consolidation policy.
4. `architecture-drift.md` moves Phase 8 drift work into V2.
5. `benchmarking.md` defines benchmark ownership and initial benchmark types.
6. `open-questions.md` records decisions that should not be rushed.
