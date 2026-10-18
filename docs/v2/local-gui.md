# Local GUI Control Plane

The local GUI is an operator interface for one ASEC installation. It makes
the current graph, evidence, gates, and recovery actions understandable
without requiring direct database queries or knowledge of internal CLI
commands. It is not a second workflow engine.

The visual UX sketch track lives in `docs/gui/`. Use it to iterate on user
flow, wireframes, state sketches, and theme rationale before making another
large production dashboard pass.

## Design Direction

The GUI should feel like a quiet local operations console: dense enough for
repeat use, calm enough to trust, and focused on the next safe action. The
first screen is the current control plane, not a landing page or product
marketing surface.

Design constraints:

1. Show real local state first: current run, pipeline stage, blockers, queue,
   pending approvals, recent evidence, and health.
2. Keep actions explicit and policy-backed. The GUI can trigger only commands
   already allowed by application services.
3. Prefer scan-friendly tables, timelines, split panes, drawers, and logs over
   decorative cards.
4. Avoid nested cards, oversized hero sections, gradient backgrounds, and
   one-color themes.
5. Use stable dimensions for nav, toolbars, stage nodes, counters, icon
   buttons, tables, and artifact previews so live updates do not shift the
   layout.

## Visual Foundations

### Color Tokens

| Token | Value | Use |
| --- | --- | --- |
| `--color-bg` | `#F6F8FB` | App background. |
| `--color-surface` | `#FFFFFF` | Tables, panels, drawers, modals. |
| `--color-surface-muted` | `#EEF2F6` | Toolbar and table header backgrounds. |
| `--color-border` | `#D6DEE8` | Structural dividers and control borders. |
| `--color-border-strong` | `#9AA8B8` | Focused controls and selected panels. |
| `--color-text` | `#172033` | Primary text. |
| `--color-text-muted` | `#5E6B80` | Metadata, timestamps, helper text. |
| `--color-accent` | `#2563EB` | Primary selected state and links. |
| `--color-action` | `#0F766E` | Safe execution controls. |
| `--color-success` | `#16803C` | Completed and accepted states. |
| `--color-warning` | `#B7791F` | Needs review, stale, retryable states. |
| `--color-danger` | `#C2410C` | Failed, rejected, destructive confirmations. |
| `--color-blocked` | `#6D28D9` | Blocked or awaiting approval states. |
| `--color-info` | `#0369A1` | Informational traces and pending work. |
| `--color-code-bg` | `#101828` | Log and transcript viewers. |
| `--color-code-text` | `#E5E7EB` | Log and transcript text. |

Status colors should be secondary to status text and icons. The interface must
remain understandable without relying on color alone.

### Typography

Use a system-first sans stack so the local dashboard has no required font
asset:

```css
font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont,
  "Segoe UI", sans-serif;
```

Use this monospace stack for logs, IDs, paths, diffs, and JSON previews:

```css
font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono",
  monospace;
```

Type scale:

| Token | Size / Line height | Use |
| --- | --- | --- |
| `--font-xs` | `12px / 16px` | Metadata, table hints, timestamps. |
| `--font-sm` | `13px / 18px` | Dense tables, nav, compact controls. |
| `--font-md` | `14px / 20px` | Default body and form text. |
| `--font-lg` | `16px / 24px` | Panel titles and important counters. |
| `--font-xl` | `20px / 28px` | Page title only. |

Headings inside panels should stay compact. Hero-scale type is not appropriate
for this interface.

### Icons

When the GUI moves to a bundled frontend, use Lucide icons. Until then, the
dependency-free dashboard can use a small inline SVG symbol set with the same
semantic names.

Required icon names:

