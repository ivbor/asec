# Control Plane Wireframe

This is a low-fidelity sketch for the primary local GUI experience. The goal is
to define what the operator should see and do before investing in detailed
visual polish.

## Primary Layout

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ ASEC Local Control Plane                         project / refresh / tick  │
├──────────────┬─────────────────────────────────────────────────────────────┤
│ Work         │ Current Run                                                 │
│ Approvals    │ Implement visual diff heatmap for GUI validation            │
│ Tools        │ Status: Needs Approval                                      │
│ Evidence     │ Current stage: Browser validation dependency approval        │
│ Benchmarks   │ Last event: worker requested browser_automation             │
│ Settings     ├─────────────────────────────────────────────────────────────┤
│              │ Pipeline                                                    │
│              │ Intake -> PM -> Architecture -> Planning -> Dispatch        │
│              │ -> Workers -> Review -> Validation -> Repair -> Done        │
│              ├─────────────────────────────────────┬───────────────────────┤
│              │ Work Tree                           │ Needs Your Decision   │
│              │ top-level task                      │ Approve local server  │
│              │   sprint plan                       │ Approve browser tool  │
│              │   worker team: frontend             │ Review allowlist diff │
│              │     attempt 1                       │                       │
│              │       frontend_plan                 │                       │
│              │       visual_analysis               │                       │
│              │       browser_automation blocked    │                       │
│              ├─────────────────────────────────────┴───────────────────────┤
│              │ Selected Evidence                                           │
│              │ trace, model call, tool request, artifact, log, screenshot  │
└──────────────┴─────────────────────────────────────────────────────────────┘
```

## Left Navigation

The sidebar switches perspectives. It should not duplicate another tab bar.

1. `Work`: default run tracking view.
2. `Approvals`: pending and historical decisions.
3. `Tools`: allowlist, registered tools, approved capabilities, dependencies.
4. `Evidence`: global evidence search.
5. `Benchmarks`: local benchmark and model-effort reports.
6. `Settings`: local diagnostics and configuration.

## Current Run Header

Purpose: answer "what am I looking at?"

Content:

1. Task title.
2. Run ID.
3. Current status.
4. Current stage.
5. Last event.
6. Last update time.
7. Primary action: `Run Tick`, `Resume`, or `Continue`.
8. Secondary actions: refresh, stop/pause later if supported.

## Pipeline Timeline

Purpose: answer "where is the work?"

Stages:

1. Intake.
2. PM.
3. Architecture.
4. Planning.
5. Dispatch.
6. Workers.
7. Review.
8. Validation.
9. Repair.
10. Done.

Each stage displays:

1. Status icon and label.
2. Count or summary.
3. Latest event time.
4. Blocker marker if present.

Selecting a stage filters the work tree and evidence drawer to that stage.

## Work Tree

Purpose: show the hierarchy of generated work.

Tree levels:

1. Top-level request.
2. PM clarification or requirements output.
3. Architecture output.
4. Sprint plan.
5. Engineering task.
6. Worker team.
7. Worker subtask.
8. Attempt.
9. Model call.
10. Tool request/execution.
11. Review.
12. Validation/repair record.

Each node shows:

1. Type.
2. Status.
3. Owner/source.
4. Latest event.
5. Evidence count.
6. Decision count, if any.

## Needs Your Decision Panel

Purpose: make human intervention obvious.

Priority order:

1. Safety or policy decisions.
2. Tool execution approvals.
3. Tool/capability registration approvals.
4. Allowlist changes.
5. Validation repair choices.
6. Worker review decisions.
7. Failed async job recovery.

Each decision card shows:

1. Request title.
2. Requesting node/worker.
3. Why the system needs it.
4. What approval enables.
5. Related dependency graph when relevant.
6. Approve, reject, request changes, or recover actions.

## Evidence Drawer

Purpose: show proof without changing pages.

Tabs inside selected evidence:

1. Summary.
2. Trace.
3. Model.
4. Tool.
5. Artifact.
6. Logs.
7. Diff.
8. Visual.

The drawer is contextual by default. The global Evidence view exists for
searching across runs and debugging.

## Tools Perspective

The Tools view should show:

1. Registered tools.
2. Approved capabilities.
3. Pending capability proposals.
4. Allowlist entries.
5. Tool dependency graph.
6. Recent tool execution results.

Tool dependencies should be visible as a graph/list:

```text
browser_automation
  requires local_server
    provided by local_process_server or container_server
  requires browser_runtime
  produces screenshots, DOM report, visual observations
```

## First Clickable Prototype

The first prototype should be static HTML with mock data, not wired to live
state. It should support switching these states:

1. Empty.
2. Running.
3. Blocked by approval.
4. Worker review.
5. Validation repair.
6. Done.

This lets us judge information architecture, wording, density, and visual
hierarchy before changing the production dashboard again.

