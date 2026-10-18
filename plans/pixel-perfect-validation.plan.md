---
name: pixel-perfect-validation
overview: Generic validation and regression-protection plan for any route and viewport. Requires pixel test runs, four-viewport metric comparison, and revert rules when a fix helps the target but harms another breakpoint.
todos:
  - id: record-baseline
    content: Snapshot meanDelta and heights for 375/768/1200/1920 before the change set
    status: pending
  - id: run-pixel-test
    content: Run node --test test/pixel-pages-browser.test.mjs after each meaningful step
    status: pending
  - id: compare-all-bps
    content: Confirm target improved and non-targets did not regress
    status: pending
  - id: review-artifacts
    content: Inspect target diff/overlay; spot-check non-target metrics
    status: pending
  - id: revert-on-regression
    content: On regression, revert and replace with a more specific breakpoint override
    status: pending
isProject: false
---

# Pixel-perfect validation (any route, any viewport)

## Goal

Accept a change set only when the **target** viewport improves and **all other** supported viewports stay stable.

Supported viewports: **375**, **768**, **1200**, **1920**.

## Required command

After each meaningful step (and at the end of the iteration):

```bash
node --test test/pixel-pages-browser.test.mjs
```

If the project’s npm script builds first (`npm run test:browser:pages`), use that when a fresh production build is required. If lint/build gates fail for unrelated pre-existing reasons, use the repo’s established equivalent that still produces pixel artifacts (for example a webpack production build followed by the same `node --test` command) — but still treat the four-viewport metric comparison as mandatory.

## What to record every run

From each viewport’s `metrics.json` (and related artifacts under the pixel test output directory):

| Field | Why |
|-------|-----|
| meanDelta | Primary match score |
| actualSize.height / referenceSize.height | Cascade / page geometry |
| ΔH | Height drift signal |
| comparedSize | What the diff actually covered |
| diff + overlay paths | Location of remaining mismatch |

## Acceptance criteria

A step or iteration is **accepted** only if:

1. **Target viewport improved** — meanDelta decreased, and/or the planned height/cascade issue was corrected as specified.
2. **Other viewports did not regress** — meanDelta did not worsen beyond the agreed noise tolerance (default: no regression; small ± noise only when explicitly justified).
3. **Artifacts reviewed** — target diff/overlay show the intended region improved; non-target metrics checked for stability.
4. **Scope respected** — no unrelated files, no copy/business-logic changes.

A change set is **complete** only after regression checking across all four viewports.

## Validation loop (per step)

```text
apply step
  → run node --test test/pixel-pages-browser.test.mjs
  → compare metrics vs baseline (all four viewports)
  → if target worse OR any other viewport regresses → REVERT
  → if gated step did not help target → REVERT even if subjective look improved
  → if OK → update baseline → next step
```

## How regressions are prevented

### 1. Baseline before edits

Never rely on memory. Write the four-viewport baseline table into the filled iteration plan before changing code.

### 2. Isolate then measure

Prefer breakpoint-scoped overrides so non-target bands are mechanically untouched. Still **measure** all four — shared files can surprise you.

### 3. Revert protocol

If a fix improves the target but breaks another viewport:

1. Revert the change.
2. Replace it with a more specific breakpoint override (or restore larger-band values explicitly).
3. Run validation again.
4. Do not leave a net regression because the target improved.

### 4. Height drift = cascade signal

If total page height drifts after a local fix:

- Treat lower-section red as potentially cascading.
- Restore height neutrality, or plan an explicit follow-up for the missing/extra rhythm.
- Do not chase lower “ghost” diffs until top geometry is stable.

### 5. Gated micro-adjustments

Optional steps must earn their keep with metrics. Subjective “looks closer” is not enough.

### 6. Content noise last

Only after structure/layout deltas are minimized, ignore:

- font anti-aliasing
- animation capture frames
- media/content that Figma fixtures cannot match exactly

Document ignored noise in the iteration plan’s out-of-scope section.

## Strict mode (when ready)

When the route is expected to meet the configured mean-delta threshold, finish with the project’s strict pixel mode as documented in testing docs (for example `PIXEL_PAGES_STRICT=1` with the browser pages test). Do not enable strict mode to “force” a pass while layout mismatches remain.

## Final checklist

- [ ] `node --test test/pixel-pages-browser.test.mjs` run for this iteration
- [ ] Target viewport improved vs baseline
- [ ] 375, 768, 1200, and 1920 checked
- [ ] No non-target regressions left in place
- [ ] Diff/overlay reviewed for the target
- [ ] Remaining gaps documented as noise or scheduled as a new iteration
- [ ] Plan scope was respected
