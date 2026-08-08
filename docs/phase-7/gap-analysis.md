# Phase 7 Gap Analysis

This document tracks missing pieces before Phase 7 implementation.

## Existing Baseline

| Area | Current State | Phase 7 Need |
| --- | --- | --- |
| Worker runs | Phase 6 records worker attempts and result artifacts | Evaluate merge readiness for reviewed worker results |
| Reviews | Engineering lead can review worker outputs and code audits | Extend review evidence into merge/no-merge recommendation checks |
| Operator decisions | Operator can accept/request changes/reject worker runs | Require operator decision before merge readiness succeeds |
| Tool evidence | Phase 4 stores bounded tool requests/results | Use tool/test evidence to gate merge readiness |
| Code intelligence | Phase 5 provides context bundles and ownership/ranking | Use owned paths and affected files during merge checks |
| Follow-up proposals | Phase 6 can propose tasks from findings | Add reconciliation proposals from merge conflicts and failed attempts |
| Model errors | Phase 3 model error taxonomy exists | Reuse it for model-assisted triage prompts |

## Missing Technical Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| No merge-readiness record | Implemented with `merge_readiness_checks` linked to worker runs, result artifacts, engineering reviews, and operator decisions | Extend with deterministic gate model-call testing |
| No deterministic merge gate | Implemented for review verdict, operator decision, worker status, worker-result test evidence, owned paths, tool failures, and explicit conflict paths | Extend with git-backed conflict simulation if needed |
| No operational failure taxonomy | Implemented with Phase 7 failure classes, source types, severities, and deterministic merge-readiness triage rules | Extend only when new workflow failures appear |
| No failure report artifact | Implemented with `failure_reports` records and `failure_report` artifacts linked to tasks, worker runs, merge-readiness checks, evidence refs, and recommended actions | Extend with deterministic triage helper |
| No reconciliation proposal helper | Implemented for failure reports with `create_reconciliation_task` recommendations, producing draft sprint task candidates and idempotent source links | Extend if more failure classes should create reconciliation proposals |
| No post-merge validation record | Implemented with `post_merge_validations` records and `post_merge_validation` artifacts for ready merge checks | Extend with CLI and failure-report generation for failed validations |
| No Phase 7 CLI surface | Implemented deterministic merge-readiness create/show/list, failure-report create/triage/show/list, reconciliation propose, and post-merge validation create/show/list commands | Extend only if new Phase 7 records are added |
| No end-to-end deterministic Phase 7 integration test | Implemented ready post-merge validation and conflict triage/reconciliation integration coverage | Extend only when new Phase 7 branches are added |
| No merge/review model-call test prompt | Model-assisted triage would be untested | Implemented merge-readiness review and failure-triage prompt/model-call test coverage |

## Missing Prompt/Model-Call Test Infrastructure

Prompts may be introduced for:

1. Engineering-lead merge readiness review.
2. Failure triage recommendation.
3. Conflict reconciliation proposal.

Each model-assisted prompt must have deterministic fixtures, replay tests, live CLI support where useful, and reuse existing model error handling.

## Build Readiness

Phase 7 deterministic records, gates, CLI commands, integration tests, and model-assisted review model-call tests are implemented.
