# Implementation Roadmap

This roadmap translates `plan.md` into an executable product plan for an agent-based software engineering company: a development program that interviews a client, plans architecture, decomposes work into sprints, coordinates specialized agents, manages tools, reviews results, and improves its own code context through AST stubs, summaries, dependency graphs, and reconciliation loops.

The target is the development system itself, not any specific app it may later build. The realistic MVP is a supervised agentic engineering organization that can break down scoped software goals, coordinate coding agents, maintain compact code context, run deterministic gates, and surface risks or blockers to a human operator.

## Feasibility Summary

Building a useful MVP is feasible. Building the full system implied by `plan.md` as a reliable autonomous software company is high-risk and should be treated as a multi-stage R&D/product effort.

Estimated feasibility by layer:

| Area | Feasibility | Notes |
| --- | --- | --- |
| PM interview loop | High | Straightforward workflow and state management problem. |
| Requirements gate | High | Can start with structured checklists and LLM critique. |
| Architecture council | Medium | Useful as assisted design review; full correctness cannot be guaranteed. |
| Sprint planning | High | Task generation, dependency mapping, and capability extraction are achievable. |
| Capability gate | High | Should be deterministic and schema-driven. |
| Parallel coding workers | Medium | Feasible for bounded tasks, but merge quality and context isolation are hard. |
| AST stubs and code summaries | High for common stacks, Medium across many languages | Start with one or two languages. |
| Dependency graph and impacted summaries | Medium | Practical if scoped to imports, symbols, and changed files first. |
| Review and failure triage | Medium | Very useful, but needs strong test and diff discipline. |
| Architecture drift detection | Medium | Start with ADR compliance heuristics and review prompts. |
| Fully autonomous delivery of complex apps | Low initially | Requires human supervision, evaluation, and strong guardrails. |

The complex freelancing platform mentioned in `plan.md` should be treated as an eventual customer-project benchmark, not the first product. The first product is the agentic development company itself.

## Product Definition

The MVP should be an orchestration system for supervised software delivery.

Core capabilities:

1. Convert a project goal into structured requirements, assumptions, acceptance criteria, and open questions.
2. Produce architecture decisions, team boundaries, and a risk register.
3. Generate sprint plans with tasks, owners, dependencies, and required capabilities.
4. Dispatch bounded tasks to coding agents.
5. Manage tool calls through validation, locks, permissions, and result storage.
6. Maintain compact code context through AST-derived stubs, summaries, embeddings, and dependency graphs.
7. Review task outputs using tests, linting, static checks, and LLM review.
8. Triage failures into retry, split, reformulate, substitute, remove, or ask-human actions.
9. Detect architecture drift periodically and create remediation tasks.
10. Classify LLM/model invocation failures into monitoring-ready error classes before retry, escalation, or operator review.

Non-goals for MVP:

1. No unsupervised production deployment.
2. No arbitrary eval-based tool execution.
3. No multi-host distributed locking.
4. No claim of replacing product, security, legal, financial, or senior engineering review.
5. No attempt to support every programming language or framework.

## Recommended MVP Scope

Use one primary stack first:

| Layer | Suggested MVP Choice |
| --- | --- |
| Orchestrator | Python or TypeScript service |
| Workflow engine | LangGraph, Temporal, or a small explicit state machine |
| Code workspace | Git worktrees or isolated branches per task |
| Agent runtime | Existing coding agent CLI/API adapter |
| Storage | Postgres plus object/file storage |
| Queue | Local queue first; Redis/BullMQ/Celery later |
| AST parsing | Tree-sitter, TypeScript compiler API, or Python AST depending on target stack |
| Search | Postgres pgvector or local vector index |
| UI | Web dashboard for operator supervision |
| Test runner | Existing repo commands discovered from package files/config |

Recommended first target: dogfood the system on its own implementation.

