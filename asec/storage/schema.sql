PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    repo_path TEXT NOT NULL,
    project_kind TEXT NOT NULL DEFAULT 'implementation',
    status TEXT NOT NULL,
    owner TEXT,
    current_phase TEXT,
    active_sprint_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    id TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS project_quality_benchmarks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    benchmark_type TEXT NOT NULL,
    command TEXT NOT NULL DEFAULT '[]',
    minimum_percent INTEGER,
    measured_package TEXT,
    prompts_excluded INTEGER NOT NULL DEFAULT 1,
    lifecycle TEXT NOT NULL,
    created_by TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    UNIQUE(project_id, name)
);

CREATE TABLE IF NOT EXISTS requirements (
    project_id TEXT PRIMARY KEY,
    target_users TEXT NOT NULL DEFAULT '[]',
    core_workflows TEXT NOT NULL DEFAULT '[]',
    data_model_expectations TEXT NOT NULL DEFAULT '[]',
    integrations TEXT NOT NULL DEFAULT '[]',
    confirmed_requirements TEXT NOT NULL DEFAULT '[]',
    assumptions TEXT NOT NULL DEFAULT '[]',
    open_questions TEXT NOT NULL DEFAULT '[]',
    acceptance_criteria TEXT NOT NULL DEFAULT '[]',
    non_functional_requirements TEXT NOT NULL DEFAULT '[]',
    out_of_scope TEXT NOT NULL DEFAULT '[]',
    summary TEXT,
    approval_status TEXT NOT NULL DEFAULT 'pending',
    approved_by TEXT,
    approved_at TEXT,
    rejected_by TEXT,
    rejected_at TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS requirements_history (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    change_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    changed_fields TEXT NOT NULL DEFAULT '[]',
    before_values TEXT NOT NULL DEFAULT '{}',
    after_values TEXT NOT NULL DEFAULT '{}',
    approval_status_before TEXT,
    approval_status_after TEXT,
    reason TEXT,
    artifact_id TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS pm_interview_turns (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT,
    source TEXT NOT NULL,
    origin TEXT,
    origin_id TEXT,
    purpose TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    answered_at TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS architecture_decisions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    title TEXT NOT NULL,
    context TEXT NOT NULL,
    decision TEXT NOT NULL,
    consequences TEXT NOT NULL,
    alternatives_considered TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    owner TEXT,
    created_at TEXT NOT NULL,
    supersedes TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS architecture_packages (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    requirements_history_id TEXT,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    stack_direction TEXT NOT NULL,
    data_model_direction TEXT NOT NULL,
    api_boundaries TEXT NOT NULL DEFAULT '[]',
    testing_strategy TEXT NOT NULL,
    deployment_assumptions TEXT NOT NULL DEFAULT '[]',
    security_assumptions TEXT NOT NULL DEFAULT '[]',
    observability_assumptions TEXT NOT NULL DEFAULT '[]',
    integration_list TEXT NOT NULL DEFAULT '[]',
    approved_by TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(requirements_history_id) REFERENCES requirements_history(id)
);

CREATE TABLE IF NOT EXISTS architecture_package_revisions (
    id TEXT PRIMARY KEY,
    architecture_package_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    supersedes_package_id TEXT,
    requirements_history_id TEXT,
    approval_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(architecture_package_id) REFERENCES architecture_packages(id),
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(supersedes_package_id) REFERENCES architecture_packages(id),
    FOREIGN KEY(requirements_history_id) REFERENCES requirements_history(id),
    FOREIGN KEY(approval_id) REFERENCES approvals(id),
    UNIQUE(project_id, version)
);

CREATE TABLE IF NOT EXISTS architecture_reviews (
    id TEXT PRIMARY KEY,
    architecture_package_id TEXT NOT NULL,
    reviewer_role TEXT NOT NULL,
    verdict TEXT NOT NULL,
    findings TEXT NOT NULL DEFAULT '[]',
    required_changes TEXT NOT NULL DEFAULT '[]',
    risks TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY(architecture_package_id) REFERENCES architecture_packages(id)
);

CREATE TABLE IF NOT EXISTS team_boundaries (
    id TEXT PRIMARY KEY,
    architecture_package_id TEXT NOT NULL,
    name TEXT NOT NULL,
    responsibilities TEXT NOT NULL DEFAULT '[]',
    owned_paths TEXT NOT NULL DEFAULT '[]',
    interfaces TEXT NOT NULL DEFAULT '[]',
    dependencies TEXT NOT NULL DEFAULT '[]',
    risks TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY(architecture_package_id) REFERENCES architecture_packages(id)
);

CREATE TABLE IF NOT EXISTS sprints (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    number INTEGER NOT NULL,
    goal TEXT NOT NULL,
    status TEXT NOT NULL,
    task_ids TEXT NOT NULL DEFAULT '[]',
    capacity_budget TEXT,
    token_budget INTEGER,
    started_at TEXT,
    completed_at TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS sprint_plans (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    architecture_package_id TEXT NOT NULL,
    architecture_revision_id TEXT NOT NULL,
    number INTEGER NOT NULL,
    goal TEXT NOT NULL,
    status TEXT NOT NULL,
    task_candidate_ids TEXT NOT NULL DEFAULT '[]',
    capacity_budget TEXT,
    token_budget INTEGER,
    approved_by TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(architecture_package_id) REFERENCES architecture_packages(id),
    FOREIGN KEY(architecture_revision_id) REFERENCES architecture_package_revisions(id),
    UNIQUE(project_id, number)
);

CREATE TABLE IF NOT EXISTS sprint_task_candidates (
    id TEXT PRIMARY KEY,
    sprint_plan_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    team_boundary_id TEXT,
    title TEXT NOT NULL,
    goal TEXT NOT NULL,
    owner_role TEXT NOT NULL,
    owned_paths TEXT NOT NULL DEFAULT '[]',
    dependencies TEXT NOT NULL DEFAULT '[]',
    required_capabilities TEXT NOT NULL DEFAULT '[]',
    acceptance_criteria TEXT NOT NULL DEFAULT '[]',
    test_expectations TEXT NOT NULL DEFAULT '[]',
    risk_notes TEXT NOT NULL DEFAULT '[]',
    promoted_task_id TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(sprint_plan_id) REFERENCES sprint_plans(id),
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(team_boundary_id) REFERENCES team_boundaries(id),
    FOREIGN KEY(promoted_task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    sprint_id TEXT,
    title TEXT NOT NULL,
    goal TEXT NOT NULL,
    owner_role TEXT NOT NULL,
    status TEXT NOT NULL,
    dependencies TEXT NOT NULL DEFAULT '[]',
    owned_paths TEXT NOT NULL DEFAULT '[]',
    allowed_tools TEXT NOT NULL DEFAULT '[]',
    required_capabilities TEXT NOT NULL DEFAULT '[]',
    context_bundle_id TEXT,
    acceptance_criteria TEXT NOT NULL DEFAULT '[]',
    test_expectations TEXT NOT NULL DEFAULT '[]',
    max_attempts INTEGER NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS workflow_gates (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT,
    gate_type TEXT NOT NULL,
    source TEXT NOT NULL,
    source_id TEXT,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    status TEXT NOT NULL,
    owner TEXT NOT NULL,
    reason TEXT NOT NULL,
    allowed_actions TEXT NOT NULL DEFAULT '[]',
    recommended_action TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT,
    resolved_by TEXT,
    resolution TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    UNIQUE(project_id, gate_type, target_type, target_id, source)
);

CREATE TABLE IF NOT EXISTS sprint_worker_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    sprint_plan_id TEXT,
    status TEXT NOT NULL,
    selected_task_ids TEXT NOT NULL DEFAULT '[]',
    skipped_tasks TEXT NOT NULL DEFAULT '[]',
    task_results TEXT NOT NULL DEFAULT '[]',
    max_workers INTEGER NOT NULL,
    started_by TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(sprint_plan_id) REFERENCES sprint_plans(id)
);

CREATE TABLE IF NOT EXISTS async_dispatch_jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    sprint_plan_id TEXT,
    status TEXT NOT NULL,
    dispatch_options TEXT NOT NULL DEFAULT '{}',
    sprint_worker_run_id TEXT,
    error TEXT,
    requested_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(sprint_plan_id) REFERENCES sprint_plans(id),
    FOREIGN KEY(sprint_worker_run_id) REFERENCES sprint_worker_runs(id)
);

CREATE TABLE IF NOT EXISTS worker_runs (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    context_bundle_id TEXT NOT NULL,
    status TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    plan_ref TEXT,
    result_ref TEXT,
    tool_request_ids TEXT NOT NULL DEFAULT '[]',
    model_invocation_ids TEXT NOT NULL DEFAULT '[]',
    started_by TEXT NOT NULL,
    started_at TEXT NOT NULL,
    submitted_at TEXT,
    completed_at TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(plan_ref) REFERENCES artifacts(id),
    FOREIGN KEY(result_ref) REFERENCES artifacts(id),
    UNIQUE(task_id, attempt_number)
);

CREATE TABLE IF NOT EXISTS worker_subloops (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    status TEXT NOT NULL,
    max_attempts INTEGER NOT NULL,
    started_by TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS worker_teams (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    status TEXT NOT NULL,
    team_lead_role TEXT NOT NULL,
    max_internal_tasks INTEGER NOT NULL,
    started_by TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS engineering_team_plans (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    status TEXT NOT NULL,
    rationale TEXT NOT NULL,
    max_parallel_teams INTEGER NOT NULL,
    created_by TEXT NOT NULL,
    model_invocation_id TEXT,
    created_at TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS engineering_team_plan_packages (
    id TEXT PRIMARY KEY,
    engineering_team_plan_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    title TEXT NOT NULL,
    goal TEXT NOT NULL,
    owned_paths TEXT NOT NULL DEFAULT '[]',
    acceptance_criteria TEXT NOT NULL DEFAULT '[]',
    test_expectations TEXT NOT NULL DEFAULT '[]',
    dependencies TEXT NOT NULL DEFAULT '[]',
    team_lead_role TEXT NOT NULL,
    status TEXT NOT NULL,
    worker_team_id TEXT,
    created_at TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(engineering_team_plan_id) REFERENCES engineering_team_plans(id),
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(worker_team_id) REFERENCES worker_teams(id),
    UNIQUE(engineering_team_plan_id, sequence)
);

CREATE TABLE IF NOT EXISTS worker_team_tasks (
    id TEXT PRIMARY KEY,
    worker_team_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    title TEXT NOT NULL,
    goal TEXT NOT NULL,
    status TEXT NOT NULL,
    owned_paths TEXT NOT NULL DEFAULT '[]',
    acceptance_criteria TEXT NOT NULL DEFAULT '[]',
    test_expectations TEXT NOT NULL DEFAULT '[]',
    dependencies TEXT NOT NULL DEFAULT '[]',
    assigned_role TEXT NOT NULL,
    worker_subloop_id TEXT,
    result_ref TEXT,
    blocker TEXT,
    started_at TEXT,
    completed_at TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(worker_team_id) REFERENCES worker_teams(id),
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(worker_subloop_id) REFERENCES worker_subloops(id),
    FOREIGN KEY(result_ref) REFERENCES artifacts(id),
    UNIQUE(worker_team_id, sequence)
);

CREATE TABLE IF NOT EXISTS worker_attempts (
    id TEXT PRIMARY KEY,
    worker_subloop_id TEXT NOT NULL,
    worker_run_id TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    status TEXT NOT NULL,
    review_id TEXT,
    critique TEXT,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(worker_subloop_id) REFERENCES worker_subloops(id),
    FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id),
    FOREIGN KEY(review_id) REFERENCES reviews(id),
    UNIQUE(worker_subloop_id, attempt_number),
    UNIQUE(worker_run_id)
);

CREATE TABLE IF NOT EXISTS worker_reviews (
    id TEXT PRIMARY KEY,
    worker_run_id TEXT NOT NULL,
    review_id TEXT NOT NULL,
    policy_outcome TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id),
    FOREIGN KEY(review_id) REFERENCES reviews(id),
    UNIQUE(worker_run_id)
);

CREATE TABLE IF NOT EXISTS path_expansion_requests (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    worker_run_id TEXT NOT NULL,
    requested_paths TEXT NOT NULL DEFAULT '[]',
    reason TEXT NOT NULL,
    deliverable_ids TEXT NOT NULL DEFAULT '[]',
    evidence TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    reviewed_by TEXT,
    review_reason TEXT,
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    expired_at TEXT,
    expiration_reason TEXT,
    revoked_at TEXT,
    revocation_reason TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id)
);

CREATE TABLE IF NOT EXISTS worker_review_follow_up_task_candidates (
    id TEXT PRIMARY KEY,
    worker_review_id TEXT NOT NULL,
    sprint_task_candidate_id TEXT NOT NULL,
    required_change_index INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(worker_review_id) REFERENCES worker_reviews(id),
    FOREIGN KEY(sprint_task_candidate_id) REFERENCES sprint_task_candidates(id),
    UNIQUE(worker_review_id, required_change_index)
);

CREATE TABLE IF NOT EXISTS worker_blocker_follow_up_task_candidates (
    id TEXT PRIMARY KEY,
    worker_run_id TEXT NOT NULL,
    sprint_task_candidate_id TEXT NOT NULL,
    blocker_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id),
    FOREIGN KEY(sprint_task_candidate_id) REFERENCES sprint_task_candidates(id),
    UNIQUE(worker_run_id, blocker_key)
);

CREATE TABLE IF NOT EXISTS code_audit_triggers (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    triggering_worker_run_id TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    worker_run_ids TEXT NOT NULL DEFAULT '[]',
    changed_files TEXT NOT NULL DEFAULT '[]',
    metrics TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(triggering_worker_run_id) REFERENCES worker_runs(id)
);

CREATE TABLE IF NOT EXISTS code_audits (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    trigger_id TEXT,
    reviewer_role TEXT NOT NULL,
    verdict TEXT NOT NULL,
    report_ref TEXT NOT NULL,
    findings TEXT NOT NULL DEFAULT '[]',
    recommendations TEXT NOT NULL DEFAULT '[]',
    follow_up_proposals TEXT NOT NULL DEFAULT '[]',
    changed_files_reviewed TEXT NOT NULL DEFAULT '[]',
    worker_run_ids_reviewed TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(trigger_id) REFERENCES code_audit_triggers(id),
    FOREIGN KEY(report_ref) REFERENCES artifacts(id),
    UNIQUE(trigger_id)
);

CREATE TABLE IF NOT EXISTS code_audit_follow_up_task_candidates (
    id TEXT PRIMARY KEY,
    code_audit_id TEXT NOT NULL,
    sprint_task_candidate_id TEXT NOT NULL,
    proposal_index INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(code_audit_id) REFERENCES code_audits(id),
    FOREIGN KEY(sprint_task_candidate_id) REFERENCES sprint_task_candidates(id),
    UNIQUE(code_audit_id, proposal_index)
);

CREATE TABLE IF NOT EXISTS merge_readiness_checks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    worker_run_id TEXT NOT NULL,
    worker_result_artifact_id TEXT NOT NULL,
    engineering_review_id TEXT NOT NULL,
    operator_decision_id TEXT NOT NULL,
    status TEXT NOT NULL,
    blocking_reasons TEXT NOT NULL DEFAULT '[]',
    checks TEXT NOT NULL DEFAULT '{}',
    required_test_evidence TEXT NOT NULL DEFAULT '[]',
    ownership_review TEXT NOT NULL DEFAULT '{}',
    tool_failure_review TEXT NOT NULL DEFAULT '{}',
    conflict_review TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id),
    FOREIGN KEY(worker_result_artifact_id) REFERENCES artifacts(id),
    FOREIGN KEY(engineering_review_id) REFERENCES reviews(id),
    FOREIGN KEY(operator_decision_id) REFERENCES approvals(id)
);

CREATE TABLE IF NOT EXISTS failure_reports (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    worker_run_id TEXT,
    merge_readiness_check_id TEXT,
    source_type TEXT NOT NULL,
    failure_class TEXT NOT NULL,
    severity TEXT NOT NULL,
    summary TEXT NOT NULL,
    root_cause TEXT,
    evidence_refs TEXT NOT NULL DEFAULT '[]',
    recommended_action TEXT NOT NULL,
    operator_attention_required TEXT NOT NULL DEFAULT '[]',
    metadata TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL,
    report_ref TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id),
    FOREIGN KEY(merge_readiness_check_id) REFERENCES merge_readiness_checks(id),
    FOREIGN KEY(report_ref) REFERENCES artifacts(id)
);

