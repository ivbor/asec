# Phase 8 Gap Analysis

This document tracks missing pieces before Phase 8 implementation.

Status: deferred into V2. See `docs/v2/roadmap.md`.

## Existing Baseline

| Area | Current State | Phase 8 Need |
| --- | --- | --- |
| Requirements | Phase 1 stores structured requirements and approval state | Compare accepted implementation behavior against approved product intent |
| Architecture | Phase 2 stores architecture packages, ADRs, risks, and team boundaries | Check accepted changes against architecture decisions and boundaries |
| Sprint planning | Phase 3 stores sprint plans, tasks, capabilities, and model invocation records | Detect requirement-to-task and architecture-to-task semantic drift across the full lifecycle |
| Tool evidence | Phase 4 stores tool requests/results and error classes | Use command and test evidence during drift review |
| Code intelligence | Phase 5 stores repo maps, symbols, context bundles, and ranking | Detect dependency, module, ownership, and schema change signals |
| Worker review | Phase 6 stores worker runs, result packages, engineering-lead reviews, code audits, and follow-up proposals | Use accumulated accepted work and audit findings as drift evidence |
| Merge quality | Phase 7 stores merge-readiness checks, failure reports, reconciliation proposals, and post-merge validation | Use recurring failures, conflicts, and post-merge outcomes as drift evidence |

## Missing Technical Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| No drift review record | Drift checks cannot be audited or resumed | Add `drift_reviews` storage with project, trigger, scope, evidence refs, outcome, findings, and proposal refs |
| No trigger policy | Reviews may run too often or too late | Start with manual trigger plus threshold after multiple substantial accepted changes |
| No deterministic evidence collector | Model review would depend on ad hoc context | Collect changed files, dependency changes, schema changes, boundary pressure, recurring failures, and linked ADR/requirement refs before LLM review |
| No ADR alignment helper | Architecture drift remains vague | Add deterministic checks for changed paths, affected ADR refs, new dependencies, and boundary mismatches |
| No lifecycle semantic drift model-call tests | Requirement-to-implementation meaning can degrade while local tests pass | Add replay fixtures that traverse requirements, architecture, sprint plan, worker result, review, and merge outcome |
| No drift remediation proposal helper | Findings would not become actionable | Generate draft follow-up proposals for operator review using Phase 6 follow-up patterns |
| No Phase 8 CLI surface | Operator cannot inspect or trigger drift reviews | Add create/show/list and propose-remediation commands |
| No drift prompt/model-call test coverage | Model-assisted review would be unverified | Add engineering-lead drift review prompt section, static/replay/live model-call tests, and deterministic scoring |

## Missing Prompt/Model-Call Test Infrastructure

Prompts may be introduced for:

1. Engineering-lead architecture drift review.
2. ADR update recommendation.
3. Requirements review escalation.
4. Remediation proposal refinement.

Each model-assisted prompt must have deterministic fixtures, replay tests, optional live CLI support, model invocation storage, and model error classification.

## Build Readiness

Phase 8 drift work has enough persisted lifecycle evidence to begin, but it should not be the next implementation focus. V2 should first implement faster worker subloops so drift review observes realistic accumulated work instead of tiny top-level task churn.
