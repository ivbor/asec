# Architecture Migration

This document defines the target architecture for the ongoing ASEC refactor. The ordered implementation plan is maintained in `docs/refactor/architecture-migration-plan.md`.

The migration goal is not only to move files into folders. The goal is to make each runtime path traceable through explicit modules with clear ownership.

ASEC should move toward a module-oriented structure similar to Spring Boot or NestJS, adapted to Python and this local-first runtime.

## Target Shape

Each substantial domain should converge on this internal shape:

```text
asec/<domain>/
  README.md
  module.py
  service.py
  repository.py
  orm.py
  models.py
  providers/
  interfaces/
```

Not every domain needs every file immediately. Small domains can stay simpler until there is enough behavior to justify the split.

## Layer Responsibilities

`module.py`

- Owns domain wiring.
- Builds service instances and provider registries.
- Exposes the domain entrypoints used by graph nodes, CLI handlers, future API handlers, and tests.
- Must not hide graph sequencing or business decisions in anonymous setup code.

`interfaces/`

- Owns domain-specific interface adapters when a domain needs them.
- Converts CLI/API/UI inputs into service calls.
- Formats domain output for the caller.
- Must not contain persistence, graph routing, model prompts, or worker execution logic.

`providers/`

- Owns external dependency adapters.
- Examples: model providers, embedding providers, ctags/LSP providers, future broker adapters.
- Must expose small contracts that services can use without knowing provider-specific details.

`service.py`

- Owns domain behavior and decisions.
- Coordinates repositories, providers, monitoring, and other domain services.
- Is the primary layer graph nodes should call.
- Must not embed SQL or interface formatting.

`repository.py`

- Owns domain persistence operations.
- Exposes intention-revealing read/write methods.
- Delegates row mapping and table-level details to `orm.py` where useful.
- Must not contain business decisions beyond persistence invariants.

`orm.py`

- Owns local table gateways, row mapping, and persistence models for the domain.
- Keeps SQL local to the persistence owner when the query is domain-specific.
- Can use explicit SQL; this is a micro-ORM/table-gateway layer, not a commitment to a heavyweight ORM.
- Must not call graph nodes, model clients, tools, or interfaces.

`models.py`

- Owns domain-local input/output dataclasses or validation models.
- Shared cross-domain models should remain rare and should move only when ownership is clear.

## Persistence Direction

The current repository/SQL split is acceptable during migration, but the long-term direction is module-local persistence ownership:

- Domain-specific SQL should live beside the domain repository or table gateway that owns it.
- Shared database adapter behavior stays in `asec/storage/`.
- Schema initialization and migrations stay in `asec/storage/` until a later migration can safely make them module-discovered.
- Domain services should call repositories or services, not raw SQL helpers directly.

This means `asec/storage/` remains the backend and migration domain, while domain packages gain clearer persistence boundaries.

## Runtime Direction

The runtime should remain interface-neutral:

1. An interface accepts intent.
2. Application runtime builds config, database, providers, registries, and trace context.
3. Graph nodes sequence execution.
4. Graph nodes call domain services.
5. Domain services call repositories/providers/tools/model clients as needed.
6. Monitoring records every meaningful action.

CLI is only one interface. Future API or UI surfaces must be able to call the same services without reusing CLI parsing code.

## Migration Rules

1. Do not add new package-root domain files.
2. Prefer a domain service entrypoint over direct cross-domain helper calls.
3. Keep graph nodes small and explicit: graph nodes sequence; services decide.
4. Keep interface modules thin: parse, call service, present result.
5. Keep provider adapters replaceable behind local contracts.
6. Move SQL only with the repository or table gateway that owns the operation.
7. Do not introduce broad abstractions before at least two domains need the same shape.
8. Do not preserve compatibility wrappers indefinitely; each wrapper needs an explicit removal target.

## Current Migration Priority

1. Finish package-root reduction.
2. Finish CLI cleanup into a thin interface.
3. Clarify model-call test ownership and purpose.
4. Split large domain files into service/repository/provider/table-gateway layers.
5. Add maintainability checks after the architecture surface is stable enough to check consistently.

## Deferred Decisions

These are acknowledged but intentionally not settled in this document:

- Whether model-call tests should become several subdomains or stay one domain with clear subpackages.
- Whether to add a dedicated prompt development/evaluation domain for prompt experiments, replay batches, A/B wiring, and validated prompt substitution. This is not part of production prompt registration.
- Whether maintainability becomes a dedicated domain or part of review/engineering-lead responsibilities.
- Whether schema migrations should become module-discovered.
- Whether a future web or desktop control plane should be the primary interface.
