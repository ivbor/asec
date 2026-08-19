from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PM_REQUIRED_PROMPT_MARKERS = [
    "PROJECT MANAGER PROMPT",
    "Role Boundary",
    "Completeness Checklist",
    "Output Contract",
    "Do Not",
    "Human Approval",
    "target_users",
    "core_workflows",
    "data_model_expectations",
    "integrations",
    "acceptance_criteria",
    "non_functional_requirements",
    "assumptions",
]

PM_REQUIRED_OUTPUT_KEYS = [
    "mode",
    "client_response",
    "requirements_update",
    "questions",
    "assumptions",
    "open_questions",
    "acceptance_criteria",
    "non_functional_requirements",
    "completeness",
    "risks",
    "next_action",
]

PM_REQUIRED_REQUIREMENTS_KEYS = [
    "target_users",
    "core_workflows",
    "data_model_expectations",
    "integrations",
    "confirmed_requirements",
    "out_of_scope",
]

ARCHITECT_REQUIRED_PROMPT_MARKERS = [
    "SOFTWARE ARCHITECT PROMPT",
    "Role Boundary",
    "Input Contract",
    "Output Contract",
    "architecture_package",
    "adrs",
    "team_boundaries",
    "approval_readiness",
    "Do Not",
]

ARCHITECT_REQUIRED_OUTPUT_KEYS = [
    "architecture_package",
    "adrs",
    "team_boundaries",
    "risks",
    "approval_readiness",
    "next_action",
]

ARCHITECT_REQUIRED_PACKAGE_KEYS = [
    "summary",
    "stack_direction",
    "data_model_direction",
    "api_boundaries",
    "testing_strategy",
    "security_assumptions",
]

ARCHITECT_REQUIRED_ADR_KEYS = [
    "title",
    "context",
    "decision",
    "consequences",
    "alternatives_considered",
    "owner",
    "status",
]

ARCHITECT_REQUIRED_BOUNDARY_KEYS = [
    "name",
    "responsibilities",
    "owned_paths",
    "interfaces",
]

ENGINEERING_LEAD_REQUIRED_PROMPT_MARKERS = [
    "ENGINEERING LEAD PROMPT",
    "Role Boundary",
    "Input Contract",
    "Output Contract",
    "review",
    "worker_review",
    "implementation_evidence",
    "code_audit",
    "audit_scope",
    "follow_up_task_proposals",
    "merge_readiness_review",
    "failure_triage_review",
    "recommended_failure_reports",
    "failure_triage_recommendation",
    "post_merge_validation_recommendation",
    "sprint_planning_readiness",
    "questions_for_pm",
    "Do Not",
]

ENGINEERING_LEAD_REQUIRED_OUTPUT_KEYS = [
    "review",
    "architecture_alignment",
    "team_boundary_feedback",
    "sprint_planning_readiness",
    "questions_for_pm",
    "next_action",
]

ARCHITECTURE_REENTRY_GATE_REQUIRED_PROMPT_MARKERS = [
    "ARCHITECTURE RE-ENTRY GATE PROMPT",
    "Role Boundary",
    "Input Contract",
    "Output Contract",
    "rerun_architecture",
    "operator_decision",
    "no_rerun",
    "PM clarifications",
    "Do Not",
]

ENGINEERING_LEAD_REQUIRED_REVIEW_KEYS = [
    "reviewer_role",
    "verdict",
    "findings",
    "required_changes",
    "risks",
]

ENGINEERING_LEAD_WORKER_REVIEW_REQUIRED_OUTPUT_KEYS = [
    "worker_review",
    "implementation_evidence",
    "acceptance_criteria_review",
    "maintainability_readability_review",
    "boundary_review",
    "operator_recommendation",
    "next_action",
]

ENGINEERING_LEAD_WORKER_REVIEW_REQUIRED_REVIEW_KEYS = [
    "reviewer_role",
    "worker_run_id",
    "task_id",
    "verdict",
    "findings",
    "required_changes",
    "risks",
    "follow_up_recommendations",
]

ENGINEERING_LEAD_CODE_AUDIT_REQUIRED_OUTPUT_KEYS = [
    "code_audit",
    "audit_scope",
    "risk_review",
    "next_action",
]

