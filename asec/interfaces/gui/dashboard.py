"""Static local dashboard served by the API adapter.

The dashboard deliberately contains presentation and API calls only. Graph
transitions, policy decisions, and persistence remain outside this module.
"""

from __future__ import annotations


def render_dashboard() -> str:
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ASEC Control Plane</title>
  <style>
    :root { color-scheme: light; font-family: system-ui, sans-serif; }
    body { margin: 0; background: #f4f6f8; color: #17212b; }
    main { max-width: 1100px; margin: 0 auto; padding: 24px; }
    header { display: grid; gap: 14px; padding-bottom: 4px; }
    .header-row { display: flex; gap: 16px; align-items: end; justify-content: space-between; flex-wrap: wrap; }
    h1 { margin: 0; font-size: 1.6rem; }
    label { display: grid; gap: 4px; font-size: .85rem; }
    input, button { font: inherit; padding: 8px 10px; border: 1px solid #aeb8c2; border-radius: 4px; background: white; }
    button { cursor: pointer; background: #17324d; color: white; border-color: #17324d; }
    section { margin-top: 20px; background: white; border: 1px solid #d8dee5; border-radius: 6px; padding: 16px; }
    .metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; }
    .metric { border-left: 3px solid #2d6a8a; padding: 8px 10px; background: #f7f9fa; }
    .metric strong { display: block; font-size: 1.35rem; }
    table { width: 100%; border-collapse: collapse; }
    th, td { text-align: left; padding: 8px; border-bottom: 1px solid #e5e9ed; }
    pre { overflow: auto; white-space: pre-wrap; }
    .error { color: #9b1c1c; }
    .evidence-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px; }
    .evidence-grid h3 { margin: 0 0 8px; font-size: 1rem; }
    .evidence-grid ul { margin: 0; padding-left: 18px; }
    .evidence-grid li { margin: 5px 0; overflow-wrap: anywhere; }
    .evidence-grid button { padding: 2px 5px; font-size: .8rem; }
    #graph { width: 100%; min-height: 300px; border: 1px solid #d8dee5; background: #fbfcfd; }
    #graph text { font: 12px system-ui, sans-serif; fill: #17212b; }
    #graph .graph-node { cursor: pointer; }
    #graph .graph-node rect { fill: white; stroke: #52758a; stroke-width: 1.5; }
    #graph .graph-node.subgraph rect { fill: #e9f3f7; stroke: #1c6680; }
    #graph .graph-node.has-requests rect { fill: #fff5d6; stroke: #a66b00; stroke-width: 2; }
    #graph .graph-edge { stroke: #9ba8b2; stroke-width: 1.5; marker-end: url(#arrow); }
    #graph .graph-edge.has-requests { stroke: #a66b00; stroke-width: 2.5; }
    .graph-toolbar { display: flex; gap: 8px; align-items: end; flex-wrap: wrap; }
    .graph-requests { margin: 10px 0 0; padding-left: 18px; }
    .graph-scope { display: flex; gap: 6px; margin: 12px 0 0; flex-wrap: wrap; }
    .graph-scope button { background: #eef2f4; color: #17212b; border-color: #cbd4dc; }
    .graph-scope button[aria-current="page"] { background: #2d6a8a; color: white; border-color: #2d6a8a; }
    .scope-details { margin-top: 12px; padding: 12px; border-left: 3px solid #2d6a8a; background: #f7f9fa; }
    .scope-details h3 { margin: 0 0 6px; }
    .scope-details p { margin: 5px 0; }
    .tabs { display: flex; gap: 4px; margin-top: 18px; border-bottom: 1px solid #cbd4dc; flex-wrap: wrap; }
    .tabs button { border-radius: 4px 4px 0 0; background: #e9eef2; color: #17212b; border-color: #cbd4dc; }
    .tabs button[aria-selected="true"] { background: #17324d; color: white; border-color: #17324d; }
    .tab-panel { display: none; }
    .tab-panel.active { display: block; }
  </style>
</head>
<body>
<main>
  <header>
    <div class="header-row"><div><h1>ASEC Control Plane</h1><p id="updated">Loading execution graph...</p></div><form id="scope"><label>Project ID <input id="project" name="project_id" placeholder="optional"></label><label>Task status <select id="task-status"><option value="">All</option><option value="blocked">Blocked</option><option value="ready">Ready</option><option value="needs_review">Needs review</option><option value="failed">Failed</option></select></label><label>Dispatch status <select id="job-status"><option value="">All</option><option value="queued">Queued</option><option value="running">Running</option><option value="failed">Failed</option></select></label><button>Refresh</button></form></div>
    <nav class="tabs" aria-label="Control plane views"><button type="button" data-tab="status" aria-selected="false">Status</button><button type="button" data-tab="benchmarks" aria-selected="false">Benchmarks</button><button type="button" data-tab="evidence" aria-selected="false">Evidence</button><button type="button" data-tab="queue" aria-selected="false">Queue</button><button type="button" data-tab="inspect" aria-selected="false">Inspect</button><button type="button" data-tab="controls" aria-selected="false">Controls</button></nav>
  </header>
  <p id="error" class="error" role="alert"></p>
  <section><h2>Execution graph</h2><div class="graph-toolbar"><label>Graph <select id="graph-select"><option value="main">Main graph</option><option value="pm_interview">PM interview</option><option value="architecture_council">Architecture council</option><option value="sprint_planning">Sprint planning</option><option value="worker_team_task">Worker team task</option></select></label><label>Worker team ID <input id="graph-team-id" placeholder="for worker-team scope"></label><button id="graph-refresh" type="button">Refresh graph</button></div><div id="graph-scope-menu" class="graph-scope" aria-label="Graph scope"></div><div id="scope-details" class="scope-details">Select a graph node to inspect its role, requests, and available next views.</div><svg id="graph" viewBox="0 0 1000 360" role="img" aria-label="Execution graph"></svg><ul id="graph-requests" class="graph-requests"></ul></section>
  <section class="tab-panel" data-panel="status"><h2>Status</h2><div id="metrics" class="metrics"></div></section>
  <section class="tab-panel" data-panel="benchmarks"><h2>Benchmarks</h2><div id="benchmarks" class="metrics"></div></section>
  <section class="tab-panel" data-panel="evidence"><h2>Evidence</h2><div id="evidence">Loading...</div><p><button id="evidence-prev" disabled>Previous</button> <button id="evidence-next" disabled>Next</button></p></section>
  <section class="tab-panel" data-panel="queue"><h2>Active queue</h2><table><thead><tr><th>Type</th><th>Title or ID</th><th>Status</th><th>Updated</th></tr></thead><tbody id="queue"></tbody><tfoot><tr><td colspan="4"><button id="queue-prev" disabled>Previous</button> <button id="queue-next" disabled>Next</button></td></tr></tfoot></table></section>
  <section class="tab-panel" data-panel="inspect"><h2>Inspect work</h2><form id="inspect"><label>Task or team ID <input id="inspect-id" required></label><label>Type <select id="inspect-type"><option value="task">Task</option><option value="worker-team">Worker team</option></select></label><button>Inspect</button></form><pre id="details">Select a task or worker team to inspect.</pre><h2>Inspect evidence</h2><form id="evidence-inspect"><label>Evidence ID <input id="evidence-id" required></label><label>Type <select id="evidence-type"><option value="artifact">Artifact</option><option value="trace">Trace</option></select></label><label><input id="include-preview" type="checkbox"> Include artifact preview</label><button>Inspect evidence</button></form><pre id="evidence-details">Select an artifact or trace to inspect.</pre></section>
  <section class="tab-panel" data-panel="controls"><h2>Control actions</h2><form id="tick"><button>Run tick</button></form><form id="worker-review"><label>Worker run ID <input id="worker-run-id" required></label><button>Apply safe review</button></form><form id="team-review"><label>Worker team ID <input id="team-id" required></label><label>Decision <select id="team-decision"><option value="">Use recommendation</option><option value="accept">Accept</option><option value="retry_some">Retry selected</option><option value="retry_all">Retry all</option></select></label><button>Apply team review</button></form><form id="job-control"><label>Dispatch job ID <input id="job-id" required></label><label>Action <select id="job-action"><option value="retry">Retry failed</option><option value="recover">Recover running</option><option value="abandon">Abandon</option></select></label><label>Reason <input id="job-reason" placeholder="required for recover or abandon"></label><button>Apply job action</button></form><pre id="action-result"></pre></section>
</main>
<script>
const metricNames = [
  ["ready_tasks", "Ready tasks"], ["planned_tasks", "Planned tasks"],
  ["worker_results_needing_review", "Reviews"], ["accepted_worker_runs", "Accepted runs"],
  ["pending_code_audit_triggers", "Audit triggers"], ["failed_async_dispatch_jobs", "Failed jobs"]
];
let queueOffset = 0;
let evidenceOffset = 0;
const queuePageSize = 50;
const evidencePageSize = 5;
const project = () => document.getElementById("project").value.trim();
const scoped = (path) => { const id = project(); return id ? `${path}${path.includes("?") ? "&" : "?"}project_id=${encodeURIComponent(id)}` : path; };
const queuePath = () => { const params = new URLSearchParams({ limit: String(queuePageSize), offset: String(queueOffset) }); const taskStatus = document.getElementById("task-status").value; const jobStatus = document.getElementById("job-status").value; if (taskStatus) params.set("task_status", taskStatus); if (jobStatus) params.set("async_job_status", jobStatus); return `/control-plane/queue?${params}`; };
const evidencePath = () => `/control-plane/evidence?limit=${evidencePageSize}&offset=${evidenceOffset}`;
const escapeHtml = (value) => String(value ?? "").replace(/[&<>\"]/g, (char) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'\"':"&quot;"}[char]));
async function refresh() {
  const error = document.getElementById("error"); error.textContent = "";
  try {
    const graphResponse = await loadGraph();
    if (!graphResponse.ok) throw new Error("Execution graph request failed");
    renderGraph(await graphResponse.json());
    const responses = await Promise.all([
      fetch(scoped("/control-plane/status")), fetch(scoped(queuePath())), fetch(scoped(evidencePath())), fetch(scoped("/control-plane/benchmarks"))
    ]);
    const [statusResponse, queueResponse, evidenceResponse, benchmarkResponse] = responses;
    if (!statusResponse.ok || !queueResponse.ok || !evidenceResponse.ok || !benchmarkResponse.ok) throw new Error("Some secondary control-plane data could not be loaded");
    const status = (await statusResponse.json()).status;
    const queue = await queueResponse.json();
    const evidence = await evidenceResponse.json();
    const benchmarkPayload = await benchmarkResponse.json();
    renderBenchmarks(benchmarkPayload);
    document.getElementById("metrics").innerHTML = metricNames.map(([key, label]) => `<div class="metric"><strong>${escapeHtml(status[key])}</strong>${label}</div>`).join("");
    const rows = [];
    for (const item of queue.tasks) rows.push(["Task", item.title, item.status, item.updated_at]);
    for (const item of queue.worker_runs) rows.push(["Worker run", item.task_title || item.id, item.status, item.completed_at || item.submitted_at || item.started_at]);
    for (const item of queue.async_dispatch_jobs) rows.push(["Dispatch job", item.id, item.status, item.completed_at || item.created_at]);
    document.getElementById("queue").innerHTML = rows.length ? rows.map((row) => `<tr>${row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("") : `<tr><td colspan="4">No active work</td></tr>`;
    document.getElementById("queue-prev").disabled = queueOffset === 0;
    document.getElementById("queue-next").disabled = queue.tasks.length < queuePageSize && queue.worker_runs.length < queuePageSize && queue.worker_team_reviews.length < queuePageSize && queue.async_dispatch_jobs.length < queuePageSize;
    document.getElementById("evidence").innerHTML = `<div class="evidence-grid"><div><h3>Recent traces (${evidence.traces.length})</h3><ul>${evidence.traces.map((item) => `<li><button data-evidence="trace" data-id="${escapeHtml(item.id)}">Inspect</button> ${escapeHtml(item.event_type)}: ${escapeHtml(item.summary)}</li>`).join("") || "<li>None</li>"}</ul></div><div><h3>Runtime logs (${evidence.runtime_logs.length})</h3><ul>${evidence.runtime_logs.map((item) => `<li>${escapeHtml(item.status)}: ${escapeHtml(item.summary)}</li>`).join("") || "<li>None</li>"}</ul></div><div><h3>Artifacts (${evidence.artifacts.length})</h3><ul>${evidence.artifacts.map((item) => `<li><button data-evidence="artifact" data-id="${escapeHtml(item.id)}">Inspect</button> ${escapeHtml(item.artifact_type)} ${escapeHtml(item.created_at)}</li>`).join("") || "<li>None</li>"}</ul></div><div><h3>Accepted changes (${evidence.accepted_change_costs.length})</h3><ul>${evidence.accepted_change_costs.map((item) => `<li>${escapeHtml(item.task_title || item.task_id)}: ${escapeHtml(item.total_tokens)} tokens, +${escapeHtml(item.diff_lines_added)} / -${escapeHtml(item.diff_lines_deleted)}</li>`).join("") || "<li>None</li>"}</ul></div></div>`;
    document.querySelectorAll("[data-evidence]").forEach((button) => button.addEventListener("click", () => { document.getElementById("evidence-type").value = button.dataset.evidence; document.getElementById("evidence-id").value = button.dataset.id; inspectEvidence(); }));
    document.getElementById("evidence-prev").disabled = evidenceOffset === 0;
    document.getElementById("evidence-next").disabled = evidence.traces.length < evidencePageSize && evidence.runtime_logs.length < evidencePageSize && evidence.artifacts.length < evidencePageSize && evidence.accepted_change_costs.length < evidencePageSize;
    document.getElementById("updated").textContent = `Updated ${new Date().toLocaleTimeString()}`;
  } catch (cause) { error.textContent = cause.message; }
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
  const width = 1000, nodeWidth = 170, nodeHeight = 52, gap = 28;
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
  const controls = node.kind === "subgraph" || node.id === "review_worker_results" || node.id === "dispatch_workers" ? `<button type="button" data-open-tab="controls">Open controls</button>` : `<button type="button" data-open-tab="queue">Open queue</button>`;
  const nodeRequests = requests.filter((request) => request.node === node.id);
  const requestDetails = nodeRequests.length ? `<p>Requests: ${nodeRequests.map((request) => `${escapeHtml(request.summary)} (${escapeHtml(request.count)})`).join("; ")}</p>` : "<p>No pending requests for this node.</p>";
  document.getElementById("scope-details").innerHTML = `<h3>${escapeHtml(node.label)}</h3><p>Node scope: ${escapeHtml(node.kind)}.</p>${requestDetails}<p>${children.length ? `Child graph(s): ${escapeHtml(children.join(", "))}.` : "This node has no child graph."}</p><p>${childActions} ${controls}</p>`;
  document.querySelectorAll("[data-open-graph]").forEach((button) => button.addEventListener("click", () => { document.getElementById("graph-select").value = button.dataset.openGraph; refresh(); }));
  document.querySelectorAll("[data-open-tab]").forEach((button) => button.addEventListener("click", () => { document.querySelectorAll("[data-tab]").forEach((item) => item.setAttribute("aria-selected", String(item.dataset.tab === button.dataset.openTab))); document.querySelectorAll("[data-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.panel === button.dataset.openTab)); }));
}
function renderBenchmarks(payload) {
  const runs = payload.worker_runs || {};
  const changes = payload.accepted_changes || {};
  const values = [
    ["Worker runs", runs.total ?? 0],
    ["Accepted code changes", changes.code_changes ?? 0],
    ["Model calls", changes.model_calls ?? 0],
    ["Tool executions", changes.tool_executions ?? 0],
    ["Tokens to accept", changes.total_tokens ?? 0],
    ["Average accept time (ms)", changes.average_time_to_accept_ms ?? "n/a"]
  ];
  document.getElementById("benchmarks").innerHTML = values.map(([label, value]) => `<div class="metric"><strong>${escapeHtml(value)}</strong>${escapeHtml(label)}</div>`).join("");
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
document.getElementById("scope").addEventListener("submit", (event) => { event.preventDefault(); queueOffset = 0; evidenceOffset = 0; refresh(); });
document.querySelectorAll("[data-tab]").forEach((tab) => tab.addEventListener("click", () => { document.querySelectorAll("[data-tab]").forEach((item) => item.setAttribute("aria-selected", String(item === tab))); document.querySelectorAll("[data-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.panel === tab.dataset.tab)); }));
document.getElementById("graph-refresh").addEventListener("click", refresh);
document.getElementById("inspect").addEventListener("submit", (event) => { event.preventDefault(); inspectWork(); });
document.getElementById("evidence-inspect").addEventListener("submit", (event) => { event.preventDefault(); inspectEvidence(); });
document.getElementById("tick").addEventListener("submit", (event) => { event.preventDefault(); runTick(); });
document.getElementById("worker-review").addEventListener("submit", (event) => { event.preventDefault(); applyWorkerReview(); });
document.getElementById("team-review").addEventListener("submit", (event) => { event.preventDefault(); applyTeamReview(); });
document.getElementById("job-control").addEventListener("submit", (event) => { event.preventDefault(); applyJobAction(); });
document.getElementById("queue-prev").addEventListener("click", () => { queueOffset = Math.max(0, queueOffset - queuePageSize); refresh(); });
document.getElementById("queue-next").addEventListener("click", () => { queueOffset += queuePageSize; refresh(); });
document.getElementById("evidence-prev").addEventListener("click", () => { evidenceOffset = Math.max(0, evidenceOffset - evidencePageSize); refresh(); });
document.getElementById("evidence-next").addEventListener("click", () => { evidenceOffset += evidencePageSize; refresh(); });
refresh();
</script>
</body>
</html>"""
