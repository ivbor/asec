# Phase 0 Risk Register

This register focuses on risks that should be mitigated before the first implementation sprint.

| ID | Risk | Severity | Early Signal | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| R-001 | System scope expands before the core execution loop works | High | Planning adds dashboards, deployment, many languages, or external apps before task execution is reliable | Freeze MVP to state model, tool executor, one worker path, review, and audit log | Product/Engineering Lead |
| R-002 | Tool execution can damage files, credentials, or environment | High | Agents request broad shell commands, secret access, destructive git operations, or writes outside scope | Permission classes, path ownership checks, approval gates, deny-by-default destructive actions | Platform/Security |
| R-003 | Self-modification breaks the orchestrator | High | Worker edits orchestration/runtime files without strong tests or rollback | Use isolated branches/worktrees, mandatory tests, human merge approval, and stable control version | Engineering Lead |
| R-004 | Task decomposition is too large or ambiguous | High | Worker needs many files, asks repeated clarification questions, or fails multiple attempts | Require task size limits, explicit owned paths, acceptance criteria, and split-task triage | PM/Engineering Lead |
| R-005 | Context compression hides important behavior | High | Agent changes code using stale or incomplete stubs/summaries | Keep full-file retrieval fallback, source hashes, summary versioning, and impacted-file checks | Code Intelligence |
| R-006 | LLM review approves broken work | High | Review says pass while tests fail or behavior regresses | Make tests/lint/typecheck primary gates; use LLM review as secondary; require human review initially | Engineering Lead |
| R-007 | Merge conflicts accumulate across parallel workers | High | Multiple tasks edit same paths or shared interfaces | Start single-worker; later add path locks, merge queue, dependency graph, and conflict tasks | Platform |
| R-008 | Audit trail is incomplete | Medium | Cannot reconstruct why a task changed files or which prompt/tool produced an output | Store prompts, outputs, tool calls, diffs, logs, reviews, and state transitions append-only | Platform |
| R-009 | Cost assumptions are wrong | Medium | Token usage remains high despite summaries/stubs | Instrument token usage from day one; compare compressed-context tasks to full-context controls | Product/Platform |
| R-010 | Agent runtime vendor lock-in | Medium | Prompts, tools, and state are coupled to one model/provider | Build provider/agent adapter interface; log model-specific metrics | Platform |
| R-011 | Requirements gate becomes subjective | Medium | System proceeds with vague goals or unconfirmed assumptions | Use deterministic completeness checklist and human approval before architecture | PM |
| R-012 | Architecture council creates plausible but weak decisions | Medium | ADRs lack tradeoffs, consequences, or testability | Require ADR schema, alternatives considered, consequences, and engineering critique | Architect |
| R-013 | Capability gate misses missing tools or credentials | Medium | Worker starts and immediately blocks on unavailable integration | Extract capabilities during planning; run deterministic availability checks before dispatch | Platform |
| R-014 | Long-running state cannot resume | Medium | Interrupted execution loses task/tool status | Persist every state transition; make steps idempotent; support resume/cancel/retry | Platform |
| R-015 | Tests are absent or weak in target repos | Medium | Worker cannot prove correctness | Require test expectations; allow test-creation tasks; flag reviews with weak test evidence | Engineering Lead |
| R-016 | Human approval becomes bottleneck | Low initially, Medium later | Many tasks wait on approvals | Track approval wait time; batch low-risk approvals only after safety data exists | Product |
| R-017 | Prompt seeds are mistaken for validated production prompts | Medium | Role outputs vary or skip required schemas/gates | Version prompt seeds, add input/output schemas, evaluate against fixtures, and keep approval gates active | Product/Engineering Lead |
| R-018 | Documentation/comment coverage becomes busywork | Medium | Agents add low-signal comments or stale docs to satisfy checks | Define quality criteria: comments explain non-obvious decisions, docs update TOCs and architecture-relevant behavior only | Engineering Lead |

## Immediate Mitigation Rules

These rules should be active from the first implementation:

1. No destructive command runs by default.
2. No raw secret is shown to an agent.
3. No dependency installation without approval.
4. No network access without approval.
5. No merge without review evidence.
6. No task starts without acceptance criteria.
7. No task writes outside its owned paths.
8. No architecture decision is accepted without alternatives and consequences.
9. No cost claim is accepted without logs.
10. No self-editing of orchestration code is merged without human approval.