ENGINEERING_LEAD_CODE_AUDIT_REQUIRED_AUDIT_KEYS = [
    "reviewer_role",
    "project_id",
    "trigger_id",
    "verdict",
    "summary",
    "findings",
    "recommendations",
    "follow_up_proposals",
]

ENGINEERING_LEAD_FOLLOW_UP_REQUIRED_OUTPUT_KEYS = [
    "follow_up_task_proposals",
    "proposal_review",
    "next_action",
]

ENGINEERING_LEAD_FOLLOW_UP_REQUIRED_PROPOSAL_KEYS = [
    "source_type",
    "source_id",
    "project_id",
    "sprint_plan_id",
    "title",
    "goal",
    "owner_role",
    "owned_paths",
    "acceptance_criteria",
    "test_expectations",
    "dependencies",
    "required_capabilities",
    "risk_notes",
    "operator_rationale",
]

ENGINEERING_LEAD_MERGE_READINESS_REQUIRED_OUTPUT_KEYS = [
    "merge_readiness_review",
    "evidence_review",
    "failure_triage_recommendation",
    "post_merge_validation_recommendation",
    "next_action",
]

ENGINEERING_LEAD_MERGE_READINESS_REQUIRED_REVIEW_KEYS = [
    "reviewer_role",
    "merge_readiness_check_id",
    "worker_run_id",
    "task_id",
    "recommendation",
    "findings",
    "required_actions",
    "risks",
]

ENGINEERING_LEAD_FAILURE_TRIAGE_REQUIRED_OUTPUT_KEYS = [
    "failure_triage_review",
    "recommended_failure_reports",
    "reconciliation_review",
    "operator_review",
    "next_action",
]

ENGINEERING_LEAD_FAILURE_TRIAGE_REQUIRED_REVIEW_KEYS = [
    "reviewer_role",
    "merge_readiness_check_id",
    "project_id",
    "task_id",
    "worker_run_id",
    "verdict",
    "summary",
    "findings",
    "risks",
]

ENGINEERING_LEAD_FAILURE_TRIAGE_REQUIRED_REPORT_KEYS = [
    "source_type",
    "failure_class",
    "severity",
    "summary",
    "root_cause",
    "evidence_refs",
    "recommended_action",
    "operator_attention_required",
]

SPRINT_PLANNER_REQUIRED_PROMPT_MARKERS = [
    "SPRINT PLANNER PROMPT",
    "Role Boundary",
    "Input Contract",
    "Output Contract",
    "sprint_plan",
    "task_candidates",
    "capability_review",
    "Do Not",
]

SPRINT_PLANNER_REQUIRED_OUTPUT_KEYS = [
    "sprint_plan",
    "task_candidates",
    "capability_review",
    "risks",
    "next_action",
]

SPRINT_PLANNER_REQUIRED_PLAN_KEYS = [
    "project_id",
    "architecture_package_id",
    "architecture_revision_id",
    "number",
    "goal",
]

SPRINT_PLANNER_REQUIRED_TASK_KEYS = [
    "title",
    "goal",
    "owner_role",
    "owned_paths",
    "acceptance_criteria",
    "test_expectations",
]

WORKER_REQUIRED_PROMPT_MARKERS = [
    "WORKER IMPLEMENTATION PROMPT",
    "Role Boundary",
    "Input Contract",
    "Output Contract",
    "worker_plan",
    "tool_requests",
    "worker_result",
    "context_bundle",
    "Do Not",
]

WORKER_REQUIRED_OUTPUT_KEYS = [
    "task_understanding",
    "facts_unknowns_assumptions",
    "worker_plan",
    "execution_notes",
    "worker_result",
    "validation",
    "what_could_make_this_look_done_while_still_wrong",
    "next_action",
]

WORKER_REQUIRED_TASK_UNDERSTANDING_KEYS = [
    "goal",
    "constraints",
    "expected_result",
    "implicit_requirements",
    "non_goals",
    "ambiguities",
]

WORKER_REQUIRED_PLAN_KEYS = [
    "summary",
    "affected_files",
    "tool_requests",
    "risks",
    "deferred",
    "validation_method",
]

