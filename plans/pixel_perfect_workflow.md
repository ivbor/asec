# Pixel Perfect Workflow

## Purpose

Figma is the source of truth for visual layout and presentation.

The goal of pixel-perfect work is to make the browser output match the Figma frames as closely as possible. This is a matching task, not a redesign.

Do not:

- invent new layouts or visual directions
- refactor unrelated code
- change copy, translations, or business logic
- introduce new components, tokens, or primitives unless they are required to match Figma and no existing primitive can express the design

Prefer the smallest change that closes a measured visual gap.

## Required Inputs

Before changing code, collect all of the following:

- **Page route** — the URL path under test
- **Figma nodes** — frame/node references for every supported breakpoint
- **Browser screenshots** — current captures for every supported breakpoint
- **Diff images** — pixel-diff output highlighting mismatched regions
- **Overlay images** — Figma-over-browser (or equivalent) alignment views
- **Metrics JSON** — measured sizes and delta scores per breakpoint

If any input is missing for a breakpoint, do not treat that breakpoint as validated.

The developer (or test suite) provides these artifacts. The workflow consumes them; it does not guess missing references.

## Figma Analysis

When Figma MCP (or equivalent design inspection) is available, inspect the target frames before proposing changes.

Inspect:

- layout structure
- component hierarchy
- dimensions
- spacing
- typography
- colors
- images
- variants
- auto-layout
- constraints
- responsive behavior
- visibility rules

Record measured values from Figma. Do not guess sizes, gaps, or breakpoints when Figma data exists.

When comparing breakpoints, note which frames share structure and which diverge (for example stacked vs side-by-side, different visibility, different padding).

## Current Implementation Analysis

Before any edit, inspect the existing implementation for the page and its sections.

Inspect:

- existing components used by the page
- existing Tailwind classes and responsive prefixes
- existing UI primitives
- current responsive behavior across breakpoints
- prior pixel-perfect adjustments already present on the same surfaces

Map each visible region in the browser to the component and class stack that produces it.

Do not modify code until the root cause of the mismatch is identified and classified.

## Difference Analysis

Compare these artifacts together, not in isolation:

1. Figma reference
2. Browser screenshot
3. Diff image
4. Overlay image
5. Metrics JSON

Use metrics for magnitude (height/width mismatch, mean delta, compared region size). Use diff and overlay for location. Use Figma and browser screenshots for structural interpretation.

Triage differences from largest impact to smallest:

1. **Page-level geometry** — total height/width mismatch that shifts every lower region
2. **Missing, extra, or reordered sections**
3. **Wrong layout mode** — stacked vs row, wrong visibility at a breakpoint
4. **Container and column geometry** — widths, max-widths, overflow, inset
5. **Vertical rhythm** — gaps, padding, alignment that shifts blocks
6. **Local component details** — image crop/size, variant, icon placement
7. **Typography** — size, line-height, tracking within an otherwise correct box
8. **Noise** — font anti-aliasing, animation frames, media content that Figma cannot match exactly

Ignore unavoidable content noise only after layout and structure are aligned. Do not treat content noise as a reason to skip measurable layout fixes.

Diff tools typically compare the overlapping top region when heights differ. Fix page/section height and top-of-page structure before chasing lower-section “ghost” diffs caused by vertical cascade.

## Root Cause Classification

Assign each major mismatch to one or more categories:

- **Missing sections** — Figma shows content the page does not render
- **Incorrect structure** — wrong tree order, wrong wrappers, wrong nesting
- **Wrong responsive rendering** — desktop/tablet/mobile structure gated at the wrong breakpoint
- **Container issues** — page shell, section shells, max-width, horizontal inset
- **Width/height problems** — fixed sizes that overflow, underfill, or disagree with Figma
- **Spacing problems** — padding, margin, gap mismatches
- **Flex/grid issues** — direction, wrap, grow/shrink, stretch, justify/align
- **Alignment problems** — items not pinned, centered, or edged as in Figma
- **Image sizing problems** — wrong box, object-fit, aspect, or position
- **Component variant problems** — wrong primitive variant or wrong visibility of a variant
- **Typography issues** — type scale, line-height, weight, or tracking inside a correct layout box

Separate **layout problems** (structure, containers, flex/grid, section geometry) from **component problems** (primitive variants, local image boxes, typography tokens/overrides).

Layout problems produce cascading diffs. Component problems are usually localized. Do not “fix” a layout bug by restyling a child component, and do not refactor a component when only its placement on the page is wrong.

## Fix Priority

Apply fixes in this order:

1. **Structure** — sections present, order, visibility, primary layout mode per breakpoint
2. **Layout** — containers, widths/heights, flex/grid, spacing, alignment
3. **Components** — variants, images, local interactive chrome
4. **Typography** — type size and line-height within already-correct boxes