1. The PM loop should help refine requirements for the agentic development system.
2. The architecture council should produce ADRs for the agent runtime, tool executor, state model, and code intelligence layer.
3. Sprint planning should create implementation tasks for this repository.
4. Workers should initially complete small internal features, tests, and refactors.
5. External apps should be used only as benchmarks after the internal loop works.

## Phase 0: Foundations and Constraints

Goal: establish the execution model and safety boundaries.

Deliverables:

1. Define the system state schema:
   - project
   - requirements
   - architecture decisions
   - sprint plans
   - tasks
   - capabilities
   - tool calls
   - task results
   - reviews
   - failures
   - code summaries
2. Define task lifecycle states:
   - planned
   - blocked
   - ready
   - running
   - review
   - failed
   - merged
   - superseded
3. Define permission model for tools.
4. Define workspace isolation:
   - one branch or worktree per task
   - explicit merge/reconciliation step
5. Define artifact storage:
   - prompts
   - model outputs
   - tool requests/results
   - diffs
   - test logs
   - review reports

Exit criteria:

1. A task can be represented, persisted, resumed, cancelled, and audited.
2. A tool call cannot execute without schema validation and permission classification.
3. A worker cannot write outside its assigned workspace.

## Phase 1: PM Interview and Requirements Gate

Goal: turn vague user goals into structured project inputs.

Deliverables:

1. PM interview graph:
   - ask questions
   - receive answers
   - update requirements
   - detect missing information
   - summarize requirements
2. Requirements completeness checker:
   - target users
   - core workflows
   - data model expectations
   - integrations
   - acceptance criteria
   - non-functional requirements
   - explicit assumptions
3. Human approval checkpoint before architecture.

Implementation notes:

1. Use deterministic completeness checklists before LLM judgment.
2. Store every assumption separately from confirmed requirements.
3. Require acceptance criteria for each major workflow.

Exit criteria:

1. A vague goal can be converted into a structured requirements document.
2. The system refuses to proceed when required fields are missing.
3. The user can approve, edit, or reject the requirements.

## Phase 2: Architecture Council

Goal: create a usable architecture package for downstream task generation.

Deliverables:

1. Architecture proposal generator.
2. Engineering lead critique.
3. PM constraints review.
4. Architecture decision record generation.
5. Risk register generation.
6. Team boundary definition.

Architecture package should include:

1. Stack choice.
2. Data model direction.
3. API boundaries.
4. Testing strategy.
5. Deployment assumptions.
6. Security assumptions.
7. Observability assumptions.
8. Integration list.
9. Known risks.

Exit criteria:

1. The system generates an architecture decision record.
2. The architecture can be revised through debate/review loops.
3. Team boundaries are clear enough to assign tasks without overlapping ownership.

## Phase 3: Sprint Planning and Capability Gate

Goal: generate bounded implementation tasks and block unsafe execution early.

Status: closed as a deterministic implementation phase. Full lifecycle semantic drift checks are deferred to Phase 8, where implementation, review, and feedback loops exist.

Deliverables:

1. Sprint planning graph:
   - review goal
   - review architecture
   - review previous sprint
   - generate candidate tasks
   - estimate capacity
   - assign owners
   - extract required capabilities
   - approve sprint plan
2. Deterministic capability gate:
   - required tools
   - credentials
   - repo access
   - package manager access
   - deployment access
   - external APIs
3. Human interrupt flow for missing capabilities.

Task format should include:

1. Goal.
2. Owned files or modules.
3. Allowed commands.
4. Dependencies.
5. Acceptance criteria.
6. Test expectations.
7. Context bundle.
8. Max attempts.
9. Definition of done.

Exit criteria:

1. A sprint plan can be generated and edited.
2. Missing credentials or integrations stop execution before workers start.
3. Tasks are small enough to be reviewed independently.

## Phase 4: Tool Executor and Audit Log

Goal: provide safe, deterministic execution around agent tool use.

