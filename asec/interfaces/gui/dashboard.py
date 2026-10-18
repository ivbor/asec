"""Static local dashboard served by the API adapter.

The dashboard deliberately contains presentation and API calls only. Graph
transitions, policy decisions, and persistence remain outside this module.
"""

from __future__ import annotations


_STYLE = """
  <style>
    :root {
      color-scheme: light;
      --color-bg: #f3f6fa;
      --color-shell: #f8fafc;
      --color-surface: #ffffff;
      --color-surface-muted: #eef2f7;
      --color-border: #cfd8e3;
      --color-border-soft: #e5eaf1;
      --color-text: #172033;
      --color-text-muted: #526078;
      --color-accent: #006fee;
      --color-action: #007a70;
      --color-success: #16803c;
      --color-warning: #b7791f;
      --color-danger: #c2410c;
      --color-blocked: #6d28d9;
      --color-info: #0369a1;
      --color-decision-bg: #f2ecff;
      --color-code-bg: #101828;
      --color-code-text: #e5e7eb;
      --shadow-sm: 0 1px 2px rgba(16, 24, 40, 0.07);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    * { box-sizing: border-box; }
    body { margin: 0; background: var(--color-bg); color: var(--color-text); font-size: 14px; line-height: 1.43; }
    button, input, select { font: inherit; }
    button { min-height: 32px; border: 1px solid var(--color-border); border-radius: 6px; background: var(--color-surface); color: var(--color-text); cursor: pointer; }
    button:hover { border-color: var(--color-accent); }
    button:disabled { cursor: not-allowed; opacity: .52; }
    input, select { min-height: 32px; padding: 6px 10px; border: 1px solid var(--color-border); border-radius: 6px; background: var(--color-surface); color: var(--color-text); }
    label { display: grid; gap: 4px; color: var(--color-text-muted); font-size: 12px; }
    h1, h2, h3 { margin: 0; letter-spacing: 0; }
    h1 { font-size: 21px; line-height: 28px; }
    h2 { font-size: 13px; line-height: 18px; text-transform: uppercase; letter-spacing: .04em; }
    h3 { font-size: 15px; line-height: 22px; }
    p { margin: 0; }
    table { width: 100%; border-collapse: collapse; table-layout: fixed; }
    th, td { padding: 10px 14px; border-bottom: 1px solid var(--color-border); text-align: left; vertical-align: middle; overflow-wrap: anywhere; }
    th { background: var(--color-surface-muted); color: var(--color-text-muted); font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; }
    pre { margin: 0; overflow: auto; white-space: pre-wrap; font: 12px/18px ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace; }
    .app-shell { display: grid; grid-template-columns: 238px minmax(0, 1fr); min-height: 100vh; }
    .sidebar { position: sticky; top: 0; height: 100vh; border-right: 1px solid var(--color-border); background: #f8fafc; color: var(--color-text); }
    .brand { display: grid; grid-template-columns: 32px 1fr; gap: 10px; align-items: center; padding: 15px 18px 12px; border-bottom: 1px solid var(--color-border); }
    .brand-mark { display: inline-grid; place-items: center; width: 29px; height: 29px; border-radius: 7px; background: #233251; color: #fff; font-weight: 800; }
    .brand strong { display: block; font-size: 15px; }
    .brand span { display: block; color: var(--color-text-muted); font-size: 12px; }
    .nav-title { padding: 14px 24px 8px; color: var(--color-text-muted); font-size: 11px; font-weight: 700; text-transform: uppercase; }
    .side-nav { display: grid; gap: 4px; padding: 0 12px; }
    .side-nav a { display: grid; grid-template-columns: 22px 1fr auto; align-items: center; gap: 8px; min-height: 37px; padding: 7px 10px; border-radius: 7px; color: var(--color-text); text-decoration: none; }
    .side-nav a[aria-current="page"], .side-nav a:hover { background: #dbeafe; color: #0f4ea8; }
    .nav-icon, .button-icon { display: inline-grid; place-items: center; width: 18px; height: 18px; color: currentColor; }
    .count-chip { min-width: 20px; padding: 1px 6px; border-radius: 999px; background: #ede9fe; color: var(--color-blocked); font-size: 11px; text-align: center; }
    .main-shell { min-width: 0; background: var(--color-shell); }
    .topbar { position: sticky; top: 0; z-index: 3; display: flex; align-items: center; justify-content: space-between; gap: 16px; min-height: 58px; padding: 10px 18px; border-bottom: 1px solid var(--color-border); background: rgba(248, 250, 252, .96); backdrop-filter: blur(10px); }
    .search-box { min-width: 260px; }
    .topbar-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .primary-button { background: var(--color-action); border-color: var(--color-action); color: #ffffff; padding: 0 14px; font-weight: 700; }
    .secondary-button { padding: 0 10px; }
    .icon-button { width: 32px; padding: 0; }
    .content { display: grid; gap: 0; }
    .error { min-height: 20px; padding: 0 72px; color: var(--color-danger); }
    .run-header { padding: 22px 72px 16px; border-bottom: 1px solid var(--color-border); background: var(--color-surface); }
    .run-meta { display: flex; gap: 16px; align-items: center; flex-wrap: wrap; margin-bottom: 8px; color: var(--color-text-muted); font-size: 12px; }
    .run-meta strong { color: var(--color-text); }
    .run-submeta { display: flex; gap: 18px; align-items: center; flex-wrap: wrap; margin-top: 8px; color: var(--color-text-muted); font-size: 13px; }
    .pipeline-panel { padding: 16px 72px 18px; border-bottom: 1px solid var(--color-border); background: var(--color-surface); }
    .pipeline-heading { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; color: var(--color-text-muted); font-size: 12px; }
    .pipeline { display: grid; grid-template-columns: repeat(10, minmax(94px, 1fr)); align-items: start; gap: 0; overflow-x: auto; }
    .stage { position: relative; min-width: 94px; min-height: 72px; padding: 0 8px; border: 0; background: transparent; color: var(--color-text); text-align: left; }
    .stage::before { content: ""; position: absolute; top: 11px; left: 0; right: 0; height: 1px; background: var(--color-border); }
    .stage:first-child::before { left: 12px; }
    .stage:last-child::before { right: calc(100% - 12px); }
    .stage-dot { position: relative; z-index: 1; display: grid; place-items: center; width: 20px; height: 20px; margin-bottom: 8px; border: 1px solid var(--color-border); border-radius: 50%; background: var(--color-surface); color: var(--color-text-muted); font-size: 12px; }
    .stage[data-state="done"] .stage-dot { border-color: var(--color-success); color: var(--color-success); }
    .stage[data-state="active"] .stage-dot { border: 4px solid #b8c5d6; background: #6b778c; }
    .stage[data-state="blocked"] .stage-dot { border-color: var(--color-blocked); color: var(--color-blocked); background: var(--color-decision-bg); }
    .stage strong { display: block; font-size: 12px; }
    .stage span { display: block; color: var(--color-text-muted); font-size: 11px; }
    .workbench { display: grid; grid-template-columns: minmax(0, 1fr) 360px; min-height: 516px; border-bottom: 1px solid var(--color-border); }
    .work-tree { background: var(--color-surface); }
    .workbench-heading { display: flex; align-items: center; justify-content: space-between; min-height: 48px; padding: 0 24px; border-bottom: 1px solid var(--color-border); }
    .workbench-heading p { color: var(--color-text-muted); font-size: 12px; }
    .tree-row { cursor: pointer; }
    .tree-row.is-hidden { display: none; }
    .tree-row:hover { background: #f8fbff; }
    .tree-row[aria-selected="true"] { background: #e5f2ff; box-shadow: inset 3px 0 0 var(--color-accent); }
    .tree-item { display: inline-flex; align-items: center; gap: 8px; min-height: 20px; }
    .collapse-button { display: inline-grid; place-items: center; width: 20px; height: 20px; min-height: 20px; padding: 0; border: 0; background: transparent; color: var(--color-text-muted); }
    .leaf-spacer { width: 20px; height: 20px; }
    .tree-indent-0 { padding-left: 0; }
    .tree-indent-1 { padding-left: 20px; }
    .tree-indent-2 { padding-left: 40px; }
    .tree-indent-3 { padding-left: 60px; }
    .tree-indent-4 { padding-left: 80px; }
    .tree-indent-5 { padding-left: 100px; }
    .type-cell { color: var(--color-text-muted); font-size: 12px; }
    .time-cell { color: var(--color-text-muted); font-size: 12px; white-space: nowrap; }
    .decision-panel { border-left: 1px solid var(--color-border); background: var(--color-surface); }
    .decision-heading { display: flex; align-items: center; justify-content: space-between; min-height: 48px; padding: 0 22px; border-bottom: 1px solid var(--color-border); background: var(--color-decision-bg); color: var(--color-blocked); font-size: 12px; font-weight: 800; text-transform: uppercase; letter-spacing: .04em; }
    .decision-body { display: grid; gap: 18px; padding: 22px; }
    .decision-kicker { color: var(--color-blocked); font-size: 11px; font-weight: 800; text-transform: uppercase; }
    .decision-body h3 { font-size: 16px; }
    .decision-copy { display: grid; gap: 8px; }
    .decision-copy strong { font-size: 13px; }
    .decision-copy p { color: var(--color-text-muted); font-size: 13px; }
    .dependency-box { display: grid; gap: 10px; padding: 12px; border: 1px solid var(--color-border); border-radius: 6px; background: var(--color-surface-muted); }
    .dependency-row { display: flex; justify-content: space-between; gap: 12px; font-size: 12px; }
    .decision-actions { display: flex; gap: 8px; flex-wrap: wrap; }
    .link-button { min-height: auto; padding: 0; border: 0; background: transparent; color: var(--color-accent); font-weight: 700; }
    .evidence-inspector { padding: 16px 72px 28px; background: var(--color-surface); }
    .evidence-header { display: flex; align-items: center; justify-content: space-between; min-height: 32px; margin-bottom: 10px; }
    .evidence-tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--color-border); overflow-x: auto; }
    .evidence-tabs button { min-width: 76px; border: 0; border-bottom: 2px solid transparent; border-radius: 0; background: transparent; color: var(--color-text-muted); }
    .evidence-tabs button[aria-selected="true"] { border-bottom-color: var(--color-accent); color: var(--color-accent); }
    .evidence-detail { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; padding-top: 18px; }
    .evidence-card, .metric { display: grid; gap: 6px; padding: 12px; border: 1px solid var(--color-border); border-radius: 6px; background: #fbfcfe; }
    .evidence-card strong, .metric strong { font-size: 13px; }
    .evidence-card span, .metric span { color: var(--color-text-muted); font-size: 12px; overflow-wrap: anywhere; }
    .tag-row { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 2px; }
    .tag { display: inline-flex; align-items: center; min-height: 20px; padding: 1px 6px; border: 1px solid var(--color-border); border-radius: 5px; background: var(--color-surface-muted); color: var(--color-text-muted); font-size: 11px; }
    .perspective { display: none; padding: 24px 72px; }
    .perspective.active { display: grid; gap: 16px; }
    .panel { min-width: 0; border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-surface); box-shadow: var(--shadow-sm); }
    .panel-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 14px 16px; border-bottom: 1px solid var(--color-border); }
    .panel-header p { color: var(--color-text-muted); font-size: 12px; }
    .panel-body { padding: 16px; }
    .status-dot { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }
    .status-dot::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--color-info); }
    .status-dot[data-status*="blocked"]::before, .status-dot[data-status*="approval"]::before, .status-dot[data-status*="waiting"]::before { background: var(--color-blocked); }
    .status-dot[data-status*="failed"]::before { background: var(--color-danger); }
    .status-dot[data-status*="review"]::before, .status-dot[data-status*="queued"]::before { background: var(--color-warning); }
    .status-dot[data-status*="accepted"]::before, .status-dot[data-status*="complete"]::before, .status-dot[data-status*="done"]::before { background: var(--color-success); }
    .benchmark-grid, .evidence-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; }
    .form-grid { display: flex; align-items: end; gap: 8px; flex-wrap: wrap; }
    .inspector-output, .log-output { min-height: 160px; padding: 12px; border-radius: 6px; background: var(--color-code-bg); color: var(--color-code-text); }
    .graph-toolbar { display: flex; gap: 8px; align-items: end; flex-wrap: wrap; }
    .graph-requests { margin: 10px 0 0; padding-left: 18px; color: var(--color-text-muted); }
    .graph-scope { display: flex; gap: 6px; margin: 12px 0; flex-wrap: wrap; }
    .graph-scope button { padding: 0 9px; background: var(--color-surface-muted); color: var(--color-text); border-color: var(--color-border); }
    .graph-scope button[aria-current="page"] { background: var(--color-accent); color: white; border-color: var(--color-accent); }
    .scope-details { min-height: 86px; margin-top: 12px; padding: 12px; border-left: 4px solid var(--color-accent); border-radius: 6px; background: #f8fbff; }
    .scope-details h3 { margin-bottom: 6px; }
    .scope-details p { margin: 5px 0; }
    #graph { width: 100%; min-height: 300px; border: 1px solid var(--color-border); border-radius: 6px; background: #fbfcfd; }
    #graph text { font: 12px ui-sans-serif, system-ui, sans-serif; fill: var(--color-text); }
    #graph .graph-node { cursor: pointer; }
    #graph .graph-node rect { fill: white; stroke: #52758a; stroke-width: 1.5; }
    #graph .graph-node.subgraph rect { fill: #e7f5f2; stroke: var(--color-action); }
    #graph .graph-node.has-requests rect { fill: #f4edff; stroke: var(--color-blocked); stroke-width: 2; }
    #graph .graph-edge { stroke: #9ba8b2; stroke-width: 1.5; marker-end: url(#arrow); }
    #graph .graph-edge.has-requests { stroke: var(--color-blocked); stroke-width: 2.5; }
    @media (max-width: 1179px) {
      .app-shell { grid-template-columns: 72px minmax(0, 1fr); }
      .brand { grid-template-columns: 1fr; justify-items: center; padding-inline: 8px; }
      .brand div:not(.brand-mark), .nav-title, .side-nav a span:nth-child(2), .count-chip { display: none; }
      .side-nav a { grid-template-columns: 1fr; justify-items: center; }
      .run-header, .pipeline-panel, .evidence-inspector, .perspective { padding-inline: 24px; }
      .workbench { grid-template-columns: 1fr; }
      .decision-panel { border-left: 0; border-top: 1px solid var(--color-border); }
      .evidence-detail { grid-template-columns: 1fr; }
    }
    @media (max-width: 767px) {
      .app-shell { display: block; }
      .sidebar { position: static; height: auto; }
      .side-nav { grid-template-columns: repeat(3, minmax(0, 1fr)); }
      .topbar { position: static; align-items: stretch; flex-direction: column; }
      .topbar-actions { align-items: stretch; }
      .search-box { min-width: 0; width: 100%; }
      .run-header, .pipeline-panel, .evidence-inspector, .perspective { padding-inline: 12px; }
      th, td { min-width: 120px; }
    }
  </style>
"""


