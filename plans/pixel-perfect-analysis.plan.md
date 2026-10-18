---
name: pixel-perfect-analysis
overview: Generic analysis phase for any route and any viewport. Compare Figma, browser, diff, overlay, and metrics; identify largest mismatches; classify root causes; map responsible files, components, and Tailwind classes. Produce findings that fill the iteration template. Do not edit product code in this phase.
todos:
  - id: collect-inputs
    content: Confirm route, Figma refs, browser/diff/overlay/metrics exist for all supported viewports
    status: pending
  - id: inspect-figma
    content: Record measured Figma structure, spacing, typography, visibility, and layout mode per viewport
    status: pending
  - id: inspect-artifacts
    content: Compare Figma + browser + diff + overlay + metrics together; note height and meanDelta
    status: pending
  - id: triage-mismatches
    content: Rank mismatches by cascade impact; separate layout from content noise
    status: pending
  - id: classify-owners
    content: Map each major mismatch to root-cause category, file, component, and class stack
    status: pending
  - id: handoff
    content: Hand findings into pixel-perfect-iteration-template.plan.md; do not implement yet
    status: pending
isProject: false
---

# Pixel-perfect analysis (any route, any viewport)

## Goal

Produce a measured, classified diagnosis before any code change.

## Required inputs (developer-provided)

Do not proceed if any input is missing for a viewport you intend to treat as validated.

| Input | Purpose |
|-------|---------|
| Page route | Implementation and registry lookup |
| Figma reference (node and/or fixture image) per viewport | Source of truth |
| Browser screenshot per viewport | Current output |
| Diff image per viewport | Where pixels disagree |
| Overlay image per viewport | Alignment / ghosting |
| `metrics.json` per viewport | Magnitude (meanDelta, actual vs reference size) |

Supported viewports to consider together: **375**, **768**, **1200**, **1920**.

## Analysis methodology

### 1. Establish baseline metrics

For each available viewport, record from `metrics.json`:

- meanDelta (or equivalent)
- actual width/height
- reference width/height
- height delta (`actual − reference`)
- compared region size

Treat large **page height** mismatch as a first-class finding: when heights differ, diffs often compare only the overlapping top region and lower red can be cascade (“ghost”) rather than a local bug.

### 2. Inspect Figma as source of truth

When design inspection is available, record measured values (do not guess):

- section order and presence
- layout mode (stack vs row, wrap, visibility)
- container widths, max-widths, insets
- vertical rhythm (gap, padding, margin between siblings)
- local box sizes (media, controls, cards)
- typography (size, line-height, weight, tracking)
- which viewports share structure vs diverge

Note sibling gaps in parent auto-layout frames — missing external gaps between major blocks are a common height and cascade cause.

### 3. Compare all five artifacts together

| Artifact | Use for |
|----------|---------|
| Figma reference | Intended structure and measured targets |
| Browser screenshot | What the implementation actually renders |
| Diff | Location and intensity of mismatch |
| Overlay | Direction of shift (high/low, left/right) |
| Metrics | Whether the problem is large enough to prioritize |

Never diagnose from a single artifact.

### 4. Triage order (largest impact first)

1. Page-level geometry (total height/width)
2. Missing, extra, or reordered sections
3. Wrong layout mode or visibility at the target viewport
4. Container / column geometry (width, max-width, overflow, inset)
5. Vertical rhythm (gaps, padding, alignment that shifts blocks)
6. Local component details (media box, variant, icon placement)
7. Typography inside an otherwise correct box
8. Noise (font AA, animation frames, media content Figma cannot match)

Ignore unavoidable content noise only after structure and layout are aligned.

### 5. How differences were identified (procedure)

For the **target** viewport:

1. List the hottest bands/regions from diff intensity or regional mean delta.
2. For each hot band, open Figma and browser screenshots at the same vertical range.
3. Measure landmarks (block top Y, gap between siblings, box width/height).
4. Write a short table: landmark | Figma | browser | delta.
5. Decide: layout-fixable vs content noise vs cascade from an earlier height error.

Repeat a lighter check on the other three viewports to know what must stay stable.

### 6. How root causes are found

For each major mismatch:

1. Map the visible region to the route’s implementation tree (page shell → section → child).
2. Read the current Tailwind class stack and responsive prefixes.
3. Ask: is the wrong value on a **shared** class or a **missing/wrong** breakpoint override?
4. Assign a root-cause category:

- missing sections
- incorrect structure
- wrong responsive rendering
- container issues
- width/height problems
- spacing problems
- flex/grid issues
- alignment problems
- image sizing problems
- component variant problems
- typography issues

5. Separate **layout problems** (cascade) from **component problems** (localized). Do not “fix” layout by restyling an unrelated child, and do not refactor a component when only page placement is wrong.

### 7. Ownership map (required output)

For each accepted mismatch, fill:

| Field | Content |
|-------|---------|
| What is wrong | Measured delta |
| Why | Implementation cause |
| Category | From list above |
| File(s) | Paths expected to change |
| Component(s) | Names, or “placement only” |
| Tailwind lever | Exact class(es) / prefix(es) under suspicion |
| Target viewport | 375 / 768 / 1200 / 1920 |
| Safety note | How other viewports stay unchanged |

### 8. Breakpoint isolation checklist (analysis-time)

Before proposing a shared-class edit, confirm:

- Which viewports currently look correct for this surface?
- Can the fix be expressed as `md:` / `lg:` / `xl:` / `max-md:` only?
- If a mid band needs fluid sizes, which exact values must be **re-applied** at the larger band?

### 9. Handoff

Do **not** implement in this phase.

Copy findings into [pixel-perfect-iteration-template.plan.md](pixel-perfect-iteration-template.plan.md). Mark optional micro-adjustments as **gated**. Then follow [pixel-perfect-implementation.plan.md](pixel-perfect-implementation.plan.md) only after the filled plan is approved.
