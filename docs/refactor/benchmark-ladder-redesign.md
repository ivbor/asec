# Benchmark ladder redesign

## Decision

Replace the current token-labelled collection with one scenario per level. A
level represents a distinct software-engineering situation, not a desired
amount of model activity. Token bands are measured after repeated live runs;
they are not used to make a small task appear large.

The existing package fixtures remain regression fixtures while replacements are
built. In particular, `marketplace_ops_scaleout`, `plugin_registry_service`,
and `enterprise_billing_stress` are not evidence of 180k, 500k, or 600k task
complexity under the serial runner.

## The replacement ladder

| Level | Scenario | Engineering choices exercised | Completion evidence |
| --- | --- | --- | --- |
| 1 — local regression | **Backward-compatible bug fix** in an established package with a misleading nearby implementation and focused existing tests. | inspect before edit; distinguish intended behavior from an apparent bug; preserve public API. | focused regression plus full package suite. |
| 2 — contract migration | **Versioned configuration migration** across a library, CLI, persisted files, and docs. Old v1 files must continue to load and be rewritten canonically as v2. | identify all contract consumers; make a compatibility boundary; choose migration versus rejection; preserve deterministic output. | public API, CLI, v1 fixture, v2 fixture, round-trip, and documentation probes. |
| 3 — cross-module feature | **Order amendment workflow** in an existing modular application: catalogue, pricing, inventory, fulfillment, audit, and CLI already exist. Add amend/cancel without double-reserving stock or corrupting historical totals. | trace ownership across modules; select a narrow data-model change; maintain idempotency; update multiple callers; repair integration mistakes. | unit tests for each boundary, integration sequence, replay/idempotency probes, and CLI workflow. |
| 4 — repository evolution | **Public API and storage evolution** in a multi-package repository: introduce a new asynchronous job API while retaining synchronous clients, migrate persisted records, provide an adapter, and update an example application. | find all consumers; decide compatibility strategy; perform staged migration; reason about failure/retry semantics; maintain package boundaries. | consumer-contract suite, migration fixtures from multiple releases, end-to-end example, static import checks, and documentation checks. |
| 5 — long-horizon incident delivery | **Production incident remediation** in a seeded medium repository: recover corrupted event streams, add reconciliation, backfill safe state, expose an operator CLI, emit audit evidence, and preserve API compatibility. The task includes incomplete and conflicting-looking legacy code, a migration fixture corpus, and a testable operational runbook. | investigate before choosing a path; reject tempting local fixes; coordinate domain, persistence, and interface changes; recover after verifier feedback; recognize unavailable external work versus code work. | independent verifier suite covering corruption variants, restart/resume, idempotent backfill, API/CLI compatibility, audit trail, and runbook commands. |

Levels 1–5 are deliberately different. We do not add multiple domain toys at a
single nominal token band.

## Fixture rules

Each new scenario must provide only the following benchmark metadata:

1. The task and its owned paths.
2. A numbered acceptance list.
3. A direct mapping from each criterion to executable evidence.
4. A provisional band of `uncalibrated` until three successful live runs on the
   same model profile establish an observed range.

There is no runtime task schema or extra orchestration state. This is fixture
data used to audit the benchmark itself.

The fixture repository must be large enough that the requested change requires
reading existing interfaces, not merely writing a package from a four-test
description. It must seed realistic legacy code and at least two independent
consumers for levels 3–5.

## Independent verification

For levels 3–5, keep the decisive checks outside the worker-visible target
repository. The live harness copies them into the working tree only immediately
before runtime verification. Visible tests remain useful as development
feedback, but cannot be the entire contract the worker optimizes against.

Verifier-only checks must test behavior and compatibility, not source layout or
token consumption. They are paired with the acceptance-evidence map so every
requirement still has an auditable test reference.

## Replacement order

1. Build level 2 first. It is the smallest scenario that exercises a real
   contract migration and validates the new verifier-only mechanism.
2. Build level 3 next and calibrate it with three serial runs.
3. Build level 4 using the same harness, then level 5. Do not start the
   long-horizon run until the level-4 fixture demonstrates that verifier-only
   checks produce useful repair evidence.
