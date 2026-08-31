# Control Plane

The control-plane domain exposes interface-neutral operations for operators,
servers, future APIs, and future GUIs.

It should contain application-facing workflows, not CLI parsing and not raw UI
formatting. CLI handlers, HTTP handlers, and background daemons should call this
package instead of reaching directly into storage tables or deeply nested domain
functions.

Current responsibilities:

- task lifecycle decisions;
- worker-run review decisions;
- worker-team parent review decisions;
- durable workflow gates for operator-owned waits;
- operator work queue and stuck-work summaries;
- conservative autonomy helpers for safe local decisions.

Keep storage-specific SQL inside the owning domain repositories. Control-plane
services coordinate existing domain services and return compact dictionaries that
interfaces can render.
