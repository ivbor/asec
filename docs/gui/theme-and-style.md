# Theme And Style Direction

## Visual Goal

The GUI should feel like a local operations console for serious engineering
work. It should be calm, information-dense, and easy to scan. It should avoid
looking like a marketing dashboard, a generic admin template, or a colorful
analytics demo.

The strongest visual signal should be work progression: the current run,
pipeline stage, work hierarchy, decisions, and evidence.

## Reasoning

ASEC is supervising software work. The operator needs confidence, not delight
for its own sake. The GUI should reduce cognitive load when the system is
busy, blocked, or asking for permission.

This leads to a restrained design:

1. Neutral surfaces make logs, diffs, status, and artifacts readable.
2. A small number of semantic colors make state changes visible.
3. Dense tables and timelines fit repeated operational use better than large
   decorative cards.
4. A stable shell helps the operator build spatial memory.
5. Evidence stays attached to the selected work item so the operator does not
   need to hunt through global logs.

## Suggested Theme

Use a light neutral operations theme with dark code/log surfaces.

| Role | Token | Value | Reason |
| --- | --- | --- | --- |
| App background | `--color-bg` | `#F6F8FB` | Soft neutral page color that separates surfaces without glare. |
| Surface | `--color-surface` | `#FFFFFF` | Maximum readability for tables, forms, and inspectors. |
| Muted surface | `--color-surface-muted` | `#EEF2F6` | Table headers, toolbars, and secondary regions. |
| Border | `--color-border` | `#D6DEE8` | Visible structure without heavy framing. |
| Strong border | `--color-border-strong` | `#9AA8B8` | Focus, selected items, and active controls. |
| Primary text | `--color-text` | `#172033` | High contrast, less harsh than pure black. |
| Muted text | `--color-text-muted` | `#5E6B80` | Metadata and secondary labels. |
| Accent | `--color-accent` | `#2563EB` | Current selection, links, active navigation. |
| Safe action | `--color-action` | `#0F766E` | Run, resume, approve safe operations. |
| Success | `--color-success` | `#16803C` | Accepted, complete, passed. |
| Warning | `--color-warning` | `#B7791F` | Needs review, retryable, stale. |
| Danger | `--color-danger` | `#C2410C` | Failed, rejected, destructive confirmation. |
| Blocked | `--color-blocked` | `#6D28D9` | Human approval or blocked gate. |
| Info | `--color-info` | `#0369A1` | Running, queued, informational events. |
| Code background | `--color-code-bg` | `#101828` | Logs, transcripts, command output. |
| Code text | `--color-code-text` | `#E5E7EB` | Readable text on code surfaces. |

Do not let blue, teal, or purple dominate the whole interface. They are state
and action colors, not page decoration.

## Typography

Use a system-first sans stack:

```css
font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont,
  "Segoe UI", sans-serif;
```

Use monospace only for machine-like content:

```css
font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono",
  monospace;
```

Type scale:

| Token | Size / Line height | Use |
| --- | --- | --- |
| `--font-xs` | `12px / 16px` | Metadata, timestamps, compact labels. |
| `--font-sm` | `13px / 18px` | Tables, sidebar, dense controls. |
| `--font-md` | `14px / 20px` | Default body and forms. |
| `--font-lg` | `16px / 24px` | Panel titles and important values. |
| `--font-xl` | `20px / 28px` | Screen title only. |

Reasoning: the dashboard is an operations tool. Large display type would waste
space and make the interface feel less useful during real work.

## Icon Style

Use Lucide icon semantics when a bundled frontend exists. Until then, use a
small inline SVG symbol set with the same names.

Required icon semantics:

| Icon | Use |
| --- | --- |
| `Activity` | Current work and pipeline. |
| `GitBranch` | Graph and dependency structure. |
| `Play` | Run tick, start, resume. |
| `PauseCircle` | Paused or waiting. |
| `CheckCircle` | Accepted, passed, complete. |
| `XCircle` | Failed or rejected. |
| `AlertTriangle` | Needs attention. |
| `Clock` | Queued, running, stale. |
| `FileText` | Evidence, traces, artifacts. |
| `Terminal` | Logs and command output. |
| `Bot` | Model calls and workers. |
| `Wrench` | Tools and plugin SDK. |
| `ShieldCheck` | Approvals, policy, allowlist. |
| `Gauge` | Benchmarks and model effort reports. |
| `Image` | Screenshots, visual diffs, heatmaps. |
| `Search` | Search. |
| `Filter` | Filters. |
| `ChevronRight` | Drill in. |
| `ChevronDown` | Expand/collapse. |

Reasoning: icons should reinforce familiar operational concepts. Avoid novel
or decorative symbols because the interface is already concept-heavy.

## Layout Rules

Use an 8px spacing scale.

Desktop layout:

```text
left nav: 232px
main content: flexible
right decisions/inspector: 360px
top bar: 56px minimum
pipeline stage: 160px x 64px minimum
table row: 40px minimum
log viewer: 320px minimum height
```

Responsive behavior:

1. Desktop: left navigation, work area, and decision/inspector panel can be
   visible together.
2. Tablet: left navigation collapses; decision/inspector panel becomes a
   drawer.
3. Mobile: single-column views with horizontally scrollable pipeline and
   tables where needed.

## Component Tone

Use:

1. Timelines for pipeline progress.
2. Trees for generated work hierarchy.
3. Tables for sortable lists.
4. Drawers for selected evidence or details.
5. Split panels for work plus decisions.
6. Modals only for confirmation of risky actions.

Avoid:

1. Nested cards.
2. Decorative hero sections.
3. Gradient backgrounds.
4. Large promotional headings.
5. A dashboard tab for every internal subsystem.
6. Status color without status text and icon.

## State Language

State labels should be boring and exact:

1. `Idle`
2. `Running`
3. `Waiting`
4. `Needs Approval`
5. `Needs Review`
6. `Blocked`
7. `Retrying`
8. `Validating`
9. `Repairing`
10. `Failed`
11. `Done`

Each state should show:

1. A status icon.
2. A text label.
3. A short reason.
4. Latest timestamp.
5. Next safe action, if any.

