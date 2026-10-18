# Validation Repair State Sketch

## User Question

"What failed validation, what evidence proves it, and how do we repair it?"

## Layout

```text
Current Run: validation failed
Current stage: Repair

Pipeline
Validation failed -> Repair active

Work Tree
task: improve GUI page
  validation
    browser smoke failed
    mobile overlap found
    heatmap region: pipeline header
  repair candidate
    adjust responsive layout
    rerun browser_automation

Needs Your Decision
Repair recommendation: retry worker team with visual evidence
[Approve Repair] [Reject] [Open Evidence]

Evidence
screenshot / heatmap / overlap report / failed assertion / logs
```

## Required Actions

1. Approve repair loop.
2. Reject repair recommendation.
3. Inspect visual evidence.
4. Rerun validation after repair.

## Style Notes

Validation repair needs visual evidence first. Screenshots, heatmaps, and
region summaries should appear before raw logs when the failure is visual.