Status: planned. Baseline request/result persistence, permission classification, locks, approvals, audit events, and local executor behavior already exist; Phase 4 should harden them into a complete execution boundary.

Deliverables:

1. Tool request schema.
2. Permission classifier.
3. Schema validator.
4. Lock manager.
5. Approval gate.
6. Execution adapter.
7. Result store.
8. Replayable audit log.

Recommended tool execution flow:

```text
agent
  -> tool_request
  -> schema validation
  -> permission classification
  -> lock acquisition
  -> approval gate if required
  -> execution
  -> result storage
  -> response to agent
```

Security requirements:

1. Avoid unrestricted `eval`.
2. Treat shell execution as privileged.
3. Use allowlists for commands where possible.
4. Store exact command, working directory, environment class, output, and exit code.
5. Support cancellation and timeout.

Exit criteria:

1. Tool calls are auditable.
2. Concurrent tool calls cannot corrupt shared resources.
3. Dangerous actions require explicit approval.

## Phase 5: Code Intelligence Layer

Goal: reduce context cost and improve task targeting through structured code understanding.

Status: planned. Phase 5 must be language-modular and able to build an initial codebase map for existing repositories; new repositories should create that map by default.

Deliverables:

1. Changed-file detector.
2. AST parser for the first supported language.
3. Stub generator:
   - imports
   - exports
   - classes
   - functions
   - method signatures
   - public variables/constants
4. Dependency graph updater.
5. Summary updater:
   - file summary
   - module summary
   - domain summary
   - architecture summary
6. Embedding updater.
7. Impact marker for teams/tasks.
8. Language adapter registry:
   - detect language/framework from files and manifests
   - choose parser, stub generator, dependency extractor, and summary strategy by language
   - keep unsupported languages explicit instead of silently falling back to weak parsing
9. Codebase map:
   - module/file inventory
   - language and framework detection
   - package/manifest inventory
   - symbols and ownership hints
   - dependency edges
   - entry points
   - test surfaces
   - generated files and ignored paths
10. Existing repository onboarding:
   - build a codebase map before task planning depends on code intelligence
   - allow operator review/correction of detected languages, roots, generated paths, and ownership hints
11. New repository default:
   - initialize an empty codebase map at project/repo creation
   - update the map whenever files are generated or modified

Start simple:

1. Build exact symbol extraction before semantic inference.
2. Use language-native parsers where available.
3. Regenerate only affected stubs and summaries.
4. Keep summaries versioned so regressions can be inspected.
5. Keep language-specific logic behind adapter interfaces.
6. Start with one implemented adapter, but design storage and orchestration so more adapters can be added without changing task planning.

Exit criteria:

1. After a file change, its stub is regenerated.
2. Affected modules are marked.
3. The task context bundle uses stubs and summaries instead of entire files when appropriate.
4. The system can inspect a repository, determine supported language adapters, and build an initial codebase map.
5. New repositories have a codebase map record from creation, even before files exist.

## Phase 6: Worker Execution

Status: closed as a supervised worker execution and engineering-lead review phase. The implemented slice covers worker run/result storage, bounded tool evidence, review, operator decisions, code-audit triggers, follow-up proposals, deterministic evals, and live model checks. Full lifecycle semantic drift checks remain deferred to Phase 8.

Goal: run implementation attempts in isolated workspaces.

Deliverables:

1. Worker graph:
   - load team spec
   - load task context
   - implement
   - save changes
   - regenerate stubs
   - run checks
   - lead review
   - retry up to configured attempt limit
   - produce success/failure report
2. Workspace isolation:
   - branch/worktree per task
   - owned file constraints
   - diff capture
3. Review package:
   - changed files
   - diff
   - tests run
   - logs
   - review notes
   - unresolved concerns

Exit criteria:

1. A worker can complete a small coding task end to end.
2. Failed attempts produce actionable failure reports.
3. Successful attempts produce reviewable diffs and test evidence.

## Phase 7: Review, Merge, and Failure Triage