| Icon | Use |
| --- | --- |
| `Activity` | Overview and pipeline activity. |
| `GitBranch` | Graph, dependencies, and pipeline branches. |
| `Play` | Run tick or resume. |
| `PauseCircle` | Paused or waiting work. |
| `CheckCircle` | Accepted, completed, passed. |
| `XCircle` | Failed or rejected. |
| `AlertTriangle` | Blocked, warning, needs attention. |
| `Clock` | Queued, running, stale, timestamps. |
| `FileText` | Artifacts, logs, traces. |
| `Database` | SQLite and storage diagnostics. |
| `Wrench` | Tools and plugin capabilities. |
| `ShieldCheck` | Approvals and policy gates. |
| `RotateCcw` | Retry and recovery actions. |
| `Eye` | Inspect and preview. |
| `ExternalLink` | Open artifact or source. |
| `Download` | Export artifact. |
| `Search` | Filter/search input. |
| `Filter` | Filter menu. |
| `ChevronRight` | Expand row or drill in. |
| `ChevronDown` | Collapse row or menu. |
| `Terminal` | Command output and runtime logs. |
| `Bot` | Model calls and worker agents. |
| `Gauge` | Benchmarks and model-selection reports. |
| `Image` | Screenshots, visual diffs, heatmaps. |
| `Layers` | Grouped artifacts or stages. |
| `SlidersHorizontal` | Settings and local configuration. |

Icon-only buttons must have accessible labels and tooltips. Text buttons are
reserved for clear commands such as `Run Tick`, `Approve`, `Reject`, `Retry`,
and `Request Changes`.

### Layout And Spacing

Use an 8px spacing scale. The desktop shell has a fixed-width left navigation,
a flexible main content area, and an optional right inspector.

| Area | Desktop target | Responsive behavior |
| --- | --- | --- |
| Top bar | `56px` high | Remains fixed above content. |
| Left nav | `232px` wide | Collapses to icons on tablet; drawer on mobile. |
| Main content | Fluid | Single column on narrow screens. |
| Right inspector | `360px` wide | Drawer on tablet/mobile. |
| Toolbar controls | `32px` high | Wrap to second row only below tablet width. |
| Stage node | `160px x 64px` | Horizontal scroll on mobile. |
| Table row | `40px` min | Keeps action icons fixed width. |
| Log viewer | `320px` min height | Expands inside detail pages. |

Breakpoints:

1. Desktop, `>= 1180px`: left nav, main content, and right inspector can be
   visible together.
2. Tablet, `768px - 1179px`: left nav can collapse; inspector becomes a drawer.
3. Mobile, `< 768px`: single-column views, sticky top bar, horizontally
   scrollable pipeline and tables where needed.

## Component Definitions

These components describe structure and behavior. They do not require a new
frontend framework for the first pass.

### AppShell

Purpose: Owns the persistent layout and refresh lifecycle.

Content:

1. Top bar with project scope, current run, local API status, refresh, and run
   control.
2. Left nav with primary pages.
3. Main content region.
4. Optional right inspector for selected work, evidence, or tool request.

States: loading, connected, stale, API error, empty project, scoped project.

### TopBar

Purpose: Shows local installation state and global commands.

Content: project selector, SQLite/backend status, active run ID, last refresh
time, run tick button, refresh button, local server indicator.

Actions: refresh, run tick, open settings, open diagnostics.

### SidebarNav

Purpose: Keeps the control plane navigable without creating dashboard tabs for
every tool.

Items:

1. Overview.
2. Runs.
3. Tasks.
4. Workers.
5. Approvals.
6. Evidence.
7. Benchmarks.
8. Settings.

### PipelineProgress

Purpose: Makes current pipeline progression visible at a glance.

Stages:

1. Requirements.
2. Architecture.
3. Sprint Planning.
4. Dispatch.
5. Worker Loop.
6. Review.
7. Audit / Merge Readiness.
8. Validation.

Each stage shows status icon, count summary, latest event time, and a drill-in
target. Blocked stages expose the blocking gate and recommended safe action.

### WorkQueueTable

Purpose: Lists actionable work without raw JSON.

Columns: type, title or ID, status, owner/source, updated time, next action.

Interactions: sort, filter by status/type, row select opens inspector, action
icons stay fixed on the right.

