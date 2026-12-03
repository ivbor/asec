# Serial decision atlas

This is a small evidence map for the serial runner. It records observed
choices rather than inventing another task lifecycle or schema.

## Observed ladder cases

| Situation | Runtime evidence | Correct next choice | What the ladder showed |
| --- | --- | --- | --- |
| Initial work | Context absent | `inspect` | Stable across all runs. |
| Changed implementation | No runtime verification | `verify` | Stable across all runs. |
| Failing verifier | Captured failed test log | `repair` | Order, ledger, PocketVault, and RAG all used this successfully. |
| Repair with no diff | Completed repair result has no changed files | `request_input` | One ledger trial surfaced this. It prevents an invisible retry loop; a later fresh trial passed. |
| Passing verifier, incomplete delivery | Independent brief audit reports a gap | `stop` | PocketVault and RAG passed specs while auditing at 56–72 and 57 respectively. This is benchmark evidence for an operator, not an autonomous repair trigger. |
| Passing verifier and complete audit | Independent brief audit reports complete coverage | `stop` | Contract migration and order amendment demonstrated this outcome. |

## Rules retained

1. A worker never claims verification; only declared runtime commands can make
   `stop` available.
2. A failed verifier is always more specific than generic implementation and
   leads to `repair`.
3. A repair with no repository change requests operator input instead of
   looping.
4. Brief audits are retrospective measurement. They do not authorize code
   changes; only a concrete verifier failure can do that.

## Current limit

The first PocketVault experiments changed audit scores from 72 to 68 and then
67 to 58 after audit-directed edits. An LLM audit is therefore not a reliable
repair controller. Use it to identify missing benchmark evidence or to inform
an operator-created follow-up task, never as an autonomous graph transition.
