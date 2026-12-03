# Phase 6 interface and legacy cutover

Kernel-managed objectives are operated through their derived projection and
the five explicit lifecycle commands. A worker executes one leased immutable
contract; it does not create continuations, reopen a team, or revise its own
topology.

Current interface coverage:

- CLI: `asec debug objective show` and the five objective actions.
- HTTP: `/control-plane/objectives/<objective_id>` and explicit action routes.
- MCP: `asec.objectives.get_projection` and one tool for each explicit action.
- Dashboard task inspection includes `execution_kernel` when an active kernel
  revision manages the task; its work tree renders the derived objective and
  work-item states, and its only lifecycle form exposes the five commands.

Legacy worker-team controls reject active kernel objectives. Historical V2
worker-team and subloop material remains readable during migration only; its
automatic continuation, pending-replan, reopened-team, and parent-review code
is scheduled for removal after all unmanaged objectives have been migrated or
archived.

## Pre-live gates still required

The compatibility layer is not the cutover exit condition. Before enabling
kernel execution for live product work, run the complete SQLite suite and the
same kernel contracts against PostgreSQL. `make test-collect` and
`make kernel-contracts` are mandatory quick gates; the latter pins SQLite.

A live Codex smoke run must activate a small immutable revision and cover a
successful contract. Retry exhaustion, stable blocking across repeated ticks,
and explicit `replan_objective` are deterministic kernel-contract cases; keep
them in that fast suite so live-model variability cannot conceal a lifecycle
regression. Existing product fixtures remain useful legacy-regression coverage
but do not substitute for this kernel smoke run, because they do not activate
a plan revision.
