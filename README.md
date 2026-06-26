# ASEC

ASEC is the Phase 0 control plane for an agent-based software engineering company.

It currently provides local supervised primitives:

1. SQLite-backed project and task state.
2. Audit events and artifact files.
3. Task lifecycle validation.
4. Capability, review, and failure records.
5. Permission classification and path ownership checks.
6. Safe Phase 0 tool execution.
7. Prompt seed registration.
8. A model-client interface with a Codex CLI adapter skeleton.

## Local Usage

```bash
python -m asec init
python -m asec project create --name "ASEC Dogfood" --description "Build Phase 0" --repo-path .
python -m asec prompt register-seeds
python -m asec prompt list
python -m asec pm ask --project-id <project-id>
python -m asec requirements check --project-id <project-id>
python -m asec eval pm static
```

Runtime state is stored in `.asec/`.
