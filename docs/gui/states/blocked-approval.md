# Blocked Approval State Sketch

## User Question

"What is blocked, why is it blocked, and what exactly happens if I approve?"

## Layout

```text
Current Run: needs approval
Current stage: Tool Execution
Blocker: browser_automation requires approval

Pipeline
Workers blocked

Work Tree
top task
  worker team: frontend-validation
    tool request: frontend_plan accepted
    tool request: visual_analysis accepted
    tool request: browser_automation waiting for approval

Needs Your Decision
Request: run browser_automation
Reason: verify GUI viewport, nonblank render, overlaps, heatmap
Dependencies:
  local_server: available through local process
  browser_runtime: available
Produces:
  screenshots, DOM report, pixel metrics, heatmap regions
[Approve] [Reject] [Request Changes]

Evidence
previous plan and visual analysis result
```

## Required Actions

1. Approve tool execution.
2. Reject tool execution.
3. Request changes.
4. Inspect dependency graph.
5. Inspect request arguments.

## Style Notes

Blocked state should use the blocked color sparingly: current pipeline stage,
decision header, and status indicator. The detailed content should stay neutral
so approval arguments remain readable.