_BODY = """
<body>
<div class="app-shell">
  <aside class="sidebar" aria-label="Local control plane navigation">
    <div class="brand"><div class="brand-mark">A</div><div><strong>ASEC</strong><span>Local Control Plane</span></div></div>
    <div class="nav-title">Workspace</div>
    <nav class="side-nav">
      <a href="#work" data-perspective="work" aria-current="page"><span class="nav-icon">⌁</span><span>Work</span></a>
      <a href="#approvals" data-perspective="approvals"><span class="nav-icon">◇</span><span>Approvals</span><span id="approval-count" class="count-chip">0</span></a>
      <a href="#tools" data-perspective="tools"><span class="nav-icon">⌘</span><span>Tools</span></a>
      <a href="#evidence-view" data-perspective="evidence"><span class="nav-icon">□</span><span>Evidence</span></a>
      <a href="#benchmarks" data-perspective="benchmarks"><span class="nav-icon">◜</span><span>Benchmarks</span></a>
      <a href="#settings" data-perspective="settings"><span class="nav-icon">⚙</span><span>Settings</span></a>
    </nav>
  </aside>
  <main class="main-shell">
    <header class="topbar">
      <form id="scope" class="topbar-actions">
        <label>Project ID <input id="project" name="project_id" placeholder="optional"></label>
        <input class="search-box" id="evidence-search" placeholder="Search evidence">
        <select id="decision-filter" aria-label="Decision filter"><option value="">All statuses</option><option value="needs_approval">Needs Approval</option><option value="blocked">Blocked</option><option value="failed">Failed</option></select>
        <button class="secondary-button">Refresh</button>
      </form>
      <div class="topbar-actions">
        <button class="icon-button" id="graph-refresh" title="Refresh" type="button">↻</button>
        <button class="primary-button" id="tick-top" type="button"><span class="button-icon">▶</span> Resume</button>
      </div>
    </header>
    <div class="content">
      <p id="error" class="error" role="alert"></p>
      <section id="work" data-perspective-panel="work">
        <section class="run-header">
          <div class="run-meta"><strong id="run-state">Loading</strong><span id="run-id">RUN local</span></div>
          <h1 id="run-title">Loading local work...</h1>
          <div class="run-submeta"><span id="run-stage">Stage: Loading</span><span id="run-event">Last event: loading</span><span id="updated">Loading execution graph...</span></div>
        </section>
        <section class="pipeline-panel">
          <div class="pipeline-heading"><h2>Pipeline</h2><span id="pipeline-note">Current stage loading</span></div>
          <div id="pipeline-progress" class="pipeline" aria-label="Pipeline progression"></div>
        </section>
        <section class="workbench">
          <div class="work-tree">
            <div class="workbench-heading"><h2>Work Tree</h2><p id="work-tree-count">0 nodes</p></div>
            <table>
              <thead><tr><th style="width: 44%">Item</th><th>Type</th><th>Status</th><th>Created</th><th>Updated</th></tr></thead>
              <tbody id="work-tree-body"></tbody>
            </table>
          </div>
          <aside class="decision-panel" id="approvals">
            <div class="decision-heading"><span>△ Needs Your Decision</span><span id="decision-count">0 pending</span></div>
            <div id="decision-body" class="decision-body"></div>
          </aside>
        </section>
        <section class="evidence-inspector">
          <div class="evidence-header"><h2>Selected Evidence</h2><p id="selected-evidence-context">No node selected</p></div>
          <div class="evidence-tabs" role="tablist">
            <button type="button" data-evidence-tab="summary" aria-selected="true">Summary</button>
            <button type="button" data-evidence-tab="trace">Trace</button>
            <button type="button" data-evidence-tab="model">Model</button>
            <button type="button" data-evidence-tab="tool">Tool</button>
            <button type="button" data-evidence-tab="artifact">Artifact</button>
            <button type="button" data-evidence-tab="logs">Logs</button>
            <button type="button" data-evidence-tab="diff">Diff</button>
            <button type="button" data-evidence-tab="visual">Visual</button>
          </div>
          <div id="selected-evidence" class="evidence-detail"></div>
        </section>
      </section>
      <section class="perspective" data-perspective-panel="approvals">
        <section class="panel"><div class="panel-header"><div><h2>Approvals</h2><p>Pending and historical human decisions.</p></div></div><div class="panel-body"><div id="approval-list" class="evidence-grid"></div></div></section>
      </section>
      <section class="perspective" data-perspective-panel="tools" id="tools">
        <section class="panel"><div class="panel-header"><div><h2>Tools</h2><p>Allowlist, registered tools, approved capabilities, and dependency graph.</p></div></div><div class="panel-body"><div id="tool-dependencies" class="evidence-grid"></div></div></section>
      </section>
      <section class="perspective" data-perspective-panel="evidence" id="evidence-view">
        <section class="panel"><div class="panel-header"><div><h2>Evidence</h2><p>Traces, runtime logs, artifacts, and accepted-change records.</p></div></div><div class="panel-body"><div id="evidence">Loading...</div><p><button id="evidence-prev" disabled>Previous</button> <button id="evidence-next" disabled>Next</button></p></div></section>
      </section>
      <section class="perspective" data-perspective-panel="benchmarks" id="benchmarks-view">
        <section class="panel"><div class="panel-header"><div><h2>Benchmarks</h2><p>Local benchmark and model-selection summary.</p></div></div><div class="panel-body"><div id="benchmarks" class="benchmark-grid"></div></div></section>
      </section>
      <section class="perspective" data-perspective-panel="settings" id="settings">
        <section class="panel"><div class="panel-header"><div><h2>Settings</h2><p>Local-only diagnostics. Auth, RBAC, organizations, and billing stay outside the local core.</p></div></div><div class="panel-body"><div class="benchmark-grid"><div class="metric"><strong>SQLite</strong><span>Default local storage</span></div><div class="metric"><strong>Localhost/LAN</strong><span>Trusted operator boundary</span></div><div class="metric"><strong>Tools</strong><span>Approval-gated execution</span></div></div></div></section>
      </section>
      <section class="perspective" data-perspective-panel="debug">
        <section class="panel" id="runs">
          <div class="panel-header"><div><h2>Execution Graph</h2><p>Graph and worker-team scope inspection.</p></div></div>
          <div class="panel-body">
            <div class="graph-toolbar"><label>Graph <select id="graph-select"><option value="main">Main graph</option><option value="pm_interview">PM interview</option><option value="architecture_council">Architecture council</option><option value="sprint_planning">Sprint planning</option><option value="worker_team_task">Worker team task</option></select></label><label>Worker team ID <input id="graph-team-id" placeholder="for worker-team scope"></label></div>
            <div id="graph-scope-menu" class="graph-scope" aria-label="Graph scope"></div>
            <div id="scope-details" class="scope-details">Select a graph node to inspect its role, requests, and available next views.</div>
            <svg id="graph" viewBox="0 0 1000 360" role="img" aria-label="Execution graph"></svg>
            <ul id="graph-requests" class="graph-requests"></ul>
          </div>
        </section>
        <section class="panel" id="tasks">
          <div class="panel-header"><div><h2>Inspect Work</h2><p>Task and worker-team detail inspector.</p></div></div>
          <div class="panel-body"><form id="inspect" class="form-grid"><label>Task or team ID <input id="inspect-id" required></label><label>Type <select id="inspect-type"><option value="task">Task</option><option value="worker-team">Worker team</option></select></label><button class="primary-button">Inspect</button></form><pre id="details" class="inspector-output">Select a task or worker team to inspect.</pre></div>
        </section>
        <section class="panel">
          <div class="panel-header"><div><h2>Inspect Evidence</h2><p>Open artifact or trace details.</p></div></div>
          <div class="panel-body"><form id="evidence-inspect" class="form-grid"><label>Evidence ID <input id="evidence-id" required></label><label>Type <select id="evidence-type"><option value="artifact">Artifact</option><option value="trace">Trace</option></select></label><label><input id="include-preview" type="checkbox"> Include artifact preview</label><button class="primary-button">Inspect Evidence</button></form><pre id="evidence-details" class="inspector-output">Select an artifact or trace to inspect.</pre></div>
        </section>
        <section class="panel" id="workers">
          <div class="panel-header"><div><h2>Control Actions</h2><p>Safe local actions routed through application services.</p></div></div>
          <div class="panel-body">
            <form id="tick" class="form-grid"><button class="primary-button">Run Tick</button></form>
            <form id="worker-review" class="form-grid"><label>Worker run ID <input id="worker-run-id" required></label><button class="primary-button">Apply Safe Review</button></form>
            <form id="team-review" class="form-grid"><label>Worker team ID <input id="team-id" required></label><label>Decision <select id="team-decision"><option value="">Use recommendation</option><option value="accept">Accept</option><option value="retry_some">Retry selected</option><option value="retry_all">Retry all</option></select></label><button class="primary-button">Apply Team Review</button></form>
            <form id="job-control" class="form-grid"><label>Dispatch job ID <input id="job-id" required></label><label>Action <select id="job-action"><option value="retry">Retry failed</option><option value="recover">Recover running</option><option value="abandon">Abandon</option></select></label><label>Reason <input id="job-reason" placeholder="required for recover or abandon"></label><button class="primary-button">Apply Job Action</button></form>
            <pre id="action-result" class="log-output"></pre>
          </div>
        </section>
      </section>
    </div>
  </main>
</div>
"""


