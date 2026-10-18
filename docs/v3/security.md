# V3 Security Plan

## Identity and Access

Production identity, RBAC, throttling, quotas, and multi-user authorization are
postponed until ASEC intentionally introduces multi-user or internet-accessible
flows. The required work is tracked in
`docs/v3/internet-accessibility-backlog.md`.

When that flow is introduced, use authenticated sessions or tokens with
organization and project scopes. Role checks belong in application services and
cover repository access, execution, approvals, dependencies, policy changes,
debug operations, MCP tools, A2A leases/completion, recovery, and
administration. Record privileged actions and denied attempts.

Local-only development routes must not be promoted unchanged to production.
`/debug/cli`, A2A task completion, MCP state mutation, and push-delivery
workers need explicit role checks and audit records before they are exposed
outside a trusted operator boundary.

The local HTTP adapter supports an operator bearer token for mutating
control-plane and local-control routes. Treat that token as a development
guardrail only; production deployments still need authenticated principals,
project scopes, RBAC, throttling, quotas, expiry/rotation, revocation, and
replay protections.
Postponed production and internet-exposure tasks are collected in
`docs/v3/internet-accessibility-backlog.md`.

## Repository and Command Safety

Every workspace and artifact operation must be project-scoped. Continue to
enforce repository path, command, network, and tool policies server-side.
Secrets must not enter prompts, logs, traces, or artifacts. Approval and
allowlist changes require an authenticated actor and an audit event.

A2A push notifications are a durable outbox plus an explicit operator-run worker.
Stored callback URLs are validated at submission time, including optional
exact-host allowlists. `asec a2a deliver-push --allow-host <hostname>` re-checks
the same policy, can sign payloads with a shared secret, bounds retry attempts,
retains only short response/error snippets, and emits delivery-attempt events. A
production deployment still needs network-level egress policy before outbound
callback traffic is allowed.

A2A async task leases provide a local ownership primitive: claimed tasks require
the active lease token before completion. Production exposure must bind those
leases to authenticated workers and projects before remote completion is
allowed.

## Client Data

Define retention, deletion, export, redaction, and backup behavior before
handling production files. Encrypt data in transit and at rest where the
deployment boundary requires it. Treat full model transcripts as sensitive
artifacts and retain only the necessary normalized records by default.

## Verification

Test cross-organization and cross-project access, expired credentials,
replayed commands, path traversal, command-policy bypasses, artifact leakage,
secret redaction, and recovery authorization. A demo that hides source code
still needs the same access and data boundaries as other deployments.
