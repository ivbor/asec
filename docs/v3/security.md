# V3 Security Plan

## Identity and Access

Use authenticated sessions or tokens with organization and project scopes.
Role checks belong in application services and cover repository access,
execution, approvals, dependencies, policy changes, and administrative
recovery. Record privileged actions and denied attempts.

## Repository and Command Safety

Every workspace and artifact operation must be project-scoped. Continue to
enforce repository path, command, network, and tool policies server-side.
Secrets must not enter prompts, logs, traces, or artifacts. Approval and
allowlist changes require an authenticated actor and an audit event.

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