CREATE TABLE IF NOT EXISTS reconciliation_proposals (
    id TEXT PRIMARY KEY,
    failure_report_id TEXT NOT NULL,
    sprint_task_candidate_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(failure_report_id) REFERENCES failure_reports(id),
    FOREIGN KEY(sprint_task_candidate_id) REFERENCES sprint_task_candidates(id),
    UNIQUE(failure_report_id)
);

CREATE TABLE IF NOT EXISTS post_merge_validations (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    worker_run_id TEXT NOT NULL,
    merge_readiness_check_id TEXT NOT NULL,
    commit_ref TEXT,
    commands_run TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    failures TEXT NOT NULL DEFAULT '[]',
    artifact_refs TEXT NOT NULL DEFAULT '[]',
    follow_up_recommendation TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    report_ref TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id),
    FOREIGN KEY(merge_readiness_check_id) REFERENCES merge_readiness_checks(id),
    FOREIGN KEY(report_ref) REFERENCES artifacts(id)
);

CREATE TABLE IF NOT EXISTS capabilities (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    scope TEXT,
    risk_level TEXT NOT NULL DEFAULT 'low',
    approval_required INTEGER NOT NULL DEFAULT 0,
    configured_by TEXT,
    last_checked_at TEXT,
    UNIQUE(project_id, name)
);

