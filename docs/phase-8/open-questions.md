# Phase 8 Open Questions

These questions should be resolved while implementing architecture drift review.

## Questions

1. What counts as a substantial change for automatic drift review?
   - Proposed default: accepted worker result count, changed-file count, dependency/schema changes, recurring failure reports, or operator-triggered review.

2. Should drift review run automatically or only by CLI/operator request?
   - Proposed default: support manual CLI first, then add deterministic trigger recommendations without background scheduling.

3. Should Phase 8 store snapshots of architecture and requirements?
   - Proposed default: store references and compact evidence summaries, not duplicate full source artifacts.

4. Should a drift review be allowed to recommend ADR changes?
   - Proposed default: yes, but only as `needs_adr_update` with draft operator-visible proposal; it must not edit or approve ADRs.

5. Should a drift review be allowed to recommend requirements review?
   - Proposed default: yes, when accepted implementation pressure suggests the approved requirements are obsolete or contradictory.

6. Should drift review create active tasks?
   - Decision: no. It creates draft remediation proposals only.

7. Should drift review block new worker runs?
   - Proposed default: only when outcome is `blocked` and operator attention is required.

8. Should Phase 8 introduce new workflow failure classes?
   - Proposed default: avoid new classes initially; reuse Phase 7 classes such as `architecture_conflict`, `dependency_blocked`, `ownership_violation`, and `operator_escalation`.

9. How should semantic drift be evaluated without numeric confidence?
   - Proposed default: use discrete outcomes, required evidence references, and deterministic scenario checks instead of scores.

10. Should live model acceptance be required to close Phase 8?
    - Proposed default: deterministic and replay tests are required; opt-in live tests should be run before closure when Codex CLI config is available.