WORKER_REQUIRED_RESULT_KEYS = [
    "changed_files",
    "tool_request_ids",
    "tests_run",
    "test_status",
    "failures",
    "acceptance_criteria_coverage",
    "notes",
    "unresolved_questions",
]

WORKER_RESULT_SUMMARY_REQUIRED_PROMPT_MARKERS = [
    "WORKER RESULT SUMMARY PROMPT",
    "Role Boundary",
    "Input Contract",
    "Output Contract",
    "result_summary",
    "evidence_summary",
    "review_readiness",
    "Do Not",
]

WORKER_RESULT_SUMMARY_REQUIRED_OUTPUT_KEYS = [
    "result_summary",
    "evidence_summary",
    "review_readiness",
    "next_action",
]

WORKER_RESULT_SUMMARY_REQUIRED_RESULT_KEYS = [
    "worker_run_id",
    "task_id",
    "summary",
    "changed_files",
    "tests_run",
    "test_status",
    "failures",
    "acceptance_criteria_coverage",
    "unresolved_questions",
]

WORKER_RESULT_SUMMARY_REQUIRED_EVIDENCE_KEYS = [
    "tool_request_ids",
    "facts",
    "missing_evidence",
    "operator_attention_required",
]

WORKER_RESULT_SUMMARY_REQUIRED_READINESS_KEYS = [
    "ready_for_engineering_lead_review",
    "reason",
]


@dataclass(frozen=True)
class PromptCheckResult:
    passed: bool
    missing: list[str]


def evaluate_pm_prompt_text(text: str) -> PromptCheckResult:
    missing = [marker for marker in PM_REQUIRED_PROMPT_MARKERS if marker not in text]
    return PromptCheckResult(passed=not missing, missing=missing)


def evaluate_pm_prompt_file(path: str | Path) -> PromptCheckResult:
    return evaluate_pm_prompt_text(Path(path).read_text(encoding="utf-8"))


def evaluate_architect_prompt_text(text: str) -> PromptCheckResult:
    missing = [marker for marker in ARCHITECT_REQUIRED_PROMPT_MARKERS if marker not in text]
    return PromptCheckResult(passed=not missing, missing=missing)


def evaluate_architect_prompt_file(path: str | Path) -> PromptCheckResult:
    return evaluate_architect_prompt_text(Path(path).read_text(encoding="utf-8"))


def evaluate_engineering_lead_prompt_text(text: str) -> PromptCheckResult:
    missing = [marker for marker in ENGINEERING_LEAD_REQUIRED_PROMPT_MARKERS if marker not in text]
    return PromptCheckResult(passed=not missing, missing=missing)


def evaluate_engineering_lead_prompt_file(path: str | Path) -> PromptCheckResult:
    return evaluate_engineering_lead_prompt_text(Path(path).read_text(encoding="utf-8"))


def evaluate_architecture_reentry_gate_prompt_text(text: str) -> PromptCheckResult:
    missing = [marker for marker in ARCHITECTURE_REENTRY_GATE_REQUIRED_PROMPT_MARKERS if marker not in text]
    return PromptCheckResult(passed=not missing, missing=missing)


def evaluate_architecture_reentry_gate_prompt_file(path: str | Path) -> PromptCheckResult:
    return evaluate_architecture_reentry_gate_prompt_text(Path(path).read_text(encoding="utf-8"))


def evaluate_sprint_planner_prompt_text(text: str) -> PromptCheckResult:
    missing = [marker for marker in SPRINT_PLANNER_REQUIRED_PROMPT_MARKERS if marker not in text]
    return PromptCheckResult(passed=not missing, missing=missing)


def evaluate_sprint_planner_prompt_file(path: str | Path) -> PromptCheckResult:
    return evaluate_sprint_planner_prompt_text(Path(path).read_text(encoding="utf-8"))


def evaluate_worker_prompt_text(text: str) -> PromptCheckResult:
    missing = [marker for marker in WORKER_REQUIRED_PROMPT_MARKERS if marker not in text]
    return PromptCheckResult(passed=not missing, missing=missing)


def evaluate_worker_prompt_file(path: str | Path) -> PromptCheckResult:
    return evaluate_worker_prompt_text(Path(path).read_text(encoding="utf-8"))


