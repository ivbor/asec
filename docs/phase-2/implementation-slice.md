# Phase 2 Implementation Slice

This is the smallest useful deterministic implementation slice for Phase 2.

## Objective

Create architecture artifacts that can be persisted, reviewed, approved, and later consumed by sprint planning.

## Suggested First Build

1. Add architecture package schema. Done.
2. Add architecture review schema. Done.
3. Add team boundary schema. Done.
4. Implement architecture package create/show/list. Done.
5. Implement architecture package update. Done.
6. Implement ADR create/list/status update using existing `architecture_decisions`. Done.
7. Implement architecture review records. Done.
8. Implement team boundary records. Done.
9. Add approval guard. Done:
   - requirements must be approved
   - at least one approved/proposed ADR exists
   - engineering-lead review exists
10. Add architecture approval records through the approval ledger. Done.
11. Add CLI commands for architecture package, ADR, review, and team boundary inspection. In progress:
   - architecture package create/list/show/approve done
   - ADR create/list/show/status done
   - review create/list done
   - team boundary create/list done

## Minimal CLI Commands

```text
asec architecture package create
asec architecture package show
asec architecture package list
asec architecture package approve
asec architecture adr create
asec architecture adr list
asec architecture review create
asec architecture review list
asec architecture boundary create
asec architecture boundary list
```

## Storage Recommendation

Continue using SQLite plus artifacts.

Suggested tables:

1. `architecture_packages`
2. `architecture_reviews`
3. `team_boundaries`

Reuse:

1. `architecture_decisions`
2. `approvals`
3. `artifacts`
4. `audit_events`
5. `requirements_history`

## First Acceptance Tests

1. Architecture package cannot be created or approved without approved requirements.
2. Architecture package can be created from approved requirements.
3. ADR creation requires context, decision, alternatives, and consequences.
4. Architecture approval requires at least one ADR.
5. Architecture approval requires engineering-lead review.
6. Architecture approval creates an approval record.
7. Team boundaries can be recorded and listed.
8. Requirement changes after approval mark architecture as stale or needing review. Done: approved architecture packages move to `changes_requested`.
9. Sprint planning readiness requires approved architecture and human approval evidence. Done.

## Phase 2 Non-Goals

1. No sprint planning.
2. No worker execution.
3. No merge/reconciliation.
4. No AST stubs or embeddings.
5. No autonomous architecture approval.
