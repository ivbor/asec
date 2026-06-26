PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    repo_path TEXT NOT NULL,
    status TEXT NOT NULL,
    owner TEXT,
    current_phase TEXT,
    active_sprint_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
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

CREATE TABLE IF NOT EXISTS pm_interview_turns (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT,
    source TEXT NOT NULL,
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

CREATE TABLE IF NOT EXISTS prompt_definitions (
    id TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    source_path TEXT NOT NULL,
    version TEXT NOT NULL,
    status TEXT NOT NULL,
    input_schema_ref TEXT,
    output_schema_ref TEXT,
    evaluation_status TEXT NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(source_path, version)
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

CREATE TABLE IF NOT EXISTS locks (
    key TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    expires_at TEXT
);