CREATE TABLE IF NOT EXISTS custom_tool_capabilities (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    capability_id TEXT NOT NULL,
    proposal_artifact_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    lifecycle_status TEXT NOT NULL,
    entry_point TEXT,
    input_schema_ref TEXT,
    output_schema_ref TEXT,
    implementation_task_id TEXT,
    implementation_version TEXT NOT NULL DEFAULT '0',
    provenance TEXT NOT NULL DEFAULT '{}',
    compatibility TEXT NOT NULL DEFAULT '{}',
    disable_reason TEXT,
    execution_approval_status TEXT NOT NULL DEFAULT 'not_granted',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(project_id, tool_name),
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(capability_id) REFERENCES capabilities(id),
    FOREIGN KEY(proposal_artifact_id) REFERENCES artifacts(id)
);

CREATE TABLE IF NOT EXISTS a2a_tasks (
    id TEXT PRIMARY KEY,
    context_id TEXT NOT NULL,
    status TEXT NOT NULL,
    request TEXT NOT NULL DEFAULT '{}',
    response TEXT NOT NULL DEFAULT '{}',
    events TEXT NOT NULL DEFAULT '[]',
    push_notification TEXT NOT NULL DEFAULT '{}',
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS a2a_push_notifications (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    target_url TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    attempts TEXT NOT NULL DEFAULT '[]',
    last_error TEXT,
    next_attempt_at TEXT,
    created_at TEXT NOT NULL,
    delivered_at TEXT,
    FOREIGN KEY(task_id) REFERENCES a2a_tasks(id)
);

CREATE TABLE IF NOT EXISTS capability_check_reports (
    id TEXT PRIMARY KEY,
    sprint_plan_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    available_capabilities TEXT NOT NULL DEFAULT '[]',
    missing_capabilities TEXT NOT NULL DEFAULT '[]',
    waived_capabilities TEXT NOT NULL DEFAULT '[]',
    ready INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(sprint_plan_id) REFERENCES sprint_plans(id),
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS tool_requests (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    task_id TEXT,
    requesting_agent TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    arguments TEXT NOT NULL DEFAULT '{}',
    working_directory TEXT NOT NULL,
    permission_class TEXT NOT NULL,
    schema_validation_status TEXT NOT NULL,
    lock_keys TEXT NOT NULL DEFAULT '[]',
    approval_status TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS tool_results (
    tool_request_id TEXT PRIMARY KEY,
    exit_code INTEGER NOT NULL,
    stdout_ref TEXT,
    stderr_ref TEXT,
    result_summary TEXT NOT NULL,
    artifacts TEXT NOT NULL DEFAULT '[]',
    error_class TEXT,
    duration_ms INTEGER NOT NULL,
    token_usage TEXT,
    FOREIGN KEY(tool_request_id) REFERENCES tool_requests(id)
);

CREATE TABLE IF NOT EXISTS test_command_allowlist_requests (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    task_id TEXT,
    tool_request_id TEXT,
    command TEXT NOT NULL,
    command_key TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT,
    requested_by TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    reviewed_by TEXT,
    reviewed_at TEXT,
    approval_id TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(tool_request_id) REFERENCES tool_requests(id),
    FOREIGN KEY(approval_id) REFERENCES approvals(id)
);

CREATE TABLE IF NOT EXISTS model_invocation_results (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    task_id TEXT,
    role TEXT NOT NULL,
    prompt_definition_id TEXT,
    model TEXT,
    exit_code INTEGER NOT NULL,
    error_class TEXT NOT NULL,
    retryable INTEGER NOT NULL,
    resolution_strategy TEXT NOT NULL,
    provider_error_code TEXT,
    prompt_ref TEXT,
    output_ref TEXT,
    stderr_ref TEXT,
    token_usage TEXT,
    duration_ms INTEGER,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(prompt_definition_id) REFERENCES prompt_definitions(id),
    FOREIGN KEY(prompt_ref) REFERENCES artifacts(id),
    FOREIGN KEY(output_ref) REFERENCES artifacts(id),
    FOREIGN KEY(stderr_ref) REFERENCES artifacts(id)
);

CREATE TABLE IF NOT EXISTS runtime_logs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    task_id TEXT,
    run_id TEXT,
    log_type TEXT NOT NULL,
    node_name TEXT,
    action_type TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    arguments_summary TEXT NOT NULL DEFAULT '{}',
    payload_ref TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    started_at TEXT,
    completed_at TEXT,
    duration_ms INTEGER,
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(task_id) REFERENCES tasks(id),
    FOREIGN KEY(payload_ref) REFERENCES artifacts(id)
);

CREATE TABLE IF NOT EXISTS trace_events (
    id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    graph_run_id TEXT,
    subgraph_run_id TEXT,
    node_run_id TEXT,
    edge_run_id TEXT,
    parent_event_id TEXT,
    project_id TEXT,
    task_id TEXT,
    worker_run_id TEXT,
    worker_team_id TEXT,
    worker_team_task_id TEXT,
    model_invocation_id TEXT,
    tool_execution_id TEXT,
    lock_id TEXT,
    actor TEXT NOT NULL,
    source TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    status TEXT,
    summary TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS task_results (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    status TEXT NOT NULL,
    changed_files TEXT NOT NULL DEFAULT '[]',
    diff_ref TEXT,
    test_results TEXT NOT NULL DEFAULT '{}',
    review_notes TEXT,
    failure_reason TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    reviewer_role TEXT NOT NULL,
    verdict TEXT NOT NULL,
    findings TEXT NOT NULL DEFAULT '[]',
    required_changes TEXT NOT NULL DEFAULT '[]',
    tests_reviewed TEXT NOT NULL DEFAULT '[]',
    architecture_alignment TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS failures (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    category TEXT NOT NULL,
    summary TEXT NOT NULL,
    root_cause TEXT,
    owner TEXT,
    resolution_strategy TEXT NOT NULL,
    created_followup_tasks TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS code_summaries (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    scope_type TEXT NOT NULL,
    scope_path TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    summary TEXT NOT NULL,
    stub_ref TEXT,
    dependencies TEXT NOT NULL DEFAULT '[]',
    dependents TEXT NOT NULL DEFAULT '[]',
    embedding_ref TEXT,
    generated_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS codebase_maps (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL UNIQUE,
    repo_path TEXT NOT NULL,
    status TEXT NOT NULL,
    languages TEXT NOT NULL DEFAULT '[]',
    frameworks TEXT NOT NULL DEFAULT '[]',
    source_roots TEXT NOT NULL DEFAULT '[]',
    test_roots TEXT NOT NULL DEFAULT '[]',
    ignored_paths TEXT NOT NULL DEFAULT '[]',
    generated_paths TEXT NOT NULL DEFAULT '[]',
    unsupported_paths TEXT NOT NULL DEFAULT '[]',
    entry_points TEXT NOT NULL DEFAULT '[]',
    ownership_hints TEXT NOT NULL DEFAULT '[]',
    last_scan_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS code_files (
    id TEXT PRIMARY KEY,
    codebase_map_id TEXT NOT NULL,
    path TEXT NOT NULL,
    language TEXT,
    adapter TEXT,
    content_hash TEXT,
    is_supported INTEGER NOT NULL DEFAULT 0,
    is_test INTEGER NOT NULL DEFAULT 0,
    is_generated INTEGER NOT NULL DEFAULT 0,
    scan_status TEXT NOT NULL,
    last_scanned_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(codebase_map_id) REFERENCES codebase_maps(id),
    UNIQUE(codebase_map_id, path)
);

CREATE TABLE IF NOT EXISTS code_symbols (
    id TEXT PRIMARY KEY,
    code_file_id TEXT NOT NULL,
    path TEXT NOT NULL,
    language TEXT NOT NULL,
    symbol_type TEXT NOT NULL,
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    signature TEXT,
    parent_symbol_id TEXT,
    line_start INTEGER,
    line_end INTEGER,
    visibility TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(code_file_id) REFERENCES code_files(id),
    FOREIGN KEY(parent_symbol_id) REFERENCES code_symbols(id)
);

CREATE TABLE IF NOT EXISTS symbol_descriptions (
    id TEXT PRIMARY KEY,
    code_symbol_id TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    description TEXT NOT NULL,
    source_type TEXT NOT NULL,
    source_quality TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    generated_at TEXT NOT NULL,
    FOREIGN KEY(code_symbol_id) REFERENCES code_symbols(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS code_dependency_edges (
    id TEXT PRIMARY KEY,
    codebase_map_id TEXT NOT NULL,
    source_path TEXT NOT NULL,
    target TEXT NOT NULL,
    target_path TEXT,
    dependency_type TEXT NOT NULL,
    is_resolved INTEGER NOT NULL DEFAULT 0,
    language TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(codebase_map_id) REFERENCES codebase_maps(id)
);

CREATE TABLE IF NOT EXISTS code_mapping_rules (
    id TEXT PRIMARY KEY,
    codebase_map_id TEXT NOT NULL,
    rule_type TEXT NOT NULL,
    path_pattern TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(codebase_map_id) REFERENCES codebase_maps(id),
    UNIQUE(codebase_map_id, rule_type, path_pattern)
);

CREATE TABLE IF NOT EXISTS prompt_definitions (
    id TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    source_path TEXT NOT NULL,
    version TEXT NOT NULL,
    status TEXT NOT NULL,
    input_schema_ref TEXT,
    output_schema_ref TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(source_path, version)
);

CREATE TABLE IF NOT EXISTS api_run_jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    status TEXT NOT NULL,
    request TEXT NOT NULL DEFAULT '{}',
    results TEXT NOT NULL DEFAULT '[]',
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    cancelled_at TEXT
);

CREATE TABLE IF NOT EXISTS tool_gap_proposals (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT,
    tool_name TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    capabilities TEXT NOT NULL DEFAULT '[]',
    risk_notes TEXT NOT NULL DEFAULT '[]',
    required_operator_decision TEXT NOT NULL,
    approval_id TEXT,
    approval_artifact_id TEXT,
    implementation_task_id TEXT,
    rejection_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    task_id TEXT,
    artifact_type TEXT NOT NULL,
    content_ref TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    event_type TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    artifact_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    project_id TEXT,
    task_id TEXT,
    decision TEXT NOT NULL,
    actor TEXT NOT NULL,
    reason TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    artifact_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS locks (
    key TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    expires_at TEXT
);
