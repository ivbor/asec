# Phase 1 Gap Analysis

This document tracks Phase 1 implementation coverage and deferred Phase 1+ work.

## Implemented Coverage

| Area | Current Status | Remaining Work |
| --- | --- | --- |
| Requirements schema | Structured checklist fields exist in SQLite | Add migrations only as future fields become necessary |
| PM interview turns | Questions and answers are persisted and audited | Add richer source metadata if multiple PM agents are introduced |
| Question generation | Deterministic questions are generated from missing checklist fields | Add model-assisted follow-up questions later, behind model-call tests |
| Answer application | Known checklist questions update matching requirement fields | Arbitrary answers still require manual interpretation |
| Completeness gate | Approval is blocked while required fields are missing | Add richer semantic validation later |
| Approval decisions | Approve/reject status, approval ledger, audit events, and history are recorded | Add richer human decision context if needed |
| Requirements history | Meaningful updates and status transitions are recorded with artifacts | Add diff display or field filters in CLI later |
| PM prompt model-call tests | Static/replay/live-capable PM model-call test framework exists | Add live gates only when model calls are trusted enough |

## Deferred Phase 1+ Work

1. Richer prompt development/evaluation workflows, if later needed, outside runtime prompt registration.
2. More PM fixtures for contradictory or evolving requirements.
3. Optional semantic completeness scoring after deterministic checks.
4. CLI filters for requirements history.
5. Human-readable requirements package export.

## Not Phase 1

1. Architecture decisions.
2. Sprint task generation.
3. Worker dispatch.
4. Merge/reconciliation.
5. AST stubs or embeddings.