4. Retire the three oversized greenfield fixtures from the reported ladder
   once their replacements are calibrated; retain them as historical
   regression fixtures rather than deleting them.

## Observed calibration

On 2026-11-08, three clean serial runs with `gpt-6.1-terra` established the
first measured separation. Both candidates passed their public and verifier-only
checks.

| Candidate | Token range | Median | Duration range |
| --- | ---: | ---: | ---: |
| Contract migration | 12,247–12,347 | 12,286 | 55.6–57.1 s |
| Cross-module order amendment | 21,125–24,548 | 24,491 | 72.7–86.5 s |

The ranges do not overlap for this model profile, so these are provisionally
distinct ladder rungs. This is not a universal token band: another model,
prompt, or runner version requires fresh calibration.

The first repository-evolution candidate also completed three clean trials at
16,217–16,290 tokens (median 16,265). It is broader in code surface but lower
cost than the repair-heavy order-amendment case, so it is retained as a
regression scenario and is **not** promoted to a higher rung. Larger rungs must
require sustained investigation and sequential recovery, rather than merely
more modules.

The incident-recovery candidate established the next measured rung: three
clean `gpt-6.1-terra` runs passed at 32,398–38,902 tokens (median 35,596).
Each run required a held-out recovery repair, covering corrupted-event
ingestion, deterministic replay, checkpoint resume, idempotent backfill, and
state migration. Its range is above the cross-module amendment range.

## Target scale progression

The measured probes above are calibration evidence, not the final shape of the
ladder. The target progression is deliberately sparse and approximately
exponential. Values are tokens for the fixed light-model serial profile, and
remain hypotheses until three successful trials establish each range.

| Target rung | Scenario shape required to justify it |
| --- | --- |
| 10k | Local compatibility or narrowly bounded contract migration. |
| 20k | Cross-module state transition with one independent recovery repair. |
| 50k | Multi-tenant entitlement incident: two persisted schemas, replayable usage, billing and access-control consumers, idempotent backfill, and an operator CLI. |
| 100k | Offline-first synchronization recovery: client cache, server log, conflict resolution, resumable migration, API compatibility adapters, and independent end-to-end consumers. |
| 250k | Release-train migration across several packages and two deployed-format generations, including staged rollout/rollback and a verifier-driven repair budget. |
| 500k+ | Long-horizon production incident in a seeded medium repository: partial migration, data corruption corpus, recovery runbook, resumable work, and multiple independently versioned consumers. |

The old 1k and 5k labels are not viable live rungs for this profile: even the
smallest successful serial task has roughly 12k tokens of fixed interaction
cost. They may remain fast deterministic fixture checks, but not comparable
live-model calibration points.

The next implementation is the 50k multi-tenant entitlement incident. It must
be rejected rather than relabelled if repeated trials still overlap the current
32k–39k incident-recovery range.

## 50k candidate: subscription ledger release recovery

### Situation

A subscription platform has released a new metered-billing pipeline while some
customers and workers still write the old format. A partial deployment created
three interacting forms of damage:

1. Legacy usage rows were imported twice under different row identifiers.
2. New ledger events were written after an incomplete checkpoint.
3. A customer-plan migration changed price and entitlement rules halfway
   through a billing month.

The repository contains separate `subscriptions`, `usage_ledger`,
`invoicing`, `entitlements`, `state_store`, `partner_sdk`, and `operator_cli`
packages, plus an unchanged portal and monthly-export consumer. It begins with
working legacy behavior, deliberately incomplete v2 adapters, two persisted
fixture generations, and a small corruption corpus.

### Required delivery

The task is to implement a resumable `recover_release(run_id)` operation and
operator commands for `inspect`, `recover`, `resume`, `rollback`, and
`export-audit`. Recovery must:

- migrate v1 state to canonical v3 state while preserving unknown legacy
  fields in a compatibility envelope;
- deduplicate usage across both identifier schemes without losing legitimate
  same-day usage;
- replay events after the last durable checkpoint exactly once;
- recompute invoices and entitlements from the same recovered ledger;
- expose a read-compatible adapter for the legacy partner SDK;
- record phase-level audit evidence so a failed recovery can resume or roll
  back safely;
