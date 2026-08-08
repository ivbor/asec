# Phase 7 Prompt Seeds

Phase 7 should start deterministic. Prompts become useful after merge-readiness, failure-report, and reconciliation proposal schemas are stable.

## Candidate Prompt Areas

| Prompt Area | Current Status | Phase 7 Use |
| --- | --- | --- |
| Engineering-lead merge review | Planned | Review merge-readiness package and recommend ready/block/escalate |
| Failure triage | Planned | Classify failure evidence and recommend retry/split/reformulate/substitute/remove/ask-human |
| Reconciliation proposal | Planned | Convert merge conflict or blocked readiness into a draft remediation proposal |

## Prompt Requirements

Any Phase 7 prompt must:

1. Reference the worker run ID and task ID.
2. Use worker result, engineering-lead review, operator decision, tool evidence, tests, and changed files.
3. Reuse Phase 7 workflow failure classes.
4. Reuse Phase 3 model error classification for invocation failures.
5. Return JSON only.
6. Propose remediation work without creating active tasks.
7. Keep Phase 8 architecture drift review out of scope.

## Initial Model-Call Test Fixtures

Recommended replay fixtures:

1. Merge-ready worker result with passing tests and accepted review.
2. Blocked merge readiness because tests are missing.
3. Blocked merge readiness because changed files exceed owned paths.
4. Failure triage for implementation error with retry recommendation.
5. Failure triage for scope too large with split recommendation.
6. Conflict reconciliation proposal from overlapping changed files.

## Live Model-Call Test Policy

Live model-call tests can be used as smoke checks after deterministic replay fixtures pass. They should not be the only close criterion.
