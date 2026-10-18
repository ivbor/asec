# Local Control Plane UX Flow

## Core User Jobs

The local GUI has one primary job: help a single trusted operator track work
from initial request to completion.

The operator should be able to:

1. Start a new piece of work through the PM path or directly through the
   engineering lead path.
2. Resume or inspect an active run.
3. See the current pipeline stage and the next expected transition.
4. Drill from the top-level request into generated tasks, worker teams,
   attempts, tool calls, reviews, validations, repairs, and artifacts.
5. Approve or reject only explicit human decisions: tool execution,
   allowlist/capability changes, registered tools, retry/repair choices, and
   accept/reject review decisions.
6. Understand why the system is blocked without reading raw JSON or database
   state.
7. Inspect evidence in context: logs, traces, model calls, tool calls,
   artifacts, diffs, screenshots, heatmaps, and benchmark records.

## Happy Path

```text
1. Operator enters a task.
2. Operator chooses PM intake or direct engineering lead intake.
3. System creates a run and shows the canonical pipeline.
4. PM/architecture/planning produce structured outputs.
5. Engineering tasks are dispatched to worker teams.
6. Worker teams run attempts and tool loops.
7. Review decides accept, retry, request changes, or escalate.
8. Validation runs after accepted changes.
9. Repair loops run if validation fails.
10. Work ends with accepted artifacts, logs, traces, and benchmark evidence.
```

The GUI should keep the same mental model throughout this flow: a single
work tree on the left/center, decisions on the right, evidence attached to the
selected node.

## Main Screen Model

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ Current Run Header                                                         │
│ task title, status, current stage, last update, run tick/resume            │
├────────────────────────────────────────────────────────────────────────────┤
│ Pipeline Timeline                                                          │
│ Intake -> PM -> Architecture -> Planning -> Dispatch -> Workers -> Review  │
│        -> Validation -> Repair/Done                                        │
├──────────────────────────────────────────────┬─────────────────────────────┤
│ Work Tree / Timeline                         │ Needs Your Decision         │
│ top task                                     │ approvals                   │
│   PM output                                  │ tool execution              │
│   architecture output                        │ allowlist/tool registration │
│   planned engineering tasks                  │ retry/repair choices        │
│     worker team                              │ review accept/reject        │
│       attempt                                │                             │
│       tool calls                             │                             │
│       review                                 │                             │
├──────────────────────────────────────────────┴─────────────────────────────┤
│ Evidence Drawer / Inspector                                                │
│ selected-node traces, logs, model calls, artifacts, diffs, screenshots     │
└────────────────────────────────────────────────────────────────────────────┘
```

## Navigation Model

The left sidebar should not duplicate a top tab bar. It should be a stable
way to switch between major perspectives:

1. `Work`: current run, pipeline, hierarchy, decisions, evidence.
2. `Approvals`: all pending and historical human decisions.
3. `Tools`: allowlist, registered tools, capabilities, dependency graph.
4. `Evidence`: searchable traces, logs, model calls, tool calls, artifacts.
5. `Benchmarks`: deterministic local benchmark and model-selection reports.
6. `Settings`: local storage, model profiles, runtime diagnostics.

The default screen is `Work`. A new user should not need to understand the
sidebar before understanding the current run.

## Decision Flow

Human decisions are interruptions, not ordinary pages. When a decision exists,
the GUI should show it in the right-side `Needs Your Decision` panel and link
it back to the exact work node that caused it.

Decision categories:

1. Tool execution approval.
2. Tool/capability registration approval.
3. Allowlist update approval.
4. Dependency-provider approval, such as local server or browser automation
   runtime.
5. Worker review: accept, retry selected, retry all, request changes.
6. Validation repair choice.
7. Failed async dispatch job recovery: retry, recover, abandon.

Each decision must show:

1. Who or what requested it.
2. Why it is needed.
3. What will happen if approved.
4. What artifacts or evidence it may produce.
5. The policy state.
6. Safe actions.

## Evidence Flow

Evidence should be contextual first and searchable second.

Contextual evidence appears when a user selects a pipeline stage, task, worker
team, attempt, tool call, model call, review, or validation record. The global
Evidence view is for search, comparison, and debugging.

Evidence categories:

1. Trace event.
2. Runtime log.
3. Model invocation.
4. Tool request.
5. Tool execution result.
6. Artifact.
7. Diff.
8. Screenshot.
9. Visual-diff heatmap.
10. Benchmark record.

## Out Of Scope For Local Core

These items should not shape the first local GUI:

1. Production authentication.
2. RBAC.
3. Organizations.
4. Multi-user collaboration.
5. Billing.
6. Public internet deployment.
7. Tenant isolation screens.

The local GUI may show trusted local diagnostics, but it must not imply that
the local control plane is a hosted product security boundary.

