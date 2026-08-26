INSERT_MODEL_INVOCATION_RESULT = """
INSERT INTO model_invocation_results
    (id, project_id, task_id, role, prompt_definition_id, model, exit_code,
     error_class, retryable, resolution_strategy, provider_error_code,
     prompt_ref, output_ref, stderr_ref, token_usage, duration_ms, metadata, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_MODEL_INVOCATION_RESULT_BY_ID = "SELECT * FROM model_invocation_results WHERE id = ?"

SELECT_MODEL_INVOCATION_RESULTS_FILTERED = "SELECT * FROM model_invocation_results {where} ORDER BY created_at"

UPDATE_MODEL_INVOCATION_TOKEN_USAGE = """
UPDATE model_invocation_results
SET token_usage = ?, metadata = ?
WHERE id = ? AND token_usage IS NULL
"""

INSERT_RUNTIME_LOG = """
INSERT INTO runtime_logs
    (id, project_id, task_id, run_id, log_type, node_name, action_type,
     target_type, target_id, status, summary, arguments_summary, payload_ref,
     metadata, started_at, completed_at, duration_ms, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_RUNTIME_LOG_BY_ID = "SELECT * FROM runtime_logs WHERE id = ?"

SELECT_RUNTIME_LOGS_FILTERED = "SELECT * FROM runtime_logs {where} ORDER BY created_at"

SELECT_PROJECT_BY_ID = "SELECT id FROM projects WHERE id = ?"

SELECT_TASK_BY_ID = "SELECT id FROM tasks WHERE id = ?"

INSERT_TRACE_EVENT = """
INSERT INTO trace_events
    (id, event_type, graph_run_id, subgraph_run_id, node_run_id, edge_run_id,
     parent_event_id, project_id, task_id, worker_run_id, worker_team_id,
     worker_team_task_id, model_invocation_id, tool_execution_id, lock_id,
     actor, source, target_type, target_id, status, summary, metadata, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_TRACE_EVENT_BY_ID = "SELECT * FROM trace_events WHERE id = ?"

SELECT_TRACE_EVENTS_FILTERED = "SELECT * FROM trace_events {where} ORDER BY created_at, id"