_SCRIPT = """
<script>
const pipelineStages = [
  ["intake", "Intake"], ["pm", "PM"], ["architecture", "Architecture"],
  ["planning", "Planning"], ["dispatch", "Dispatch"], ["workers", "Workers"],
  ["review", "Review"], ["validation", "Validation"], ["repair", "Repair"], ["done", "Done"]
];
let queueOffset = 0;
let evidenceOffset = 0;
let latestEvidence = {};
let selectedNode = null;
let workTreeRows = [];
const collapsedNodes = new Set();
const queuePageSize = 50;
const evidencePageSize = 8;
const project = () => document.getElementById("project").value.trim();
const scoped = (path) => { const id = project(); return id ? `${path}${path.includes("?") ? "&" : "?"}project_id=${encodeURIComponent(id)}` : path; };
const queuePath = () => { const params = new URLSearchParams({ limit: String(queuePageSize), offset: String(queueOffset) }); return `/control-plane/queue?${params}`; };
const evidencePath = () => `/control-plane/evidence?limit=${evidencePageSize}&offset=${evidenceOffset}`;
const escapeHtml = (value) => String(value ?? "").replace(/[&<>\"]/g, (char) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'\"':"&quot;"}[char]));
const statusClass = (value) => escapeHtml(String(value || "unknown").toLowerCase().replace(/\\s+/g, "_"));
function formatLocalTime(value) {
  if (!value) return "";
  const normalized = String(value).endsWith("Z") || /[+-]\\d\\d:?\\d\\d$/.test(String(value)) ? String(value) : `${value}Z`;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString([], { year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}
function recordTime(record) {
  return record?.created_at || record?.updated_at || record?.completed_at || record?.submitted_at || record?.started_at || "";
}
function sortNewest(records) {
  return [...(records || [])].sort((left, right) => new Date(recordTime(right) || 0) - new Date(recordTime(left) || 0));
}
function nodeMatchId(node) {
  return String(node?.id || "").replace(/^(trace|artifact|request):/, "").replace(/:(attempt|review)$/, "");
}
function recordMatchesNode(record, node) {
  if (!node || node.id === "top") return true;
  const id = nodeMatchId(node);
  const taskId = String(node.taskId || "");
  return [record.id, record.task_id, record.worker_run_id, record.worker_team_id, record.worker_team_task_id, record.run_id, record.tool_execution_id, record.model_invocation_id, record.target_id].some((value) => String(value || "") === id || (taskId && String(value || "") === taskId));
}
function filteredEvidence(records, node) {
  const matching = sortNewest(records).filter((record) => recordMatchesNode(record, node));
  return matching.length ? matching : sortNewest(records);
}

async function refresh() {
  const error = document.getElementById("error"); error.textContent = "";
  try {
    const graphResponse = await loadGraph();
    if (!graphResponse.ok) throw new Error("Execution graph request failed");
    const graphPayload = await graphResponse.json();
    renderGraph(graphPayload);
    const responses = await Promise.all([
      fetch(scoped("/control-plane/status")),
      fetch(scoped(queuePath())),
      fetch(scoped(evidencePath())),
      fetch(scoped("/control-plane/benchmarks"))
    ]);
    const [statusResponse, queueResponse, evidenceResponse, benchmarkResponse] = responses;
    if (!statusResponse.ok || !queueResponse.ok || !evidenceResponse.ok || !benchmarkResponse.ok) throw new Error("Some secondary control-plane data could not be loaded");
    const status = (await statusResponse.json()).status;
    const queue = await queueResponse.json();
    const evidence = await evidenceResponse.json();
    latestEvidence = evidence;
    renderRunHeader(status, queue, graphPayload.requests || []);
    renderPipeline(status, queue);
    renderWorkTree(status, queue, graphPayload.requests || [], evidence);
    renderApprovals(queue, graphPayload.requests || []);
    renderEvidence(evidence);
    renderBenchmarks(await benchmarkResponse.json());
    renderTools(graphPayload.requests || []);
    document.getElementById("updated").textContent = `Updated ${new Date().toLocaleTimeString()}`;
  } catch (cause) { error.textContent = cause.message; }
}

function allQueueRows(queue) {
  const rows = [];
  for (const item of queue.tasks || []) rows.push({ type: "Task", id: item.id, title: item.title, status: item.status, created: item.created_at, updated: item.updated_at, inspectType: "task", depth: 2 });
  for (const item of queue.worker_runs || []) rows.push({ type: "Worker run", id: item.id, title: item.task_title || item.id, status: item.status, created: item.started_at, updated: item.completed_at || item.submitted_at || item.started_at, inspectType: "", depth: 3 });
  for (const item of queue.worker_team_reviews || []) rows.push({ type: "Worker team", id: item.worker_team_id || item.id, title: item.task_title || item.worker_team_id || item.id, status: item.status || "needs_review", created: item.started_at, updated: item.updated_at || item.completed_at || item.created_at, inspectType: "worker-team", depth: 3 });
  for (const item of queue.async_dispatch_jobs || []) rows.push({ type: "Dispatch job", id: item.id, title: item.id, status: item.status, created: item.created_at, updated: item.completed_at || item.started_at || item.created_at, inspectType: "", depth: 2 });
  return rows;
}

function decisionItems(queue, requests) {
  const items = [];
  for (const request of requests || []) items.push({ kind: "Graph request", title: request.summary || request.node, node: request.node, status: "needs approval", body: request.summary, count: request.count, id: request.node });
  for (const item of queue.worker_team_reviews || []) items.push({ kind: "Worker review", title: item.task_title || item.worker_team_id || "Worker team review", node: item.worker_team_id || item.id, status: item.status || "needs review", body: "Worker team review decision is waiting.", id: item.worker_team_id || item.id });
  for (const item of queue.async_dispatch_jobs || []) {
    if (item.status === "failed" || item.status === "running") items.push({ kind: "Dispatch recovery", title: `Dispatch ${item.status}`, node: item.id, status: item.status, body: "Dispatch job may need retry, recover, or abandon action.", id: item.id });
  }
  return items;
}

function renderRunHeader(status, queue, requests) {
  const rows = allQueueRows(queue);
  const decisions = decisionItems(queue, requests);
  const current = rows.find((row) => /blocked|review|failed|running|queued|ready/i.test(row.status || "")) || rows[0];
  const state = decisions.length ? "Needs Approval" : current ? (current.status || "Running") : "Idle";
  const title = current?.title || "No active local run";
  document.getElementById("run-state").innerHTML = `<span class="status-dot" data-status="${statusClass(state)}">${escapeHtml(state)}</span>`;
  document.getElementById("run-id").textContent = project() ? `PROJECT ${project()}` : "RUN local";
  document.getElementById("run-title").textContent = title;
  document.getElementById("run-stage").textContent = `Stage: ${decisions.length ? "Tool or review decision" : inferCurrentStage(status, queue)}`;
  document.getElementById("run-event").textContent = current ? `Last event: ${current.type} ${current.status || ""}${current.updated ? ` · ${formatLocalTime(current.updated)}` : ""}` : "Last event: waiting for work";
}

function inferCurrentStage(status, queue) {
  if (Number(status.worker_results_needing_review || 0)) return "Review";
  if ((queue.worker_runs || []).length || (queue.worker_team_reviews || []).length) return "Workers";
  if ((queue.async_dispatch_jobs || []).length || Number(status.ready_tasks || 0)) return "Dispatch";
  if (Number(status.pending_code_audit_triggers || 0)) return "Validation";
  if (Number(status.accepted_worker_runs || 0)) return "Done";
  if (Number(status.planned_tasks || 0)) return "Planning";
  return "Intake";
}

function renderPipeline(status, queue) {
  const decisions = Number(status.failed_async_dispatch_jobs || 0) + Number(status.worker_results_needing_review || 0);
  const accepted = Number(status.accepted_worker_runs || 0);
  const planned = Number(status.planned_tasks || 0);
  const ready = Number(status.ready_tasks || 0);
  const workers = (queue.worker_runs || []).length + (queue.worker_team_reviews || []).length;
  const stageState = {
    intake: planned || ready || workers || accepted ? "done" : "active",
    pm: planned || ready || workers || accepted ? "done" : "idle",
    architecture: planned || ready || workers || accepted ? "done" : "idle",
    planning: planned ? "done" : "idle",
    dispatch: decisions ? "blocked" : ready ? "active" : accepted ? "done" : "idle",
    workers: decisions ? "blocked" : workers ? "active" : accepted ? "done" : "idle",
    review: Number(status.worker_results_needing_review || 0) ? "blocked" : accepted ? "done" : "idle",
    validation: Number(status.pending_code_audit_triggers || 0) ? "active" : accepted ? "done" : "idle",
    repair: Number(status.failed_async_dispatch_jobs || 0) ? "blocked" : "idle",
    done: accepted ? "active" : "idle"
  };
  document.getElementById("pipeline-note").textContent = `Current stage: ${inferCurrentStage(status, queue)}`;
  document.getElementById("pipeline-progress").innerHTML = pipelineStages.map(([key, label]) => {
    const state = stageState[key] || "idle";
    const mark = state === "done" ? "✓" : state === "blocked" ? "!" : "";
    const graph = key === "pm" ? "pm_interview" : key === "architecture" ? "architecture_council" : key === "planning" ? "sprint_planning" : key === "workers" ? "worker_team_task" : "main";
    return `<button type="button" class="stage" data-state="${state}" data-pipeline-graph="${graph}"><span class="stage-dot">${mark}</span><strong>${escapeHtml(label)}</strong><span>${escapeHtml(state)}</span></button>`;
  }).join("");
  document.querySelectorAll("[data-pipeline-graph]").forEach((stage) => stage.addEventListener("click", () => openPipelineGraph(stage.dataset.pipelineGraph)));
}

function renderWorkTree(status, queue, requests, evidence) {
  const rows = [];
  const queueRows = allQueueRows(queue);
  const topTitle = queueRows[0]?.title || "Local control-plane work";
  const listedPlanned = (queue.tasks || []).filter((item) => item.status === "planned");
  const listedDispatchTasks = (queue.tasks || []).filter((item) => item.status !== "planned");
  const listedWorkerItems = [...(queue.worker_team_reviews || []), ...(queue.worker_runs || [])];
  rows.push({ id: "top", parentId: "", title: topTitle, type: "Top-level task", status: queueRows[0]?.status || "Idle", depth: 0 });
  rows.push({ id: "plan", parentId: "top", title: `${status.planned_tasks || 0} planned total (${listedPlanned.length} listed)`, type: "Planning", status: Number(status.planned_tasks || 0) ? "Active" : "Idle", depth: 1 });
  rows.push({ id: "dispatch", parentId: "top", title: `${status.ready_tasks || 0} ready total (${listedDispatchTasks.length} listed)`, type: "Dispatch", status: Number(status.ready_tasks || 0) ? "Active" : "Idle", depth: 1 });
  rows.push({ id: "workers-root", parentId: "top", title: `${listedWorkerItems.length} worker item(s) listed`, type: "Workers", status: listedWorkerItems.length ? "Active" : "Idle", depth: 1 });
  rows.push({ id: "evidence-root", parentId: "top", title: "Evidence", type: "Evidence group", status: "Available", depth: 1 });
  const taskIds = new Set();
  for (const item of queue.tasks || []) {
    taskIds.add(item.id);
    const parentId = item.status === "planned" ? "plan" : "dispatch";
    rows.push({ id: item.id, parentId, title: item.title, type: "Engineering task", status: item.status, depth: 2, inspectType: "task", taskId: item.id, created: item.created_at, updated: item.updated_at });
  }
  for (const item of queue.worker_team_reviews || []) {
    const parentId = taskIds.has(item.task_id) ? item.task_id : "workers-root";
    rows.push({ id: item.id, parentId, title: item.task_title || item.id, type: "Worker team", status: item.status, depth: 3, inspectType: "worker-team", taskId: item.task_id, updated: item.completed_at });
    rows.push({ id: `${item.id}:attempt`, parentId: item.id, title: item.last_decision ? `Last decision: ${item.last_decision}` : "Team attempt", type: "Attempt", status: item.status, depth: 4, taskId: item.task_id, updated: item.completed_at });
    rows.push({ id: `${item.id}:review`, parentId: item.id, title: item.recommended_action || "Parent review", type: "Review", status: item.last_decision || "Needs review", depth: 4, taskId: item.task_id, updated: item.completed_at });
  }
  for (const item of queue.worker_runs || []) {
    const parentId = taskIds.has(item.task_id) ? item.task_id : "workers-root";
    rows.push({ id: item.id, parentId, title: item.task_title || item.id, type: "Worker run", status: item.status, depth: 3, taskId: item.task_id, created: item.started_at, updated: item.completed_at || item.submitted_at || item.started_at });
    rows.push({ id: `${item.id}:attempt`, parentId: item.id, title: item.result_ref || "Worker attempt", type: "Attempt", status: item.status, depth: 4, taskId: item.task_id, created: item.started_at, updated: item.completed_at || item.submitted_at || item.started_at });
    rows.push({ id: `${item.id}:review`, parentId: item.id, title: item.review_verdict || "Review pending", type: "Review", status: item.review_verdict || item.status, depth: 4, taskId: item.task_id, updated: item.completed_at || item.submitted_at });
  }
  for (const item of queue.async_dispatch_jobs || []) rows.push({ id: item.id, parentId: "dispatch", title: item.id, type: "Dispatch job", status: item.status, depth: 2, created: item.created_at, updated: item.completed_at || item.started_at || item.created_at });
  for (const request of requests || []) rows.push({ id: `request:${request.node}`, parentId: "dispatch", title: request.summary || request.node, type: "Tool request", status: "Waiting", depth: 3 });
  for (const artifact of sortNewest(evidence.artifacts || []).slice(0, 6)) rows.push({ id: `artifact:${artifact.id}`, parentId: "evidence-root", title: artifact.artifact_type, type: "Artifact", status: "Available", depth: 2, taskId: artifact.task_id, created: artifact.created_at, updated: artifact.created_at });
  for (const trace of sortNewest(evidence.traces || []).slice(0, 6)) rows.push({ id: `trace:${trace.id}`, parentId: "evidence-root", title: trace.summary || trace.event_type, type: "Trace", status: trace.event_type || "Recorded", depth: 2, taskId: trace.task_id, created: trace.created_at, updated: trace.created_at });
  const selectedId = selectedNode?.id && rows.some((row) => row.id === selectedNode.id) ? selectedNode.id : rows.find((row) => /waiting|blocked|review|failed|running/i.test(row.status || ""))?.id || rows[0].id;
  workTreeRows = orderTreeRows(rows);
  renderTreeRows(selectedId);
  const selectedRow = document.querySelector(`.tree-row[data-node-id="${CSS.escape(selectedId)}"]`);
  if (selectedRow) selectWorkNode(selectedRow.dataset, false);
}

function orderTreeRows(rows) {
  const children = new Map();
  for (const row of rows) {
    const parentId = row.parentId || "";
    if (!children.has(parentId)) children.set(parentId, []);
    children.get(parentId).push(row);
  }
  const ordered = [];
  const visit = (row, depth) => {
    ordered.push({ ...row, depth });
    for (const child of children.get(row.id) || []) visit(child, depth + 1);
  };
  for (const root of children.get("") || []) visit(root, 0);
  return ordered;
}

function visibleTreeRows() {
  const visible = [];
  const collapsedAncestors = new Set();
  for (const row of workTreeRows) {
    if (row.parentId && collapsedAncestors.has(row.parentId)) {
      collapsedAncestors.add(row.id);
      continue;
    }
    visible.push(row);
    if (collapsedNodes.has(row.id)) collapsedAncestors.add(row.id);
  }
  return visible;
}

function toggleTreeNode(id) {
  if (collapsedNodes.has(id)) collapsedNodes.delete(id);
  else collapsedNodes.add(id);
  renderTreeRows(selectedNode?.id || "top");
}

function renderTreeRows(selectedId) {
  const visibleRows = visibleTreeRows();
  const visibleSelectedId = visibleRows.some((row) => row.id === selectedId) ? selectedId : visibleRows[0]?.id || "";
  document.getElementById("work-tree-count").textContent = `${visibleRows.length} visible / ${workTreeRows.length} nodes`;
  document.getElementById("work-tree-body").innerHTML = visibleRows.map((row) => {
    const hasChildren = workTreeRows.some((candidate) => candidate.parentId === row.id);
    const toggle = hasChildren ? `<button type="button" class="collapse-button" data-collapse-id="${escapeHtml(row.id)}" aria-label="Toggle ${escapeHtml(row.title)}">${collapsedNodes.has(row.id) ? "+" : "-"}</button>` : `<span class="leaf-spacer"></span>`;
    return `<tr class="tree-row" data-node-id="${escapeHtml(row.id)}" data-node-title="${escapeHtml(row.title)}" data-node-type="${escapeHtml(row.type)}" data-node-status="${escapeHtml(row.status)}" data-node-created="${escapeHtml(row.created || "")}" data-node-updated="${escapeHtml(row.updated || "")}" data-node-task-id="${escapeHtml(row.taskId || "")}" data-parent-id="${escapeHtml(row.parentId || "")}" data-inspect-kind="${escapeHtml(row.inspectType || "")}" aria-selected="${String(visibleSelectedId === row.id)}"><td><span class="tree-item tree-indent-${Math.min(row.depth || 0, 5)}">${toggle}<strong>${escapeHtml(row.title)}</strong></span></td><td class="type-cell">${escapeHtml(row.type)}</td><td><span class="status-dot" data-status="${statusClass(row.status)}">${escapeHtml(row.status)}</span></td><td class="time-cell">${escapeHtml(formatLocalTime(row.created))}</td><td class="time-cell">${escapeHtml(formatLocalTime(row.updated))}</td></tr>`;
  }).join("");
  document.querySelectorAll(".tree-row").forEach((row) => row.addEventListener("click", () => selectWorkNode(row.dataset)));
  document.querySelectorAll("[data-collapse-id]").forEach((button) => button.addEventListener("click", (event) => { event.stopPropagation(); toggleTreeNode(button.dataset.collapseId); }));
  const selectedRow = document.querySelector(`.tree-row[data-node-id="${CSS.escape(visibleSelectedId)}"]`);
  if (selectedRow) selectWorkNode(selectedRow.dataset, false);
}

function selectWorkNode(dataset, updateSelection = true) {
  selectedNode = { id: dataset.nodeId, title: dataset.nodeTitle, type: dataset.nodeType, status: dataset.nodeStatus, created: dataset.nodeCreated, updated: dataset.nodeUpdated, taskId: dataset.nodeTaskId };
  if (updateSelection) {
    document.querySelectorAll(".tree-row").forEach((row) => row.setAttribute("aria-selected", String(row.dataset.nodeId === dataset.nodeId)));
  }
  renderSelectedEvidence();
}

function renderSelectedEvidence(tab = "summary") {
  const node = selectedNode || { title: "No node selected", type: "None", status: "Idle" };
  const totalRecords = filteredEvidence(latestEvidence.traces || [], node).length + filteredEvidence(latestEvidence.artifacts || [], node).length + filteredEvidence(latestEvidence.runtime_logs || [], node).length;
  document.getElementById("selected-evidence-context").textContent = `${node.title} · ${totalRecords} related/global records`;
  document.querySelectorAll("[data-evidence-tab]").forEach((button) => button.setAttribute("aria-selected", String(button.dataset.evidenceTab === tab)));
  const cards = evidenceCardsForTab(tab, node);
  document.getElementById("selected-evidence").innerHTML = cards.map(([title, body, meta]) => `<div class="evidence-card"><strong>${escapeHtml(title)}</strong><span>${escapeHtml(body)}</span><span>${escapeHtml(meta)}</span></div>`).join("");
}

function evidenceCardsForTab(tab, node) {
  const traces = filteredEvidence(latestEvidence.traces || [], node);
  const artifacts = filteredEvidence(latestEvidence.artifacts || [], node);
  const logs = filteredEvidence(latestEvidence.runtime_logs || [], node);
  const costs = filteredEvidence(latestEvidence.accepted_change_costs || [], node);
  const visualArtifacts = artifacts.filter((item) => /screenshot|visual|heatmap|browser|image/i.test(item.artifact_type || item.content_ref || ""));
  const nodeTags = `status: ${node.status || "unknown"}${node.taskId ? ` · task: ${node.taskId}` : ""}${node.created ? ` · created: ${formatLocalTime(node.created)}` : ""}${node.updated ? ` · updated: ${formatLocalTime(node.updated)}` : ""}`;
  const base = [["Selected node", `${node.type}: ${node.title}`, nodeTags]];
  if (tab === "summary") {
    return base.concat([
      ["Trace records", `${traces.length} related/global trace record(s)`, recordMeta(traces[0])],
      ["Artifacts", `${artifacts.length} related/global artifact record(s)`, recordMeta(artifacts[0])],
      ["Logs", `${logs.length} related/global runtime log record(s)`, recordMeta(logs[0])],
    ]);
  }
  if (tab === "trace") return traces.length ? traces.slice(0, 6).map((item) => [item.event_type || "Trace", item.summary || item.id, recordMeta(item)]) : [["No trace records", "The evidence API returned no matching traces for the selected node.", nodeTags]];
  if (tab === "logs") return logs.length ? logs.slice(0, 6).map((item) => [item.status || "Runtime log", item.summary || item.message || "Log record", recordMeta(item)]) : [["No runtime logs", "The evidence API returned no matching runtime logs for the selected node.", nodeTags]];
  if (tab === "artifact") return artifacts.length ? artifacts.slice(0, 6).map((item) => [item.artifact_type || "Artifact", item.content_ref || item.id, recordMeta(item)]) : [["No artifacts", "The evidence API returned no matching artifacts for the selected node.", nodeTags]];
  if (tab === "model") return costs.length ? costs.slice(0, 6).map((item) => ["Model activity", `${item.model_calls ?? 0} model call(s), ${item.total_tokens ?? 0} token(s)`, recordMeta(item)]) : [["Model evidence not exposed", "This dashboard can show aggregate model-call counts from accepted-change records. Per-call model transcripts need a dedicated evidence API list.", nodeTags]];
  if (tab === "tool") return costs.length ? costs.slice(0, 6).map((item) => ["Tool activity", `${item.tool_executions ?? 0} tool execution(s)`, recordMeta(item)]) : [["Tool evidence not exposed", "Tool request rows can appear in the work tree, but historical tool executions need a dedicated evidence API list.", nodeTags]];
  if (tab === "diff") return costs.length ? costs.slice(0, 6).map((item) => ["Diff summary", `+${item.diff_lines_added ?? 0} / -${item.diff_lines_deleted ?? 0}`, recordMeta(item)]) : [["No diff records", "Accepted-change cost records with diff lines will appear here when available.", nodeTags]];
  if (tab === "visual") return visualArtifacts.length ? visualArtifacts.slice(0, 6).map((item) => [item.artifact_type || "Visual artifact", item.content_ref || item.id, recordMeta(item)]) : [["No visual evidence", "Screenshots, heatmaps, overlap reports, and pixel metrics will appear here after browser validation records artifacts.", nodeTags]];
  return base;
}

function recordMeta(record) {
  if (!record) return "";
  const parts = [];
  if (record.task_id) parts.push(`task: ${record.task_id}`);
  if (record.run_id) parts.push(`run: ${record.run_id}`);
  if (record.worker_run_id) parts.push(`worker run: ${record.worker_run_id}`);
  if (record.worker_team_id) parts.push(`team: ${record.worker_team_id}`);
  if (record.model_invocation_id) parts.push(`model: ${record.model_invocation_id}`);
  if (record.tool_execution_id) parts.push(`tool: ${record.tool_execution_id}`);
  if (recordTime(record)) parts.push(`time: ${formatLocalTime(recordTime(record))}`);
  return parts.join(" · ");
}

function renderApprovals(queue, requests) {
  const items = decisionItems(queue, requests);
  document.getElementById("approval-count").textContent = String(items.length);
  document.getElementById("decision-count").textContent = `${items.length} pending`;
  const current = items[0];
  if (!current) {
    document.getElementById("decision-body").innerHTML = `<div class="decision-copy"><h3>No decision needed</h3><p>The system is not waiting for approval, review, or recovery right now.</p></div>`;
  } else {
    document.getElementById("decision-body").innerHTML = `<div><div class="decision-kicker">${escapeHtml(current.kind)}</div><h3>${escapeHtml(current.title)}</h3></div><div class="decision-copy"><strong>Why this is needed</strong><p>${escapeHtml(current.body || "The run cannot proceed until this decision is handled.")}</p></div><div class="decision-copy"><strong>What happens next</strong><p>Approval lets the local control plane continue through the selected gate and record resulting evidence.</p></div><div class="dependency-box"><strong>Dependencies</strong><div class="dependency-row"><span>local_server</span><span style="color: var(--color-success)">Available</span></div><div class="dependency-row"><span>tool/runtime</span><span style="color: var(--color-success)">Available</span></div><div class="dependency-row"><span>policy</span><span style="color: var(--color-blocked)">Explicit approval</span></div></div><div class="decision-actions"><button class="primary-button" type="button" data-open-debug="controls">Approve</button><button type="button" data-open-debug="controls">Reject</button><button type="button" data-open-debug="controls">Request changes</button></div><button class="link-button" type="button" data-open-debug="debug">Inspect request arguments ›</button>`;
  }
  document.getElementById("approval-list").innerHTML = items.length ? items.map((item) => `<div class="evidence-card"><strong>${escapeHtml(item.title)}</strong><span>${escapeHtml(item.kind)} · ${escapeHtml(item.status)}</span><span>${escapeHtml(item.body)}</span></div>`).join("") : `<div class="evidence-card"><strong>No pending approvals</strong><span>Tool requests, reviews, and blockers will appear here.</span></div>`;
  document.querySelectorAll("[data-open-debug]").forEach((button) => button.onclick = () => openPerspective("debug"));
}

function renderTools(requests) {
  document.getElementById("tool-dependencies").innerHTML = `<div class="evidence-card"><strong>browser_automation</strong><span>requires local_server and browser_runtime</span><span>${requests.length ? "Waiting requests visible in approvals" : "No pending request"}</span></div><div class="evidence-card"><strong>frontend_plan</strong><span>supervised planning tool</span><span>Registered</span></div><div class="evidence-card"><strong>visual_analysis</strong><span>interprets screenshots, diffs, and heatmaps</span><span>Registered</span></div>`;
}

function renderEvidence(evidence) {
  document.getElementById("evidence").innerHTML = `<div class="evidence-grid"><div class="evidence-card"><h3>Recent traces (${(evidence.traces || []).length})</h3>${sortNewest(evidence.traces || []).map((item) => `<span><button data-evidence="trace" data-id="${escapeHtml(item.id)}">Inspect</button> ${escapeHtml(item.event_type)}: ${escapeHtml(item.summary)} · ${escapeHtml(formatLocalTime(item.created_at))}</span>`).join("") || "<span>None</span>"}</div><div class="evidence-card"><h3>Runtime logs (${(evidence.runtime_logs || []).length})</h3>${sortNewest(evidence.runtime_logs || []).map((item) => `<span>${escapeHtml(item.status)}: ${escapeHtml(item.summary)} · ${escapeHtml(formatLocalTime(item.created_at))}</span>`).join("") || "<span>None</span>"}</div><div class="evidence-card"><h3>Artifacts (${(evidence.artifacts || []).length})</h3>${sortNewest(evidence.artifacts || []).map((item) => `<span><button data-evidence="artifact" data-id="${escapeHtml(item.id)}">Inspect</button> ${escapeHtml(item.artifact_type)} · ${escapeHtml(formatLocalTime(item.created_at))}</span>`).join("") || "<span>None</span>"}</div><div class="evidence-card"><h3>Accepted changes (${(evidence.accepted_change_costs || []).length})</h3>${sortNewest(evidence.accepted_change_costs || []).map((item) => `<span>${escapeHtml(item.task_title || item.task_id)}: ${escapeHtml(item.total_tokens)} tokens, +${escapeHtml(item.diff_lines_added)} / -${escapeHtml(item.diff_lines_deleted)} · ${escapeHtml(formatLocalTime(recordTime(item)))}</span>`).join("") || "<span>None</span>"}</div></div>`;
  document.querySelectorAll("[data-evidence]").forEach((button) => button.addEventListener("click", () => { document.getElementById("evidence-type").value = button.dataset.evidence; document.getElementById("evidence-id").value = button.dataset.id; openPerspective("debug"); inspectEvidence(); }));
  document.getElementById("evidence-prev").disabled = evidenceOffset === 0;
  document.getElementById("evidence-next").disabled = (evidence.traces || []).length < evidencePageSize && (evidence.runtime_logs || []).length < evidencePageSize && (evidence.artifacts || []).length < evidencePageSize && (evidence.accepted_change_costs || []).length < evidencePageSize;
}

function renderBenchmarks(payload) {
  const runs = payload.worker_runs || {};
  const changes = payload.accepted_changes || {};
  const values = [["Worker runs", runs.total ?? 0], ["Accepted code changes", changes.code_changes ?? 0], ["Model calls", changes.model_calls ?? 0], ["Tool executions", changes.tool_executions ?? 0], ["Tokens to accept", changes.total_tokens ?? 0], ["Average accept time (ms)", changes.average_time_to_accept_ms ?? "n/a"]];
  document.getElementById("benchmarks").innerHTML = values.map(([label, value]) => `<div class="metric"><strong>${escapeHtml(value)}</strong><span>${escapeHtml(label)}</span></div>`).join("");
}

function loadGraph() {
  const graph = document.getElementById("graph-select").value;
  const teamId = document.getElementById("graph-team-id").value.trim();
  const teamQuery = teamId ? `&worker_team_id=${encodeURIComponent(teamId)}` : "";
  return fetch(scoped(`/control-plane/graph?graph=${encodeURIComponent(graph)}${teamQuery}`));
}
function renderGraph(payload) {
  const svg = document.getElementById("graph");
  const graph = payload.graph;
  const requests = payload.requests || [];
  const nodeWidth = 170, nodeHeight = 52, gap = 28;
  const positions = {};
  graph.nodes.forEach((node, index) => { positions[node.id] = { x: 20 + (index % 5) * (nodeWidth + gap), y: 32 + Math.floor(index / 5) * 105 }; });
  const marker = `<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#9ba8b2"/></marker></defs>`;
  const edges = graph.edges.map((edge) => { const source = positions[edge.source], target = positions[edge.target]; const active = edge.request_count ? " has-requests" : ""; return `<line class="graph-edge${active}" x1="${source.x + nodeWidth}" y1="${source.y + nodeHeight / 2}" x2="${target.x}" y2="${target.y + nodeHeight / 2}"/>`; }).join("");
  const nodes = graph.nodes.map((node) => { const position = positions[node.id]; const active = node.request_count ? " has-requests" : ""; const detail = node.request_count ? `${node.request_count} request(s)` : node.kind; return `<g class="graph-node ${node.kind}${active}" data-node="${escapeHtml(node.id)}" transform="translate(${position.x},${position.y})"><rect width="${nodeWidth}" height="${nodeHeight}" rx="4"/><text x="10" y="22">${escapeHtml(node.label)}</text><text x="10" y="40">${escapeHtml(detail)}</text></g>`; }).join("");
  svg.innerHTML = marker + edges + nodes;
  renderScopeMenu(graph, requests);
  svg.querySelectorAll(".graph-node").forEach((node) => node.addEventListener("click", () => selectNodeScope(graph, node.dataset.node, requests)));
  document.getElementById("graph-requests").innerHTML = requests.length ? requests.map((request) => `<li><strong>${escapeHtml(request.node)}</strong>: ${escapeHtml(request.summary)} (${escapeHtml(request.count)})</li>`).join("") : "<li>No pending requests in this graph.</li>";
}
function renderScopeMenu(graph, requests) {
  const menu = document.getElementById("graph-scope-menu");
  const buttons = [{ label: `Graph: ${graph.name}`, node: "" }];
  graph.nodes.forEach((node) => buttons.push({ label: `${node.label}${node.request_count ? ` (${node.request_count})` : ""}`, node: node.id }));
  menu.innerHTML = buttons.map((item, index) => `<button type="button" data-scope-node="${escapeHtml(item.node)}" aria-current="${index === 0 ? "page" : "false"}">${escapeHtml(item.label)}</button>`).join("");
  menu.querySelectorAll("[data-scope-node]").forEach((button) => button.addEventListener("click", () => { menu.querySelectorAll("button").forEach((item) => item.setAttribute("aria-current", String(item === button ? "page" : "false"))); if (button.dataset.scopeNode) selectNodeScope(graph, button.dataset.scopeNode, requests); else selectGraphScope(graph, requests); }));
}
function selectGraphScope(graph, requests) {
  document.getElementById("scope-details").innerHTML = `<h3>${escapeHtml(graph.name)}</h3><p>Graph scope: ${escapeHtml(graph.nodes.length)} nodes and ${escapeHtml(graph.edges.length)} edges.</p><p>Start node: <strong>${escapeHtml(graph.start_node)}</strong></p><p>${requests.length ? `${escapeHtml(requests.length)} request marker(s) are waiting in this graph.` : "No pending request markers are recorded for this graph."}</p>`;
}
function selectNodeScope(graph, nodeId, requests) {
  const node = graph.nodes.find((item) => item.id === nodeId);
  if (!node) return;
  const children = node.child_graphs || [];
  const childActions = children.map((child) => `<button type="button" data-open-graph="${escapeHtml(child)}">Open ${escapeHtml(child)}</button>`).join(" ");
  const nodeRequests = requests.filter((request) => request.node === node.id);
  const requestDetails = nodeRequests.length ? `<p>Requests: ${nodeRequests.map((request) => `${escapeHtml(request.summary)} (${escapeHtml(request.count)})`).join("; ")}</p>` : "<p>No pending requests for this node.</p>";
  document.getElementById("scope-details").innerHTML = `<h3>${escapeHtml(node.label)}</h3><p>Node scope: ${escapeHtml(node.kind)}.</p>${requestDetails}<p>${children.length ? `Child graph(s): ${escapeHtml(children.join(", "))}.` : "This node has no child graph."}</p><p>${childActions}</p>`;
  document.querySelectorAll("[data-open-graph]").forEach((button) => button.addEventListener("click", () => { document.getElementById("graph-select").value = button.dataset.openGraph; refresh(); }));
}

async function inspectWork() {
  const id = document.getElementById("inspect-id").value.trim();
  const type = document.getElementById("inspect-type").value;
  const details = document.getElementById("details");
  details.textContent = "Loading...";
  try {
    const response = await fetch(scoped(`/control-plane/${type === "task" ? "tasks" : "worker-teams"}/${encodeURIComponent(id)}${type === "worker-team" ? "/inspect" : ""}`));
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || "Inspection request failed");
    details.textContent = JSON.stringify(payload, null, 2);
  } catch (cause) { details.textContent = cause.message; }
}
async function inspectEvidence() {
  const id = document.getElementById("evidence-id").value.trim();
  const type = document.getElementById("evidence-type").value;
  const path = type === "artifact" ? `/control-plane/artifacts/${encodeURIComponent(id)}` : `/control-plane/traces/${encodeURIComponent(id)}`;
  const suffix = type === "artifact" && document.getElementById("include-preview").checked ? "&include_preview=true" : "";
  const details = document.getElementById("evidence-details");
  details.textContent = "Loading...";
  try {
    const response = await fetch(scoped(`${path}${type === "artifact" && suffix ? "?" + suffix.slice(1) : ""}`));
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || "Evidence request failed");
    details.textContent = JSON.stringify(payload, null, 2);
  } catch (cause) { details.textContent = cause.message; }
}
async function postAction(path, body) {
  const response = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error?.message || "Control action failed");
  return payload;
}
function showActionResult(payload) { document.getElementById("action-result").textContent = JSON.stringify(payload, null, 2); refresh(); }
async function runTick() {
  try { showActionResult(await postAction("/control-plane/tick", { project_id: project(), actor: "gui" })); }
  catch (cause) { document.getElementById("action-result").textContent = cause.message; }
}
async function applyWorkerReview() {
  try { showActionResult(await postAction(`/control-plane/unblock/worker-runs/${encodeURIComponent(document.getElementById("worker-run-id").value.trim())}/safe-decide`, { actor: "gui" })); }
  catch (cause) { document.getElementById("action-result").textContent = cause.message; }
}
async function applyTeamReview() {
  const decision = document.getElementById("team-decision").value;
  try { showActionResult(await postAction(`/control-plane/unblock/worker-teams/${encodeURIComponent(document.getElementById("team-id").value.trim())}/apply-review`, { actor: "gui", ...(decision ? { decision } : {}) })); }
  catch (cause) { document.getElementById("action-result").textContent = cause.message; }
}
async function applyJobAction() {
  const action = document.getElementById("job-action").value;
  const jobId = encodeURIComponent(document.getElementById("job-id").value.trim());
  const reason = document.getElementById("job-reason").value.trim();
  const body = { actor: "gui" };
  if (reason) body.reason = reason;
  try { showActionResult(await postAction(`/control-plane/unblock/async-jobs/${jobId}/${action}`, body)); }
  catch (cause) { document.getElementById("action-result").textContent = cause.message; }
}
function openPerspective(name) {
  document.querySelectorAll("[data-perspective]").forEach((item) => item.setAttribute("aria-current", String(item.dataset.perspective === name)));
  document.querySelectorAll("[data-perspective-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.perspectivePanel === name && name !== "work"));
  document.querySelector("[data-perspective-panel='work']").style.display = name === "work" ? "block" : "none";
  if (name === "debug") document.querySelector("[data-perspective-panel='debug']").classList.add("active");
}
function openPipelineGraph(graphName) {
  document.getElementById("graph-select").value = graphName;
  openPerspective("debug");
  loadGraph().then((response) => {
    if (!response.ok) throw new Error("Execution graph request failed");
    return response.json();
  }).then(renderGraph).catch((cause) => { document.getElementById("error").textContent = cause.message; });
}
document.getElementById("scope").addEventListener("submit", (event) => { event.preventDefault(); queueOffset = 0; evidenceOffset = 0; refresh(); });
document.querySelectorAll("[data-perspective]").forEach((item) => item.addEventListener("click", (event) => { event.preventDefault(); openPerspective(item.dataset.perspective); }));
document.querySelectorAll("[data-evidence-tab]").forEach((item) => item.addEventListener("click", () => renderSelectedEvidence(item.dataset.evidenceTab)));
document.getElementById("graph-refresh").addEventListener("click", refresh);
document.getElementById("tick-top").addEventListener("click", runTick);
document.getElementById("inspect").addEventListener("submit", (event) => { event.preventDefault(); inspectWork(); });
document.getElementById("evidence-inspect").addEventListener("submit", (event) => { event.preventDefault(); inspectEvidence(); });
document.getElementById("tick").addEventListener("submit", (event) => { event.preventDefault(); runTick(); });
document.getElementById("worker-review").addEventListener("submit", (event) => { event.preventDefault(); applyWorkerReview(); });
document.getElementById("team-review").addEventListener("submit", (event) => { event.preventDefault(); applyTeamReview(); });
document.getElementById("job-control").addEventListener("submit", (event) => { event.preventDefault(); applyJobAction(); });
document.getElementById("evidence-prev").addEventListener("click", () => { evidenceOffset = Math.max(0, evidenceOffset - evidencePageSize); refresh(); });
document.getElementById("evidence-next").addEventListener("click", () => { evidenceOffset += evidencePageSize; refresh(); });
refresh();
</script>
"""


def render_dashboard() -> str:
    """Return the dependency-free local control-plane dashboard."""

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ASEC Control Plane</title>
{_STYLE}
</head>
{_BODY}
{_SCRIPT}
</body>
</html>"""