### ApprovalQueue

Purpose: Separates approval decisions from ordinary work inspection.

Rows: request type, requester, capability/tool, dependency requirements,
reason, created time, policy state, approve/reject/request changes actions.

The component must distinguish capability approval from execution approval.

### ToolDependencyGraph

Purpose: Explains why a tool can or cannot execute.

Content: required dependencies, available providers, missing dependencies,
approved provider path, and current execution gate.

Initial use: frontend tools, browser automation, local server, browser runtime,
container/local-process runtime provider.

### EvidenceTimeline

Purpose: Connects stages and tasks to traces, artifacts, logs, model
invocations, tool results, screenshots, visual diffs, and benchmark records.

Interactions: filter by source/type/status, select an item, open preview,
copy local path or ID.

### ArtifactPreview

Purpose: Shows useful artifact content without leaving the GUI.

Variants: text/JSON, diff, log, image, heatmap, screenshot set, unknown binary.

For frontend validation artifacts, show viewport, mean delta, heatmap hot
regions, nonblank status, overlap count, and artifact completeness.

### TraceTimeline

Purpose: Makes the local task/worker/review loop inspectable.

Content: ordered events, status changes, graph nodes, policy gates, retries,
review outcomes, and related artifacts.

### LogViewer

Purpose: Displays runtime logs, command output, model transcript snippets, and
tool output.

Features: monospace rendering, severity filter, wrap toggle, search, copy ID.

### ModelInvocationPanel

Purpose: Shows model/provider usage and effort suggestions.

Content: requested model, selected model, suggested effort, applied effort,
reason summary, token estimates, duration, result status, and calibration
report link.

### BenchmarkPanel

Purpose: Summarizes deterministic local benchmark results and model-selection
calibration.

Content: latest run, pass/fail counts, duration, token/cost estimates,
selected benchmark fixture, model/effort accuracy report.

### InspectorDrawer

Purpose: Provides a consistent detail surface from any page.

Variants: task, worker run, worker team, approval request, trace, artifact,
model invocation, benchmark report.

Actions are context-specific and must remain policy-backed.

### Common States

Every page and component needs these states:

1. Loading.
2. Empty.
3. Error.
4. Stale data.
5. Blocked by approval.
6. Permission or policy denial.
7. Success after action.

## Page Structures

### Overview

The default route is the control room.

Structure:

1. Top status strip: project, active run, local API health, storage backend,
   pending approvals, failed jobs.
2. PipelineProgress across the width.
3. Two-column operational region:
   - Left: WorkQueueTable with ready, running, blocked, and review work.
   - Right: ApprovalQueue and blockers.
4. Lower region:
   - EvidenceTimeline for recent traces/artifacts/logs.
   - BenchmarkPanel summary.
   - ModelInvocationPanel summary for recent model/effort decisions.

### Runs

Purpose: Inspect one run from start through validation.

Structure:

1. Run header with status, timestamps, task counts, and safe actions.
2. PipelineProgress scoped to the run.
3. Worker/team table.
4. TraceTimeline.
5. ArtifactPreview for selected evidence.
6. InspectorDrawer for selected task or worker run.

### Tasks

Purpose: Compare and act on local tasks.

Structure:

1. Filter toolbar by status, owner, stage, updated time, and text search.
2. WorkQueueTable scoped to tasks.
3. Right inspector with task description, current gate, worker attempts,
   reviews, artifacts, logs, and safe actions.

### Workers

Purpose: Inspect worker teams, subloops, retries, and reviews.

Structure:

1. Worker team list with status, parent task, attempt count, review state, and
   latest result.
2. Team detail view with subtasks, assigned files, model calls, tool requests,
   local review, parent validation, and continuation history.
3. Actions for retry selected, retry all, accept, request changes, and abandon
   only when application policy allows them.

### Approvals

Purpose: Make tool and capability approvals visible and deliberate.

Structure:

