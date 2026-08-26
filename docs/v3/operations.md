# V3 Operations Plan

Production operation requires health and readiness checks, durable leases and
heartbeats, idempotent event handling, restart recovery, backpressure, and
bounded concurrency. Database backup/restore, migration rollback strategy,
artifact retention, and deletion must be tested operational procedures.

Track request latency, tick duration, queue age, lease state, model and tool
calls, worker attempts, retries, diff size, time-to-accept, cost-to-accept,
and failure/recovery rates by project. Distinguish provider-reported usage
from locally estimated tokens.

Release gates should include migration checks, focused and full integration
tests, security tests, restart tests, load tests, and a rollback plan. Support
views must link an incident to its workflow trace, model/tool calls, artifacts,
and resulting state without requiring direct database access.