def evaluate_worker_result_summary_prompt_text(text: str) -> PromptCheckResult:
    missing = [marker for marker in WORKER_RESULT_SUMMARY_REQUIRED_PROMPT_MARKERS if marker not in text]
    return PromptCheckResult(passed=not missing, missing=missing)


def evaluate_worker_result_summary_prompt_file(path: str | Path) -> PromptCheckResult:
    return evaluate_worker_result_summary_prompt_text(Path(path).read_text(encoding="utf-8"))


def validate_pm_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in PM_REQUIRED_OUTPUT_KEYS if key not in data]
    requirements = data.get("requirements_update", {})
    if not isinstance(requirements, dict):
        missing.append("requirements_update must be object")
        requirements = {}
    missing.extend(
        f"requirements_update.{key}" for key in PM_REQUIRED_REQUIREMENTS_KEYS if key not in requirements
    )
    completeness = data.get("completeness", {})
    if not isinstance(completeness, dict):
        missing.append("completeness must be object")
    else:
        for key in ["complete", "missing_fields", "reason"]:
            if key not in completeness:
                missing.append(f"completeness.{key}")
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_architect_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in ARCHITECT_REQUIRED_OUTPUT_KEYS if key not in data]
    readiness = data.get("approval_readiness", {})
    readiness_has_blockers = (
        isinstance(readiness, dict)
        and readiness.get("ready") is False
        and isinstance(readiness.get("blockers"), list)
        and bool(readiness["blockers"])
    )
    package = _object(data.get("architecture_package"), "architecture_package", missing)
    for key in ARCHITECT_REQUIRED_PACKAGE_KEYS:
        if key not in package:
            missing.append(f"architecture_package.{key}")
    if not readiness_has_blockers:
        _require_list(package, "architecture_package.api_boundaries", missing)
        _require_list(package, "architecture_package.security_assumptions", missing)
    adrs = _list(data.get("adrs"), "adrs", missing)
    if not readiness_has_blockers and not adrs:
        missing.append("adrs must not be empty")
    for index, adr in enumerate(adrs):
        item = _object(adr, f"adrs[{index}]", missing)
        for key in ARCHITECT_REQUIRED_ADR_KEYS:
            if key not in item:
                missing.append(f"adrs[{index}].{key}")
        _require_list(item, f"adrs[{index}].alternatives_considered", missing)
    boundaries = _list(data.get("team_boundaries"), "team_boundaries", missing)
    for index, boundary in enumerate(boundaries):
        item = _object(boundary, f"team_boundaries[{index}]", missing)
        for key in ARCHITECT_REQUIRED_BOUNDARY_KEYS:
            if key not in item:
                missing.append(f"team_boundaries[{index}].{key}")
        _require_list(item, f"team_boundaries[{index}].responsibilities", missing)
        _require_list(item, f"team_boundaries[{index}].owned_paths", missing)
        _require_list(item, f"team_boundaries[{index}].interfaces", missing)
    readiness = _object(data.get("approval_readiness"), "approval_readiness", missing)
    for key in ["ready", "blockers", "required_reviews"]:
        if key not in readiness:
            missing.append(f"approval_readiness.{key}")
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_engineering_lead_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in ENGINEERING_LEAD_REQUIRED_OUTPUT_KEYS if key not in data]
    review = _object(data.get("review"), "review", missing)
    for key in ENGINEERING_LEAD_REQUIRED_REVIEW_KEYS:
        if key not in review:
            missing.append(f"review.{key}")
    _require_list(review, "review.findings", missing)
    alignment = _object(data.get("architecture_alignment"), "architecture_alignment", missing)
    for key in ["aligned", "concerns"]:
        if key not in alignment:
            missing.append(f"architecture_alignment.{key}")
    readiness = _object(data.get("sprint_planning_readiness"), "sprint_planning_readiness", missing)
    for key in ["ready", "blockers"]:
        if key not in readiness:
            missing.append(f"sprint_planning_readiness.{key}")
    _list(data.get("team_boundary_feedback"), "team_boundary_feedback", missing)
    _list(data.get("questions_for_pm"), "questions_for_pm", missing)
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_architecture_reentry_gate_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing: list[str] = []
    decision = data.get("decision")
    if decision not in {"rerun_architecture", "operator_decision", "no_rerun"}:
        missing.append("decision must be rerun_architecture, operator_decision, or no_rerun")
    if not isinstance(data.get("reason"), str) or not data["reason"].strip():
        missing.append("reason")
    if not isinstance(data.get("required_changes"), list):
        missing.append("required_changes")
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_engineering_lead_worker_review_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in ENGINEERING_LEAD_WORKER_REVIEW_REQUIRED_OUTPUT_KEYS if key not in data]
    review = _object(data.get("worker_review"), "worker_review", missing)
    for key in ENGINEERING_LEAD_WORKER_REVIEW_REQUIRED_REVIEW_KEYS:
        if key not in review:
            missing.append(f"worker_review.{key}")
    for key in ["findings", "required_changes", "risks", "follow_up_recommendations"]:
        if key in review and not isinstance(review[key], list):
            missing.append(f"worker_review.{key} must be list")
    evidence = _object(data.get("implementation_evidence"), "implementation_evidence", missing)
    for key in ["changed_files_reviewed", "tool_request_ids_reviewed", "tests_reviewed", "missing_evidence"]:
        if key not in evidence:
            missing.append(f"implementation_evidence.{key}")
        elif not isinstance(evidence[key], list):
            missing.append(f"implementation_evidence.{key} must be list")
    acceptance = _object(data.get("acceptance_criteria_review"), "acceptance_criteria_review", missing)
    for key in ["covered", "not_covered", "concerns"]:
        if key not in acceptance:
            missing.append(f"acceptance_criteria_review.{key}")
        elif not isinstance(acceptance[key], list):
            missing.append(f"acceptance_criteria_review.{key} must be list")
    maintainability = _object(
        data.get("maintainability_readability_review"),
        "maintainability_readability_review",
        missing,
    )
    for key in [
        "file_placement_concerns",
        "cohesion_concerns",
        "abstraction_concerns",
        "single_use_helper_concerns",
        "traceability_concerns",
        "required_changes",
    ]:
        if key not in maintainability:
            missing.append(f"maintainability_readability_review.{key}")
        elif not isinstance(maintainability[key], list):
            missing.append(f"maintainability_readability_review.{key} must be list")
    boundary = _object(data.get("boundary_review"), "boundary_review", missing)
    for key in ["owned_paths_respected", "concerns"]:
        if key not in boundary:
            missing.append(f"boundary_review.{key}")
    if "concerns" in boundary and not isinstance(boundary["concerns"], list):
        missing.append("boundary_review.concerns must be list")
    recommendation = _object(data.get("operator_recommendation"), "operator_recommendation", missing)
    for key in ["decision", "reason"]:
        if key not in recommendation:
            missing.append(f"operator_recommendation.{key}")
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_engineering_lead_code_audit_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in ENGINEERING_LEAD_CODE_AUDIT_REQUIRED_OUTPUT_KEYS if key not in data]
    audit = _object(data.get("code_audit"), "code_audit", missing)
    for key in ENGINEERING_LEAD_CODE_AUDIT_REQUIRED_AUDIT_KEYS:
        if key not in audit:
            missing.append(f"code_audit.{key}")
    for key in ["findings", "recommendations", "follow_up_proposals"]:
        if key in audit and not isinstance(audit[key], list):
            missing.append(f"code_audit.{key} must be list")
    for index, finding in enumerate(audit.get("findings", []) if isinstance(audit.get("findings"), list) else []):
        item = _object(finding, f"code_audit.findings[{index}]", missing)
        for key in ["severity", "category", "path", "summary", "evidence", "recommendation"]:
            if key not in item:
                missing.append(f"code_audit.findings[{index}].{key}")
        if "evidence" in item and not isinstance(item["evidence"], list):
            missing.append(f"code_audit.findings[{index}].evidence must be list")
    scope = _object(data.get("audit_scope"), "audit_scope", missing)
    for key in ["changed_files_reviewed", "worker_run_ids_reviewed", "code_intelligence_refs", "excluded_paths"]:
        if key not in scope:
            missing.append(f"audit_scope.{key}")
        elif not isinstance(scope[key], list):
            missing.append(f"audit_scope.{key} must be list")
    risk = _object(data.get("risk_review"), "risk_review", missing)
    for key in ["blocks_new_worker_runs", "block_reason", "operator_attention_required"]:
        if key not in risk:
            missing.append(f"risk_review.{key}")
    if "operator_attention_required" in risk and not isinstance(risk["operator_attention_required"], list):
        missing.append("risk_review.operator_attention_required must be list")
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_engineering_lead_follow_up_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in ENGINEERING_LEAD_FOLLOW_UP_REQUIRED_OUTPUT_KEYS if key not in data]
    ready_for_operator = data.get("proposal_review", {}).get("ready_for_operator") is True
    proposals = _list(data.get("follow_up_task_proposals"), "follow_up_task_proposals", missing)
    if not proposals:
        missing.append("follow_up_task_proposals must not be empty")
    for index, proposal in enumerate(proposals):
        item = _object(proposal, f"follow_up_task_proposals[{index}]", missing)
        for key in ENGINEERING_LEAD_FOLLOW_UP_REQUIRED_PROPOSAL_KEYS:
            if key not in item:
                missing.append(f"follow_up_task_proposals[{index}].{key}")
        for key in [
            "owned_paths",
            "acceptance_criteria",
            "test_expectations",
            "dependencies",
            "required_capabilities",
            "risk_notes",
        ]:
            if key in item and not isinstance(item[key], list):
                missing.append(f"follow_up_task_proposals[{index}].{key} must be list")
        for key in ["owned_paths", "acceptance_criteria"]:
            if key in item and isinstance(item[key], list) and not item[key]:
                missing.append(f"follow_up_task_proposals[{index}].{key} must not be empty")
        if ready_for_operator and "test_expectations" in item and isinstance(item["test_expectations"], list):
            if not item["test_expectations"]:
                missing.append(f"follow_up_task_proposals[{index}].test_expectations must not be empty")
    review = _object(data.get("proposal_review"), "proposal_review", missing)
    for key in ["ready_for_operator", "missing_information", "risks"]:
        if key not in review:
            missing.append(f"proposal_review.{key}")
    for key in ["missing_information", "risks"]:
        if key in review and not isinstance(review[key], list):
            missing.append(f"proposal_review.{key} must be list")
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_engineering_lead_merge_readiness_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in ENGINEERING_LEAD_MERGE_READINESS_REQUIRED_OUTPUT_KEYS if key not in data]
    review = _object(data.get("merge_readiness_review"), "merge_readiness_review", missing)
    for key in ENGINEERING_LEAD_MERGE_READINESS_REQUIRED_REVIEW_KEYS:
        if key not in review:
            missing.append(f"merge_readiness_review.{key}")
    for key in ["findings", "required_actions", "risks"]:
        if key in review and not isinstance(review[key], list):
            missing.append(f"merge_readiness_review.{key} must be list")
    evidence = _object(data.get("evidence_review"), "evidence_review", missing)
    for key in [
        "required_test_evidence_reviewed",
        "ownership_reviewed",
        "tool_failure_reviewed",
        "conflict_reviewed",
        "missing_evidence",
    ]:
        if key not in evidence:
            missing.append(f"evidence_review.{key}")
    for key in ["required_test_evidence_reviewed", "missing_evidence"]:
        if key in evidence and not isinstance(evidence[key], list):
            missing.append(f"evidence_review.{key} must be list")
    for key in ["ownership_reviewed", "tool_failure_reviewed", "conflict_reviewed"]:
        if key in evidence and not isinstance(evidence[key], dict):
            missing.append(f"evidence_review.{key} must be object")
    triage = _object(data.get("failure_triage_recommendation"), "failure_triage_recommendation", missing)
    for key in [
        "create_failure_reports",
        "expected_failure_classes",
        "reconciliation_needed",
        "operator_attention_required",
    ]:
        if key not in triage:
            missing.append(f"failure_triage_recommendation.{key}")
    for key in ["expected_failure_classes", "operator_attention_required"]:
        if key in triage and not isinstance(triage[key], list):
            missing.append(f"failure_triage_recommendation.{key} must be list")
    validation = _object(
        data.get("post_merge_validation_recommendation"),
        "post_merge_validation_recommendation",
        missing,
    )
    for key in ["required", "commands_to_run", "reason"]:
        if key not in validation:
            missing.append(f"post_merge_validation_recommendation.{key}")
    if "commands_to_run" in validation and not isinstance(validation["commands_to_run"], list):
        missing.append("post_merge_validation_recommendation.commands_to_run must be list")
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_engineering_lead_failure_triage_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in ENGINEERING_LEAD_FAILURE_TRIAGE_REQUIRED_OUTPUT_KEYS if key not in data]
    review = _object(data.get("failure_triage_review"), "failure_triage_review", missing)
    for key in ENGINEERING_LEAD_FAILURE_TRIAGE_REQUIRED_REVIEW_KEYS:
        if key not in review:
            missing.append(f"failure_triage_review.{key}")
    for key in ["findings", "risks"]:
        if key in review and not isinstance(review[key], list):
            missing.append(f"failure_triage_review.{key} must be list")
    reports = _list(data.get("recommended_failure_reports"), "recommended_failure_reports", missing)
    for index, report in enumerate(reports):
        item = _object(report, f"recommended_failure_reports[{index}]", missing)
        for key in ENGINEERING_LEAD_FAILURE_TRIAGE_REQUIRED_REPORT_KEYS:
            if key not in item:
                missing.append(f"recommended_failure_reports[{index}].{key}")
        for key in ["evidence_refs", "operator_attention_required"]:
            if key in item and not isinstance(item[key], list):
                missing.append(f"recommended_failure_reports[{index}].{key} must be list")
    reconciliation = _object(data.get("reconciliation_review"), "reconciliation_review", missing)
    for key in ["needed", "conflict_paths", "reason"]:
        if key not in reconciliation:
            missing.append(f"reconciliation_review.{key}")
    if "conflict_paths" in reconciliation and not isinstance(reconciliation["conflict_paths"], list):
        missing.append("reconciliation_review.conflict_paths must be list")
    operator = _object(data.get("operator_review"), "operator_review", missing)
    for key in ["attention_required", "safe_to_continue"]:
        if key not in operator:
            missing.append(f"operator_review.{key}")
    if "attention_required" in operator and not isinstance(operator["attention_required"], list):
        missing.append("operator_review.attention_required must be list")
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_sprint_planner_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in SPRINT_PLANNER_REQUIRED_OUTPUT_KEYS if key not in data]
    plan = _object(data.get("sprint_plan"), "sprint_plan", missing)
    for key in SPRINT_PLANNER_REQUIRED_PLAN_KEYS:
        if key not in plan:
            missing.append(f"sprint_plan.{key}")
    tasks = _list(data.get("task_candidates"), "task_candidates", missing)
    if not tasks:
        missing.append("task_candidates must not be empty")
    for index, task in enumerate(tasks):
        item = _object(task, f"task_candidates[{index}]", missing)
        for key in SPRINT_PLANNER_REQUIRED_TASK_KEYS:
            if key not in item:
                missing.append(f"task_candidates[{index}].{key}")
        _require_list(item, f"task_candidates[{index}].owned_paths", missing)
        _require_list(item, f"task_candidates[{index}].acceptance_criteria", missing)
        _require_list(item, f"task_candidates[{index}].test_expectations", missing)
    capability_review = _object(data.get("capability_review"), "capability_review", missing)
    for key in ["required_capabilities", "known_gaps", "waiver_recommendations"]:
        if key not in capability_review:
            missing.append(f"capability_review.{key}")
        elif not isinstance(capability_review[key], list):
            missing.append(f"capability_review.{key} must be list")
    _list(data.get("risks"), "risks", missing)
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_worker_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in WORKER_REQUIRED_OUTPUT_KEYS if key not in data]
    task_understanding = _object(data.get("task_understanding"), "task_understanding", missing)
    for key in WORKER_REQUIRED_TASK_UNDERSTANDING_KEYS:
        if key not in task_understanding:
            missing.append(f"task_understanding.{key}")
    for key in ["constraints", "implicit_requirements", "non_goals", "ambiguities"]:
        if key in task_understanding and not isinstance(task_understanding[key], list):
            missing.append(f"task_understanding.{key} must be list")
    facts = _object(data.get("facts_unknowns_assumptions"), "facts_unknowns_assumptions", missing)
    for key in ["facts", "unknowns", "assumptions"]:
        if key not in facts:
            missing.append(f"facts_unknowns_assumptions.{key}")
        elif not isinstance(facts[key], list):
            missing.append(f"facts_unknowns_assumptions.{key} must be list")
    plan = _object(data.get("worker_plan"), "worker_plan", missing)
    for key in WORKER_REQUIRED_PLAN_KEYS:
        if key not in plan:
            missing.append(f"worker_plan.{key}")
    for key in ["affected_files", "tool_requests", "risks", "deferred", "validation_method"]:
        if key in plan and not isinstance(plan[key], list):
            missing.append(f"worker_plan.{key} must be list")
    result = _object(data.get("worker_result"), "worker_result", missing)
    for key in WORKER_REQUIRED_RESULT_KEYS:
        if key not in result:
            missing.append(f"worker_result.{key}")
    for key in [
        "changed_files",
        "tool_request_ids",
        "tests_run",
        "failures",
        "acceptance_criteria_coverage",
        "unresolved_questions",
    ]:
        if key in result and not isinstance(result[key], list):
            missing.append(f"worker_result.{key} must be list")
    validation = _object(data.get("validation"), "validation", missing)
    for key in ["proven", "tested", "uncertain", "readiness"]:
        if key not in validation:
            missing.append(f"validation.{key}")
    for key in ["proven", "tested", "uncertain"]:
        if key in validation and not isinstance(validation[key], list):
            missing.append(f"validation.{key} must be list")
    _list(data.get("execution_notes"), "execution_notes", missing)
    _list(
        data.get("what_could_make_this_look_done_while_still_wrong"),
        "what_could_make_this_look_done_while_still_wrong",
        missing,
    )
    return PromptCheckResult(passed=not missing, missing=missing)


