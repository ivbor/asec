# Phase 1 Open Questions

Core Phase 1 implementation questions are resolved for the deterministic slice.

## Resolved Decisions

1. Requirements completeness is deterministic before model judgment.
2. PM interview answers update requirements only when the question maps to a known checklist field.
3. Approved requirements return to `pending` after meaningful edits.
4. Requirements history is stored in SQLite.
5. No-op updates do not create history rows.
6. Requirements approval and rejection both create approval records and history rows.

## Deferred Questions

1. Should requirements be exported to Markdown or JSON artifacts for human review?
   - Proposed default: add export after Phase 2 architecture artifacts define their input package.

2. Should semantic completeness checks use a model?
   - Proposed default: defer until deterministic checks and replay model-call tests are stable.

3. How much human approval context should be required?
   - Proposed default: keep current actor/reason/metadata records until architecture and sprint approvals need richer review packages.

4. Should arbitrary PM answers ever auto-update requirements?
   - Proposed default: no. Unknown questions should remain interview records until manually mapped.

5. Should requirement fields support deletion/replacement, not only append-style updates?
   - Proposed default: add explicit edit operations only when real operator workflows need them.
