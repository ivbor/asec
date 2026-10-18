# GUI UX Sketch Track

This folder is the visual planning area for the local single-user control
plane. It exists because the dashboard should not be implemented as a set of
data buckets; it should help the operator understand one piece of work from
intake to done, and intervene only when the system needs a human decision.

## Documents

1. `ux-flow.md`: user jobs, end-to-end flow, and decision points.
2. `theme-and-style.md`: suggested theme, visual language, component tone, and
   reasoning.
3. `control-plane-wireframe.md`: low-fidelity page sketch and layout model.
4. `states/`: state-specific sketches for empty, running, blocked, review,
   validation repair, and done flows.

## Design Principle

The primary experience is not navigation. It is task tracking:

```text
intake -> PM -> architecture -> planning -> dispatch -> worker teams
  -> review -> validation -> repair or done
```

The GUI should answer three questions quickly:

1. Where is my work right now?
2. What happened recently?
3. Do I need to decide anything?

Everything else is supporting detail.

