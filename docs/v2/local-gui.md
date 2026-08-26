# Local GUI Control Plane

The local GUI is an operator interface for one ASEC installation. It makes
the current graph, evidence, gates, and recovery actions understandable
without requiring direct database queries or knowledge of internal CLI
commands. It is not a second workflow engine.

## Supported Workflows

The interface should support:

1. Starting and resuming a local run.
2. Inspecting the main graph and each worker-team subgraph.
3. Comparing tasks, team tasks, attempts, blockers, reviews, and results.
4. Approving, rejecting, requesting changes, retrying, and recovering only
   actions already permitted by application policy.
5. Inspecting model calls, tool calls, execution traces, artifacts, diffs,
   token estimates, elapsed time, and accepted-change cost records.
6. Seeing which evidence is available, missing, or historical/unavailable.

## API Boundary

The local API must expose stable structured responses for status, hierarchy,
queue, gates, actions, artifacts, traces, and cost statistics. Write actions
return the resulting state, any recommendation, and the remaining gate. They
must be idempotent where a repeated browser request could otherwise duplicate
an action.

The GUI reads state through the API and sends commands through application
services. It must not contain SQL, prompt construction, policy decisions,
routing rules, or direct tool/model calls.

## Local Security Boundary

The first GUI is localhost-only and is not a public deployment boundary.
Project-scoped identifiers, repository paths, and artifacts must still be
validated by the application services. The local setup must make it explicit
that exposing the development port is not equivalent to production security.

## Verification

Current verification uses API contract tests, GUI rendering tests, restart/reload
tests, and a cross-project test proving that one project cannot inspect or
control another project's state.

Browser-level automation for normal, blocked/recovery, and review flows is
explicitly deferred. It is useful for final GUI confidence, but is not a
prerequisite for continuing local GUI/API implementation.

## Local Container

The development compose file provides a `gui` profile that runs the local API
and dashboard on `127.0.0.1:8765`. It uses the same application source and
PostgreSQL service as the development setup. It is not a remote deployment
profile and must not be exposed beyond the local machine.