Large layout issues must be fixed first because they shift every region below them. Typography and micro-spacing work done before structure/layout is wasted and can hide the real cause.

Prefer correcting the root cause in the component or shell that owns the mismatch. Use surrounding page spacing only when a remaining offset is still measurable after the owning surface is corrected, and only when metrics show a net improvement.

## Planning Phase

Do not start implementation until an approved plan exists for the change set.

Use this universal plan format:

### Plan name

Short label for the iteration (page-agnostic wording is fine).

### Overview

One or two sentences: target breakpoint, primary mismatch, intended approach.

### Affected files

List files expected to change.

### Affected components

List components/primitives expected to change (or explicitly “placement only”).

### Root cause analysis

For each major mismatch:

- what is wrong (measured)
- why it happens in the current implementation
- which root-cause category applies

### Exact expected changes

Concrete class/structure edits per file. Prefer breakpoint-scoped Tailwind overrides. Mark optional steps as **gated**: keep only if metrics improve.

### Breakpoint safety

State how each change is isolated:

- which classes are shared vs responsive overrides
- which breakpoints must remain unchanged
- how previously correct sizes at other breakpoints are preserved

### Validation steps

Commands and acceptance checks for all supported breakpoints.

The plan must make these four points explicit for every non-trivial change:

- **what** is wrong
- **why** it happens
- **what** should change
- **why** the change is safe for other breakpoints

Do not expand scope mid-implementation. If new mismatches appear after the planned fixes, stop and write a new plan for the next iteration.

## Responsive Strategy

All supported breakpoints must be considered together on every change:

| Viewport | Role | Typical Tailwind band |
|----------|------|------------------------|
| 375px | mobile | base classes; `max-md:` overrides when needed |
| 768px | tablet | `md:` classes |
| 1200px | desktop | `lg:` classes |
| 1920px | large desktop | `xl:` classes |

Rules:

- **Isolate fixes by breakpoint.** Prefer `md:`, `lg:`, and `xl:` overrides over editing shared base classes.
- **Avoid changing shared classes** when only one breakpoint is wrong.
- **Do not break previously correct sizes.** If a larger breakpoint already matches Figma with fixed dimensions, re-apply those values at that breakpoint when introducing fluid mid-band behavior.
- **Match Figma’s layout mode at the viewport under test.** If Figma shows desktop structure at a mid-desktop width, enable that structure at the corresponding Tailwind band with widths that fit the viewport; keep exact large-desktop geometry at the large-desktop band.
- **Do not “fix” one breakpoint by moving a shared gate** in a way that regresses another.

A pixel-perfect change is accepted only when:

- the target breakpoint improves, and
- the other breakpoints do not regress

## Implementation Rules

After plan approval:

- follow the plan exactly
- do not invent a parallel solution
- do not redesign
- do not refactor unrelated code
- do not change text
- do not change translations
- do not change business logic
- preserve existing components and primitives
- prefer scoped className overrides over changing shared design tokens
- gate risky micro-adjustments: apply, measure, keep only if the target improves and others stay stable
- after each meaningful step, validate before stacking more changes

If a step requires changing page-level spacing to compensate for a component fix, validate the component fix first, then adjust page spacing only if total alignment still fails metrics.

## Validation Workflow

Run:

```bash
npm run test:browser:pages
```

For every iteration, check artifacts and metrics for:

- the target breakpoint
- 375px
- 768px
- 1200px
- 1920px

Review at least:

- mean delta (or equivalent score) vs previous run
- actual vs reference sizes (especially height)
- diff and overlay images for the target frame
- diff/overlay or metrics for the non-target frames to confirm stability

A change set is complete only after regression checking across all supported breakpoints.

When the page is expected to meet the configured threshold, finish with strict mode as documented in `docs/TESTING.md`.

Ignore font anti-aliasing and unavoidable media/animation content differences only after structure and layout deltas are minimized.

## Regression Protection

If a fix improves one breakpoint but breaks another:

1. revert the change
2. replace it with a more specific breakpoint override
3. run validation again

Do not leave a net regression in place because the target breakpoint improved.

If an optional/gated step does not improve the target metric, revert it even if it “looks closer” subjectively.

If total page height drifts after a local fix, treat that as a regression signal for lower sections and either restore height neutrality or plan an explicit follow-up—do not ignore cascade.

## Final Checklist

Before marking the work complete, verify:

- Figma match improved on the target breakpoint (metrics and visual artifacts)
- all supported breakpoints checked: 375, 768, 1200, 1920
- no regressions on non-target breakpoints
- no unrelated file or logic changes
- no new components unless required and justified in the plan
- no broken responsive behavior (wrong layout mode, overflow, collapsed/hidden required UI)
- plan scope was respected; remaining gaps are either out of scope (documented content noise) or scheduled as a new iteration
