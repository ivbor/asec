from __future__ import annotations

from pathlib import Path

from asec.interfaces.gui import render_dashboard


def test_local_dashboard_is_api_backed_and_contains_no_runtime_commands():
    dashboard = render_dashboard()

    assert "ASEC Control Plane" in dashboard
    assert "/control-plane/status" in dashboard
    assert "/control-plane/queue" in dashboard
    assert "/control-plane/evidence" in dashboard
    assert "/control-plane/graph" in dashboard
    assert "renderGraph" in dashboard
    assert "graph-select" in dashboard
    assert "/control-plane/benchmarks" in dashboard
    assert "renderBenchmarks" in dashboard
    assert 'id="benchmarks"' in dashboard
    assert 'data-tab="status"' in dashboard
    assert 'data-tab="controls"' in dashboard
    assert 'data-panel="queue"' in dashboard
    assert dashboard.index('<nav class="tabs"') < dashboard.index('<p id="error"')
    assert "Loading execution graph..." in dashboard
    assert "graph-scope-menu" in dashboard
    assert "scope-details" in dashboard
    assert "selectNodeScope" in dashboard
    assert "request_count" in dashboard
    assert "has-requests" in dashboard
    assert "graph-team-id" in dashboard
    assert "worker_team_id" in dashboard
    assert '"worker-team"' in dashboard
    assert "inspectWork" in dashboard
    assert "runTick" in dashboard
    assert "applyWorkerReview" in dashboard
    assert "applyTeamReview" in dashboard
    assert "applyJobAction" in dashboard
    assert "/control-plane/unblock/async-jobs/" in dashboard
    assert "inspectEvidence" in dashboard
    assert "task-status" in dashboard
    assert "job-status" in dashboard
    assert "queuePath" in dashboard
    assert "queue-next" in dashboard
    assert "evidence-next" in dashboard
    assert "/control-plane/artifacts/" in dashboard
    assert "/control-plane/traces/" in dashboard
    assert "Recent traces" in dashboard
    assert "Accepted changes" in dashboard
    assert "Runtime logs" in dashboard
    assert "fetch(" in dashboard
    assert "CREATE TABLE" not in dashboard


def test_compose_has_local_gui_profile():
    compose = Path("docker-compose.yml").read_text(encoding="utf-8")

    assert "  gui:" in compose
    assert "127.0.0.1:8765:8765" in compose
    assert "      - gui" in compose
    assert "python -m asec api serve" in compose
