# Running State Sketch

## User Question

"Where is the work right now, and what is happening?"

## Layout

```text
Current Run: active
Status: Running
Current stage: Worker Teams
Last event: worker team frontend-validation started attempt 2

Pipeline
Intake done / PM done / Architecture done / Planning done / Dispatch done
Workers running / Review waiting / Validation idle / Done idle

Work Tree
top task
  sprint plan
    task: build GUI pipeline progress
      worker team: frontend-validation
        attempt 1 failed validation
        attempt 2 running

Needs Your Decision
No decision needed

Evidence
latest model call / latest tool result / latest trace
```

## Required Actions

1. Refresh.
2. Run one tick.
3. Select a worker team.
4. Inspect latest evidence.

## Style Notes

Running state should emphasize motion through timestamps and current-stage
highlighting. It does not need animation for the first pass.