def validate_worker_result_summary_output(payload: str | dict[str, Any]) -> PromptCheckResult:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in WORKER_RESULT_SUMMARY_REQUIRED_OUTPUT_KEYS if key not in data]
    summary = _object(data.get("result_summary"), "result_summary", missing)
    for key in WORKER_RESULT_SUMMARY_REQUIRED_RESULT_KEYS:
        if key not in summary:
            missing.append(f"result_summary.{key}")
    for key in [
        "changed_files",
        "tests_run",
        "failures",
        "acceptance_criteria_coverage",
        "unresolved_questions",
    ]:
        if key in summary and not isinstance(summary[key], list):
            missing.append(f"result_summary.{key} must be list")
    evidence = _object(data.get("evidence_summary"), "evidence_summary", missing)
    for key in WORKER_RESULT_SUMMARY_REQUIRED_EVIDENCE_KEYS:
        if key not in evidence:
            missing.append(f"evidence_summary.{key}")
    for key in ["tool_request_ids", "facts", "missing_evidence", "operator_attention_required"]:
        if key in evidence and not isinstance(evidence[key], list):
            missing.append(f"evidence_summary.{key} must be list")
    readiness = _object(data.get("review_readiness"), "review_readiness", missing)
    for key in WORKER_RESULT_SUMMARY_REQUIRED_READINESS_KEYS:
        if key not in readiness:
            missing.append(f"review_readiness.{key}")
    return PromptCheckResult(passed=not missing, missing=missing)


def _object(value: Any, field_name: str, missing: list[str]) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    missing.append(f"{field_name} must be object")
    return {}


def _list(value: Any, field_name: str, missing: list[str]) -> list[Any]:
    if isinstance(value, list):
        return value
    missing.append(f"{field_name} must be list")
    return []


def _require_list(value: dict[str, Any], field_name: str, missing: list[str]) -> None:
    key = field_name.rsplit(".", 1)[-1]
    if key not in value:
        return
    items = value[key]
    if not isinstance(items, list):
        missing.append(f"{field_name} must be list")
    elif not items:
        missing.append(f"{field_name} must not be empty")