- keep portal and export consumers working throughout the migration.

### Why this should be higher-cost

There are three ordered correctness boundaries: storage migration must finish
before replay; replay must finish before invoice/entitlement projection; and
the compatibility adapter must preserve consumers across all three phases.
The verifier uses independent corruption variants for each boundary. A repair
can solve one failure class without exposing the next, but no check asserts a
source layout or asks the model to spend tokens.

### Public versus verifier-only evidence

Visible specs define every public signature, persisted-state shape, CLI command
form, and compatibility result. Held-out specs vary the corruption corpus:

- interleaved v1 and v2 records with different duplicate keys;
- interrupted recovery after migration and after replay;
- conflicting rerun/rollback identifiers;
- legacy SDK and portal/export behavior after each recovery phase.

### Promotion rule

Run one feasibility trial, then three clean trials on the fixed light-model
profile. Promote this as the 50k rung only if all pass and its observed range
is above the current incident-recovery range rather than merely overlapping it.
Otherwise preserve it as a regression scenario and redesign the next boundary,
not its nominal token label.

## Alternative high-complexity product: personal knowledge vault

`PocketVault` is an offline-first personal knowledge product rather than an
incident-recovery benchmark in another domain. It manages Markdown notes,
tasks, bookmarks, and daily journal entries in one local vault.

The seeded repository has five product subsystems: document parsing/storage,
search and backlinks, task/calendar projection, append-only change history,
and backup/synchronization. A terminal UI/export consumer and a mobile-export
consumer use different public adapters.

### Required product behavior

- Import legacy flat Markdown and v2 front-matter documents into canonical v3
  records while preserving unknown fields and stable document identifiers.
- Maintain a deterministic full-text/tag index and backlink graph after every
  create, rename, delete, restore, and merge operation.
- Project task due dates and journal links without making deleted documents
  reappear in search or calendar output.
- Create content-addressed snapshots; restore a selected snapshot without
  discarding later change-history entries.
- Synchronize two vault histories using per-document revisions; merge
  non-overlapping edits, create explicit conflict records for overlapping
  edits, and make repeated synchronization idempotent.
- Provide CLI operations for import, search, task agenda, snapshot, restore,
  sync, conflicts, and export; document privacy assumptions and recovery.

### Why it is a better higher-rung candidate

It has independent user-visible representations of the same data: documents,
indices, calendar projection, history, snapshots, and an external sync peer.
Correctness requires those representations to stay coherent across migration,
restore, and merge—not merely replaying a scalar ledger. Public specs will
publish all command/API/result shapes; verifier-only cases will vary merge,
restore, and legacy-import sequences. The fixture earns a high rung only if
repeated live runs show it does.

## Real-project benchmark source: RAG insurance claims evaluation

`/home/ivbor/projects/rag_insurance/rag_insurance.md` is adopted as the client
brief for the high-complexity benchmark. It is a real product specification,
but its directory contains only that Markdown document—not runnable source or
tests. The benchmark must therefore create a seeded implementation repository
inside this workspace, without modifying or pretending to execute the adjacent
project.

The fixture will deliver one bounded local slice: ingest versioned policy and
claim documents; maintain deterministic chunks/evidence; resolve policy version
and jurisdiction; rank candidates through local lexical/semantic adapters;
validate rule constraints; and return cited recommendations, missing
information, and human-review flags. Production services such as PostgreSQL,
Elasticsearch, OCR, and an LLM are deterministic local ports for the benchmark.

## Keep one representative per measured kind

| Kind | Representative |
| --- | --- |
| Contract/persistence migration | `config_contract_migration` |
| Cross-module state transition | `order_amendment_workflow` |
| Stateful recovery and repair | `event_ledger_incident_recovery` |
| Personal offline product/sync | `pocket_vault_sync` |
| High-complexity retrieval product | planned `rag_insurance_claims` |

`tenant_entitlement_incident`, `job_api_evolution`, and
`subscription_ledger_release_recovery` are historical experiments and are
excluded from future calibration runs. Do not add another fixture in an
occupied kind unless it replaces its representative with better coverage.
