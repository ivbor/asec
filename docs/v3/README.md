# V3 Production Roadmap

V3 starts after the local GUI and control plane are usable and after the
project intentionally targets a paid hosted or multi-user product. Its purpose
is to make ASEC suitable for remote operation by multiple users against
production repositories and client data.

Until that paid-product decision is made, authentication, RBAC, organizations,
tenant isolation, quotas, throttling, production deployment, and internet-facing
API/MCP/A2A/GUI exposure are postponed. They are tracked here so they are not
accidentally mixed into the local single-user core. See
`docs/core-completion-plan.md` for the local core finish line.

## Documents

1. `roadmap.md` defines the V3 implementation sequence.
2. `architecture.md` defines service and deployment boundaries.
3. `security.md` defines identity, authorization, isolation, and data safety.
4. `operations.md` defines reliability, observability, and operations.
5. `open-questions.md` records decisions that must be made before production.

## Non-goals

V3 must not expose the local development GUI publicly before its security and
isolation requirements are met. It does not treat the local GUI as a
production frontend, and estimated token usage must not be presented as
provider-authoritative billing data.
