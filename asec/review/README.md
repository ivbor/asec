# Review Domain

The review domain owns quality decisions after planning creates executable work and workers produce results.

## Start Here

- `engineering_lead.py`: triage worker output and link blocker follow-up work.
- `triage_policy.py`: classify worker-result triage outcomes without database side effects.
- `related_work.py`: build compact worker-run summaries and bounded related-work context.
- `code_audits.py`: create code audits and follow-up candidates.
- `failure_triage.py` and `failures.py`: classify and persist failures.
- `merge_readiness.py`: verify whether reviewed work can proceed.
- `reconciliation.py`: turn failure reports into follow-up proposals.
- `post_merge.py`: record post-merge validation.
- `quality_benchmarks.py`: initialize and read project benchmark policy.
- `storage/repositories/`: persistence entrypoints for this domain.

## Modules

`models.py`

- Owns review-domain create dataclasses for reviews, failures, merge readiness, failure reports, post-merge validation, and code audits.

`engineering_lead.py`

- Coordinates worker-result triage inputs and outputs.
- Creates or links follow-up work when worker output needs action.

`triage_policy.py`

- Owns pure worker-result triage decisions.
- Classifies missing results, blocker follow-ups, transport failures, ownership blockers, tool contract errors, implementation-review cases, and unrecognized results.

`related_work.py`

- Builds worker-run summaries from task, worker, and result artifacts.
- Classifies related, duplicate, superseding, same-task, and unrelated work.
- Produces bounded context packets for engineering-lead triage.

`code_audits.py`

- Creates code audits.
- Evaluates code-audit triggers.
- Produces follow-up task candidates from audit findings.

`merge_readiness.py`

- Builds and persists merge-readiness checks.
- Verifies review evidence, approvals, conflicts, tests, and tool results before merge.

`failure_triage.py`

- Creates failure reports.
- Classifies failure source, severity, recommended action, and retry guidance.

`failures.py`

- Records low-level failure records.

`reconciliation.py`

- Creates reconciliation proposals and follow-up task candidates from failure reports.

`post_merge.py`

- Records post-merge validation outcomes.

`quality_benchmarks.py`

- Defines project regression benchmark defaults.
- Stores project benchmark policies such as coverage commands.

`reviews.py`

- Records review decisions for tasks and worker output.

`storage/sql/`

- Stores review-domain SQL statements.

`storage/repositories/`

- Exposes review-domain persistence operations.

## Execution

This domain executes during local team-lead review, engineering-lead review, code audits, failure triage, merge readiness, post-merge validation, and benchmark initialization.

## Boundaries

May call:

- Planning services for follow-up task candidates.
- Control-domain records for task/project state.
- Its own `storage/repositories/` modules.
- Shared storage infrastructure for database connections and transactions.
- Audit/artifact helpers.
- Code intelligence facts when review needs source context.
- Model clients through provider-neutral interfaces.

Must not contain:

- Worker attempt execution.
- Tool implementation.
- Hidden graph sequencing.
- Direct provider subprocess execution.

## Refactor Direction

Keep review responsibilities explicit. Engineering lead, code audit, merge readiness, failure triage, reconciliation, post-merge validation, and benchmarks are related but should remain distinguishable modules. New review-domain SQL should be added to `review/storage/sql/`, not to global storage.
