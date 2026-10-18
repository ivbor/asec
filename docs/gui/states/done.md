# Done State Sketch

## User Question

"What was completed, what changed, and where is the evidence?"

## Layout

```text
Current Run: done
Final status: accepted

Pipeline
all stages complete

Summary
completed tasks
accepted worker runs
validation result
artifacts
token/time summary

Work Tree
collapsed hierarchy with accepted/rejected/retried attempts

Evidence
final diff / tests / logs / model calls / tool calls / benchmark record

Actions
[Export Summary] [Open Artifacts] [Start Follow-Up]
```

## Required Actions

1. Inspect final artifacts.
2. Inspect final diff.
3. Export summary.
4. Start a follow-up task.

## Style Notes

Done state should be compact and auditable. It should preserve the chain of
evidence but collapse noisy intermediate details by default.