Status: planned. Phase 7 should build on Phase 6 worker results, engineering-lead reviews, operator decisions, and code-audit/follow-up records to add merge readiness, consistent failure triage, reconciliation proposals, and post-merge validation evidence.

Goal: prevent low-quality or incompatible work from accumulating.

Deliverables:

1. Engineering lead review:
   - diff review
   - test review
   - architecture alignment check
   - file ownership check
   - dependency conflict check
2. Failure triage:
   - missing credentials
   - unclear requirements
   - architecture conflict
   - implementation error
   - test failure
   - tool failure
   - scope too large
   - dependency blocked
3. Merge/reconciliation workflow:
   - merge order
   - conflict detection
   - conflict resolution task generation
   - post-merge test run

Exit criteria:

1. Bad outputs are rejected before merge.
2. Failures are classified consistently.
3. Merge conflicts create explicit remediation tasks.

## Phase 8: Architecture Drift Review

Goal: keep implementation aligned with architectural decisions.

Deliverables:

1. Scheduled drift review every N sprints.
2. Compare recent changes against ADRs.
3. Detect new dependencies, new boundaries, schema changes, and bypassed abstractions.
4. Generate alignment tasks.
5. Allow PM scope review before adding remediation work.

Exit criteria:

1. Drift review produces either "no drift" or concrete remediation tasks.
2. ADRs can be updated when the architecture legitimately changes.

## Phase 9: Benchmarking and Economics

Goal: prove whether the system reduces cost and time on real projects.

Metrics:

1. Task success rate.
2. Attempts per successful task.
3. Human interventions per sprint.
4. Token usage per task.
5. Wall-clock time per task.
6. Merge conflict rate.
7. Regression rate after merge.
8. Test pass rate.
9. Rework rate.
10. Defect escape rate.

Benchmarks:

1. Build a small known app from scratch.
2. Add features to an existing repo.
3. Fix seeded bugs.
4. Perform a refactor with tests.
5. Compare full-code context vs stub-summary context.

Exit criteria:

1. The system demonstrates measurable savings on bounded tasks.
2. Token reduction claims are backed by logs.
3. Quality does not degrade below a human-reviewed baseline.

## Major Risks and Mitigations

| Risk | Severity | Why It Matters | Mitigation |
| --- | --- | --- | --- |
| Scope explosion | High | The development company concept can expand into orchestration, IDE, CI, PM, evals, deployment, security, and app generation all at once. | Define a narrow supervised MVP: requirements, architecture, sprint planning, one worker path, tool executor, review, and audit logs. |
| False autonomy | High | The system may appear confident while producing flawed architecture or code. | Keep human approval gates for requirements, architecture, sprint plans, merges, and risky tools. |
| Poor task decomposition | High | Large or ambiguous tasks cause failed attempts and wasted tokens. | Enforce task size limits, owned-file boundaries, acceptance criteria, and dependency checks. |
| Merge conflicts between agents | High | Parallel workers can overwrite or contradict each other. | Use worktrees/branches, ownership scopes, merge queue, post-merge tests, and conflict-resolution tasks. |
| Context compression loses important details | High | Stub/summary context may omit behavior needed for correct edits. | Include retrieval fallback to full files; version summaries; evaluate compressed vs full-context outcomes. |
| LLM review misses bugs | High | Review agents are not a substitute for tests and static checks. | Require automated tests, linting, type checks, and targeted human review for high-risk changes. |
| Security issues in tool execution | High | Shell, credentials, and generated code can cause damage. | Use allowlists, schema validation, sandboxing, approval gates, audit logs, and least-privilege credentials. |
| Unsafe `eval` or arbitrary connector code | High | Developer-oriented does not make arbitrary execution safe. | Replace eval with typed plugin interfaces, signed/approved connectors, and isolated execution. |
| Benchmark project complexity | Medium | A flashy generated app can distract from whether the development system itself works. | Use benchmark apps only after the orchestration loop is reliable; measure task success, review quality, token cost, and regression rate. |
| Self-modification risk | High | If the system edits its own orchestration code without safeguards, it can break the toolchain that evaluates it. | Require branch isolation, test gates, human approval, rollback paths, and separate stable/control versions of the orchestrator. |
| Token cost assumptions too optimistic | Medium | 10x reduction may not hold across real tasks. | Instrument every task; compare against control runs; optimize based on measured bottlenecks. |
| Language/framework parser gaps | Medium | AST extraction differs across ecosystems. | Support one stack first; add parser adapters incrementally. |
| Architecture drift detection is fuzzy | Medium | ADR violations are not always machine-detectable. | Combine deterministic signals with review prompts and human approval. |
| Vendor/model dependency | Medium | Agent performance and cost depend on external models. | Abstract model providers; track model-specific metrics; keep prompts and evaluations portable. |
| Developer-owned prompt drift | Medium | Prompt/schema edits can preserve superficial markers while weakening role behavior such as sprint decomposition or capability-gap handling. | Treat prompts as tool code: require deterministic static/replay test updates with prompt changes; use live runs only as optional smoke checks. |
| Unclassified LLM failures | Medium | Rate limits, auth problems, malformed output, schema failures, and quality regressions require different responses but can look like generic model failure. | Add a shared LLM error taxonomy in Phase 3; every later phase must reuse it or add new classes with deterministic tests. |
| Long-running workflow reliability | Medium | Interrupted workers and partial state can corrupt progress. | Persist state transitions, make steps idempotent, support resume/cancel/retry. |

