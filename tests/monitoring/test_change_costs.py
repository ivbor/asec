import json

from asec.monitoring import change_costs


def test_list_accepted_change_costs_reports_and_filters_no_change_runs(monkeypatch, config):
    runs = [
        {
            "id": "run-change",
            "task_id": "task-1",
            "attempt_number": 2,
            "completed_at": "2026-01-01T00:00:00Z",
            "model_invocation_ids": json.dumps(["invocation-1"]),
            "tool_request_ids": json.dumps(["tool-1"]),
            "result_ref": "result-1",
        },
        {
            "id": "run-analysis",
            "task_id": "task-2",
            "attempt_number": 1,
            "completed_at": "2026-01-01T00:01:00Z",
            "model_invocation_ids": "[]",
            "tool_request_ids": "[]",
            "result_ref": "result-2",
        },
    ]
    monkeypatch.setattr(change_costs, "list_worker_runs", lambda conn, clauses, params: runs)
    monkeypatch.setattr(change_costs, "get_task", lambda conn, task_id: {"title": f"Task {task_id}"})
    monkeypatch.setattr(
        change_costs,
        "get_model_invocation_result",
        lambda conn, invocation_id: {
            "role": "general_software_engineer",
            "metadata": '{"worker_run_id": "run-change", "tool_round": "2"}',
            "token_usage": '{"prompt_tokens": 8, "completion_tokens": 2, "total_tokens": 10}',
        },
    )
    monkeypatch.setattr(change_costs, "get_tool_result", lambda conn, request_id: {"duration_ms": 12})
    monkeypatch.setattr(
        change_costs,
        "_result_payload",
        lambda conn, config, result_ref: {"changed_files": ["src/changed.py"]}
        if result_ref == "result-1"
        else {"changed_files": []},
    )

    report = change_costs.list_accepted_change_costs(object(), config, project_id="project-1")

    assert len(report) == 1
    assert report[0]["accepted_change_id"] == "run-change"
    assert report[0]["total_tokens"] == 10
    assert report[0]["model_tokens_by_phase"] == {"worker_tool_round": 10}
    assert report[0]["tool_duration_ms"] == 12
    assert report[0]["changed_files"] == ["src/changed.py"]

    all_runs = change_costs.list_accepted_change_costs(object(), config, include_no_change=True)
    assert len(all_runs) == 2
    assert all_runs[1]["change_kind"] == "no_code_change_or_missing_evidence"
