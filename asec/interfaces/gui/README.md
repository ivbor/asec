# Local GUI

The local GUI is a dependency-free browser dashboard served from the API
root. It reads status and queue data through the control-plane API and does
not contain graph transitions, policies, SQL, model calls, or tool calls.

It is intended for one local ASEC installation. Authentication, multi-user
access, public exposure, and production deployment are V3 concerns.

The current dashboard supports status/queue refresh, task or worker-team
inspection, a graph tick, safe worker-run review, and worker-team review
actions, and async dispatch retry/recovery/abandon actions. Richer trace and
artifact views remain later V2 slices.
