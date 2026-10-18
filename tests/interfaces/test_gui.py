from __future__ import annotations

from pathlib import Path

from asec.interfaces.gui import render_dashboard


def test_local_dashboard_is_api_backed_and_contains_no_runtime_commands():
    dashboard = render_dashboard()

    assert "ASEC Control Plane" in dashboard
    assert 'class="app-shell"' in dashboard
    assert 'class="sidebar"' in dashboard
    assert 'class="side-nav"' in dashboard
    assert 'data-perspective="work"' in dashboard
    assert 'data-perspective="approvals"' in dashboard
    assert '<nav class="tabs"' not in dashboard
    assert 'class="run-header"' in dashboard
    assert 'id="run-title"' in dashboard
    assert "Pipeline" in dashboard
    assert "Work Tree" in dashboard
    assert "Needs Your Decision" in dashboard
    assert "Selected Evidence" in dashboard
    assert "Search evidence" in dashboard
    assert "--color-bg: #f3f6fa" in dashboard
    assert "--color-accent: #006fee" in dashboard
    assert 'id="pipeline-progress"' in dashboard
    assert "renderPipeline" in dashboard
    assert "renderApprovals" in dashboard
    assert "renderWorkTree" in dashboard
    assert "renderRunHeader" in dashboard
    assert "renderSelectedEvidence" in dashboard
    assert "openPipelineGraph" in dashboard
    assert "data-pipeline-graph" in dashboard
    assert "toggleTreeNode" in dashboard
    assert "renderTreeRows" in dashboard
    assert "orderTreeRows" in dashboard
    assert "visibleTreeRows" in dashboard
    assert "visible /" in dashboard
    assert "evidence-root" in dashboard
    assert "collapse-button" in dashboard
    assert "formatLocalTime" in dashboard
    assert "filteredEvidence" in dashboard
    assert "recordMeta" in dashboard
    assert "data-node-created" in dashboard
    assert "data-node-updated" in dashboard
    assert "time-cell" in dashboard
    assert "planned total" in dashboard
    assert "ready total" in dashboard
    assert "worker item(s) listed" in dashboard
    assert "Tool request" in dashboard
    assert "Attempt" in dashboard
    assert "evidenceCardsForTab" in dashboard
    assert "Model evidence not exposed" in dashboard
    assert "Tool evidence not exposed" in dashboard
    assert "No visual evidence" in dashboard
    assert "/control-plane/status" in dashboard
    assert "/control-plane/queue" in dashboard
    assert "/control-plane/evidence" in dashboard
    assert "/control-plane/graph" in dashboard
    assert "renderGraph" in dashboard
    assert "graph-select" in dashboard
    assert "/control-plane/benchmarks" in dashboard
    assert "renderBenchmarks" in dashboard
    assert 'id="benchmarks"' in dashboard
    assert 'data-perspective-panel="work"' in dashboard
    assert 'data-perspective-panel="tools"' in dashboard
    assert dashboard.index('<nav class="side-nav"') < dashboard.index('<p id="error"')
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
    assert "queuePath" in dashboard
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
