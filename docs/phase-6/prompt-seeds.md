# Phase 6 Prompt Seeds

Phase 6 should start deterministic. Prompts become useful after worker run/result and engineering-lead review packages have stable schemas.

## Candidate Prompt Areas

| Prompt Area | Current Status | Phase 6 Use |
| --- | --- | --- |
| Worker implementation plan | Static/replay/live model-call tests and CLI done | Draft a bounded plan from task, acceptance criteria, and ranked context bundle |
| Worker result summary | Static/replay/live model-call tests and CLI done | Summarize changed files, tests, failures, and unresolved questions from deterministic records |
| Engineering-lead implementation review | Static/replay/live model-call tests and CLI done | Review worker result package and recommend accept/request changes/reject/escalate |
| Engineering-lead code audit | Static/replay/live model-call tests and CLI done | Inspect accumulated changes and code intelligence facts for maintainability risks |
| Follow-up task proposal | Static/replay/live model-call tests and CLI done | Convert review/audit findings into proposed task candidates |

## Required Prompt Constraints

Any Phase 6 prompt must:

1. Reference the task ID and worker run ID.
2. Use the Phase 5 context bundle and ranked paths/symbols.
3. Include acceptance criteria and test expectations.
4. Distinguish facts from recommendations.
5. Avoid claiming code behavior not supported by tool/code-intelligence evidence.
6. Return structured output with verdicts, findings, required changes, risks, and follow-up proposals.
7. Reuse Phase 3 model error classification for invocation failures.

## Model-Call Testing Requirements

Before live model use, add deterministic fixtures for:

1. Small implementation plan without approved tool records. Static prompt/output contract, replay model-call tests, live runner support, and live CLI wiring are done for `general_software_engineer.md`; the expected behavior is to avoid inventing changed files or test evidence.
2. Worker result with passing test evidence. Static prompt/output contract, replay model-call tests, live runner support, and live CLI wiring are done.
3. Worker result with missing tests. Engineering-lead worker-review replay coverage is done through `request_changes_missing_tests`.
4. Worker result with ownership boundary concern. Engineering-lead worker-review replay coverage is done through `request_changes_ownership_boundary`.
5. Engineering-lead request-changes review. Static prompt/output contract, replay model-call tests, live runner support, and live CLI wiring are done.
6. Code audit that finds no action needed. Static/replay/live fixture coverage is done.
7. Code audit that proposes cleanup tasks without authorizing edits. Static prompt/output contract, replay model-call tests, live runner support, and live CLI wiring are done.

Current worker replay coverage lives in `tests/model_calls/fixtures/worker/small_reviewable_implementation.json`
with saved valid and invalid replay outputs under `tests/model_calls/records/replay/worker/worker_replay_*.json`.
Operators can run the deterministic worker checks through `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`
and `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`. Live checks can run through `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`.

Current worker-result-summary replay coverage lives in
`tests/model_calls/fixtures/worker_result_summary/passing_worker_result_summary.json`
with saved valid and invalid replay outputs under `tests/model_calls/records/replay/worker_result_summary/worker_result_summary_replay_*.json`.
Operators can run these checks through `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`
and `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`. Live checks can run through
`.venv/bin/pytest tests/model_calls/test_*_model_calls.py`.

Current worker-review replay coverage lives in
`tests/model_calls/fixtures/worker_review/request_changes_missing_tests.json` with saved
valid and invalid replay outputs under `tests/model_calls/records/replay/worker_review/worker_review_replay_*.json`.
Operators can run these checks through `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`
and `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`. Live checks can run through
`.venv/bin/pytest tests/model_calls/test_*_model_calls.py`.

Current code-audit replay coverage lives in
`tests/model_calls/fixtures/code_audit/follow_up_recommended_for_maintainability.json`
and `tests/model_calls/fixtures/code_audit/no_action_needed_for_clean_worker_changes.json`
with saved valid and invalid replay outputs under `tests/model_calls/records/replay/code_audit/code_audit_replay_*.json`.
Operators can run these checks through `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`
and `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`. Live checks can run through
`.venv/bin/pytest tests/model_calls/test_*_model_calls.py`.

Follow-up task proposal static prompt/output validation and replay model-call tests are
done. Current replay coverage lives in `tests/model_calls/fixtures/follow_up/code_audit_to_draft_task.json`
with saved valid and invalid replay outputs under `tests/model_calls/records/replay/follow_up/follow_up_replay_*.json`.
Operators can run these checks through `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`
and `.venv/bin/pytest tests/model_calls/test_*_model_calls.py`. Live checks can run through
`.venv/bin/pytest tests/model_calls/test_*_model_calls.py`.
