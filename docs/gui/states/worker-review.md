# Worker Review State Sketch

## User Question

"Did the worker produce acceptable work, and what are my safe choices?"

## Layout

```text
Current Run: needs review
Current stage: Review

Pipeline
Review needs decision

Work Tree
task: implement GUI navigation
  worker team: dashboard
    attempt 1
      changed dashboard.py
      changed test_gui.py
      tests passed
      evidence attached

Needs Your Decision
Worker review recommendation: accept
Summary: navigation duplicates removed; sidebar controls panels
Evidence: test output, JS parse check, served HTML check
[Accept] [Retry Selected] [Retry All] [Request Changes]

Evidence
diff / tests / traces / model calls / tool calls
```

## Required Actions

1. Accept.
2. Retry selected subtasks.
3. Retry all.
4. Request changes.
5. Inspect diff and tests.

## Style Notes

Review state should make the recommendation visible but not overpower the
operator's decision. Actions should be grouped by safety and consequence.