## Suggested Timeline

For a focused MVP with one stack and supervised operation:

| Stage | Duration | Outcome |
| --- | --- | --- |
| Phase 0-1 | 2-3 weeks | State model, PM interview, requirements gate. |
| Phase 2-3 | 2-4 weeks | Architecture council, sprint planning, capability gate. |
| Phase 4 | 2-3 weeks | Tool executor, approvals, audit log. |
| Phase 5 | 3-5 weeks | AST stubs, summaries, dependency graph for one language. |
| Phase 6-7 | 4-6 weeks | Worker execution, review, failure triage, merge flow. |
| Phase 8-9 | 3-5 weeks | Drift review, metrics, benchmarks, economic validation. |

Practical MVP estimate: 4-6 months for a small senior team if using existing agent runtimes and workflow infrastructure.

Full platform estimate: 9-18+ months depending on language support, UI depth, reliability requirements, integrations, and production deployment goals.

## Implementation Order

Recommended order:

1. Build the state model and audit trail first.
2. Implement PM interview and requirements gate.
3. Implement architecture and sprint planning as structured artifacts.
4. Add deterministic capability gate.
5. Add shared LLM error classification before model-generated paths expand further.
6. Add tool executor with approvals and locks.
7. Add one coding worker path for small tasks.
8. Add tests/lint/typecheck integration.
9. Add AST stubs and dependency summaries.
10. Add review, failure triage, and merge reconciliation.
11. Add architecture drift review.
12. Add dashboard and benchmark reporting.

Avoid starting with:

1. A complex customer app as the primary deliverable.
2. Multi-agent parallelism before single-worker correctness.
3. Distributed execution before local reliability.
4. Broad language support before one stack works.
5. Unsupervised self-modification.

## Viability Judgment

This is possible as a supervised engineering automation platform. The strongest near-term value is in:

1. Requirements clarification.
2. Architecture and sprint artifact generation.
3. Task decomposition.
4. Context compression.
5. Agent execution auditability.
6. Review and failure triage.

The weakest claim is autonomous delivery of large, high-risk products for a tiny budget. That should be treated as a hypothesis to test with benchmarks after the development program works on smaller controlled tasks.

The right first milestone is: prove that this system can reliably plan, complete, review, and merge bounded tasks in its own codebase with lower context cost and acceptable defect rates.