1. Pending approval list grouped by capability approval and execution approval.
2. ToolDependencyGraph for selected request.
3. Request details: requester, reason, tool schema, arguments summary,
   dependency providers, expected artifacts.
4. Actions: approve, reject, request changes.
5. Historical decisions table.

### Evidence

Purpose: Browse traces, artifacts, logs, model invocations, and tool results.

Structure:

1. Filter toolbar.
2. EvidenceTimeline or dense table, switchable by view control.
3. ArtifactPreview.
4. Related work links back to run, task, worker team, approval request, and
   benchmark run.

### Benchmarks

Purpose: Show simple benchmark health and model-selection calibration.

Structure:

1. Latest benchmark summary.
2. Fixture/result table.
3. Model/effort suggestion report.
4. Token/duration/cost estimate trends.
5. Link to evidence and artifacts for each run.

### Settings

Purpose: Local-only diagnostics and configuration visibility.

Structure:

1. Storage/backend status.
2. Provider/model profiles.
3. Tool registry and plugin SDK capabilities.
4. Local server/container diagnostics.
5. Install smoke-check results.

Settings must not grow into production auth, RBAC, organization management, or
hosted billing screens. Those remain paid-product concerns.

## Implementation Slices

1. Extract the current embedded dashboard styles and scripts into maintainable
   local GUI assets while preserving the dependency-free serving path.
2. Introduce design tokens, AppShell, TopBar, SidebarNav, common buttons,
   status indicators, tables, empty/error/loading states, and icon labels.
3. Rebuild the Overview page around PipelineProgress, WorkQueueTable,
   ApprovalQueue, EvidenceTimeline, and BenchmarkPanel using existing API data.
4. Add InspectorDrawer variants for task, worker team, approval request,
   artifact, trace, and model invocation.
5. Add the Approvals page with ToolDependencyGraph and explicit
   capability-vs-execution approval language.
6. Add Evidence, Runs, Tasks, Workers, Benchmarks, and Settings pages as
   route-like views in the local dashboard.
7. Add browser smoke coverage for empty, active pipeline, blocked approval,
   evidence inspection, and action result states.
8. Add visual validation tasks after the project owner supplies real GUI
   reference images or screenshots.

## Supported Workflows

The interface should support:

1. Starting and resuming a local run.
2. Inspecting the main graph and each worker-team subgraph.
3. Comparing tasks, team tasks, attempts, blockers, reviews, and results.
4. Approving, rejecting, requesting changes, retrying, and recovering only
   actions already permitted by application policy.
5. Inspecting model calls, tool calls, execution traces, artifacts, diffs,
   token estimates, elapsed time, and accepted-change cost records.
6. Seeing which evidence is available, missing, or historical/unavailable.

## API Boundary

The local API must expose stable structured responses for status, hierarchy,
queue, gates, actions, artifacts, traces, and cost statistics. Write actions
return the resulting state, any recommendation, and the remaining gate. They
must be idempotent where a repeated browser request could otherwise duplicate
an action.

The GUI reads state through the API and sends commands through application
services. It must not contain SQL, prompt construction, policy decisions,
routing rules, or direct tool/model calls.

## Local Security Boundary

The first GUI is localhost-only and is not a public deployment boundary.
Project-scoped identifiers, repository paths, and artifacts must still be
validated by the application services. The local setup must make it explicit
that exposing the development port is not equivalent to production security.

## Verification

Current verification uses API contract tests, GUI rendering tests, restart/reload
tests, and a cross-project test proving that one project cannot inspect or
control another project's state.

Browser-level automation for normal, blocked/recovery, and review flows is
explicitly deferred. It is useful for final GUI confidence, but is not a
prerequisite for continuing local GUI/API implementation.

## Local Container

The development compose file provides a `gui` profile that runs the local API
and dashboard on `127.0.0.1:8765`. It uses the same application source and
PostgreSQL service as the development setup. It is not a remote deployment
profile and must not be exposed beyond the local machine.
