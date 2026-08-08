# Phase 8 Prompt Seeds

Phase 8 should begin deterministic. Prompts become useful after drift review records, evidence bundles, and remediation proposal schemas are stable.

## Candidate Prompt Areas

| Prompt Area | Current Status | Phase 8 Use |
| --- | --- | --- |
| Engineering-lead prompt | Exists for architecture, worker review, code audit, follow-up, merge-readiness, and failure triage | Add drift review output contract and review bar |
| Software architect prompt | Exists for architecture packages | May be used later for ADR update proposals after engineering-lead drift review |
| PM prompt | Exists for requirements review | May be used later when drift review recommends requirements review |

## Drift Review Prompt Requirements

Any Phase 8 prompt must:

1. Return JSON only.
2. Use only provided artifacts.
3. Preserve evidence references.
4. Use discrete outcomes: `no_drift`, `minor_drift`, `needs_remediation`, `needs_adr_update`, `needs_requirements_review`, or `blocked`.
5. Distinguish code-health findings from architecture or product drift.
6. Produce draft remediation proposals only.
7. Reuse Phase 3 model error classes and Phase 7 workflow failure classes.
8. Avoid numeric confidence.

## Initial Model-Call Test Scenarios

1. No drift after accepted worker results match requirements, ADRs, owned paths, and post-merge validation.
2. New dependency added without ADR coverage.
3. Worker results repeatedly touch files outside team boundaries with waivers.
4. Schema changes appear without architecture or migration ADR references.
5. Sprint tasks satisfy local tests but no longer preserve the requirement acceptance criteria.
6. Legitimate architecture change requires ADR update rather than remediation.
7. Requirements pressure requires PM review rather than engineering-only fix.

## Live Model-Call Test Policy

1. Static and replay model-call tests are required for closure.
2. Opt-in live model-call tests should be added when the prompt is stable.
3. Live model-call tests should pass when the model makes an appropriate refusal or escalation.
4. Live model-call tests should not depend on exact prose.
