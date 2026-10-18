# API Interface Plan

The local API and GUI are planned in V2.7, after the control-plane and policy
model have stabilized. Remote and production API concerns are deferred to V3.

## Current Position

The project direction remains interface-neutral:

- CLI is the current operational/debug interface.
- API is the interaction plane for local control, automation, and the V2 GUI.
- GUI work is planned after the runtime workflow can be observed and controlled cleanly.
- Remote multi-user operation, authentication, RBAC, throttling, quotas, and
  production deployment belong to V3 and are tracked in
  `docs/v3/internet-accessibility-backlog.md`.

Any existing API skeleton should be treated as an adapter over application services, not
as the owning architecture. It must not duplicate CLI handlers, graph decisions, storage
logic, or policy decisions.

## Goals When Resumed

1. Expose a stable control-plane API for status, queue inspection, reviews, unblock
   actions, and runtime ticks.
2. Keep all state transitions behind domain/application services.
3. Keep all broad autonomy and unblock policy decisions outside the API layer.
4. Provide enough structured responses for a future GUI to explain what is waiting,
   who owns it, why it is blocked, and what action is recommended.
5. Support local-first operation before considering remote deployment.

## Non-Goals Before V2.7

- Do not implement remote or production API behavior.
- Do not add production authentication, authorization, RBAC, throttling, or
  quota behavior yet; that belongs to the V3 multi-user/internet-accessibility
  backlog.
- Do not add web framework dependencies yet.
- Do not use the API as the primary execution path.
- Do not move policy decisions into request handlers.

## Resumption Preconditions

Resume API work only after:

1. Control-plane policies are reviewed and grouped by responsibility.
2. Runtime execution has clear state/review/unblock semantics.
3. The debug CLI surface has stopped being the only practical way to unblock a run.
4. The interface contract needed by GUI or external automation is explicit.

## Future Shape

The likely target is:

- `interfaces/api/routes.py`: request routing only.
- `interfaces/api/server.py`: runtime server adapter only.
- `runtime/app.py`: application entrypoints called by API and CLI.
- domain modules: state transitions, validations, and persistence.
- policy modules: deterministic policy decisions and model-assisted recommendations.

The API should be boring: receive JSON, call services, return JSON. Policy ownership
belongs elsewhere.
