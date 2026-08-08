# Phase 8 Risk Register

| ID | Risk | Likelihood | Impact | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| P8-R001 | Drift review becomes vague architecture critique | Medium | Findings are not actionable | Require evidence refs, affected paths, ADR/requirement links, and proposed next action | Product |
| P8-R002 | Deterministic evidence misses semantic drift | Medium | Local checks pass while product intent degrades | Add lifecycle replay model-call tests and engineering-lead drift prompts after deterministic evidence exists | Platform |
| P8-R003 | Model-assisted review invents requirements or ADR intent | Medium | False remediation work is created | Prompt must use only provided artifacts and schema validation must reject unsupported outputs | Platform |
| P8-R004 | Drift review duplicates code audit | Medium | Review noise and conflicting recommendations | Keep code audits focused on code health; keep Phase 8 focused on architecture and lifecycle alignment | Engineering Lead |
| P8-R005 | Reviews run too often | Medium | Operator fatigue and wasted model calls | Start manual; add threshold-based trigger recommendations before automation | Product |
| P8-R006 | Reviews run too late | Medium | Expensive remediation after many changes | Trigger after multiple substantial accepted changes and after dependency/schema changes | Platform |
| P8-R007 | ADR updates bypass operator approval | Low | Architecture governance breaks | Generate proposals only; require operator approval for actual ADR changes | Product |
| P8-R008 | Numeric confidence reappears | Medium | Unmeasurable quality signals dilute review | Use discrete outcomes and evidence-backed reasons only | Platform |
| P8-R009 | Lifecycle model-call tests overfit exact wording | Medium | Correct model behavior fails tests | Assert schema, decisions, evidence refs, and required concepts instead of exact prose | Platform |
| P8-R010 | Phase 8 blocks work unnecessarily | Medium | Delivery stalls | Allow `minor_drift` and remediation proposals without blocking unless evidence shows unsafe continuation | Engineering Lead |

## Phase 8 Guardrails

1. Drift findings must cite persisted evidence.
2. Drift review must not edit code, ADRs, requirements, or sprint tasks directly.
3. Remediation proposals remain draft until operator approval.
4. Full lifecycle semantic checks use discrete outcomes, not numeric confidence.
5. Model errors reuse Phase 3 error classes.
6. Tool errors reuse Phase 4 result handling.
7. Workflow failures reuse Phase 7 failure classes unless explicitly extended with tests.
