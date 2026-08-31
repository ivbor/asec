from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import uuid
from pathlib import Path

from ..monitoring.artifacts import now
from ..monitoring.artifacts import write_artifact
from ..monitoring.audit import record_event
from ..runtime.config import Config
from .storage.repositories import prompts as prompt_repo


ROLE_BY_FILE = {
    "project_manager.md": "project_manager",
    "engineering_lead.md": "engineering_lead",
    "software_architect.md": "software_architect",
    "sprint_planner.md": "sprint_planner",
    "team_and_team_lead.md": "team_and_team_lead",
    "general_software_engineer.md": "general_software_engineer",
}

PROMPT_METADATA = {
    "project_manager.md": {
        "version": "current",
        "status": "draft",
        "notes": "Structured PM prompt with static contract tests.",
    },
    "software_architect.md": {
        "version": "current",
        "status": "draft",
        "notes": "Structured architect prompt with static contract tests.",
    },
    "engineering_lead.md": {
        "version": "current",
        "status": "draft",
        "notes": "Structured architecture and worker-review prompt with static contract tests.",
    },
    "sprint_planner.md": {
        "version": "current",
        "status": "draft",
        "notes": "Structured sprint-planner prompt with static and replay-capable model-call tests.",
    },
    "team_and_team_lead.md": {
        "version": "current",
        "status": "draft",
        "notes": "Structured worker-team and team-lead prompt with maintainability review guidance.",
    },
    "general_software_engineer.md": {
        "version": "current",
        "status": "draft",
        "notes": "Structured worker implementation prompt with static contract tests.",
    }
}


def scan_prompt_seeds(config: Config) -> list[tuple[Path, str]]:
    if not config.prompts_dir.exists():
        return []
    seeds = []
    for path in sorted(config.prompts_dir.glob("*.md")):
        role = ROLE_BY_FILE.get(path.name, path.stem)
        seeds.append((path, role))
    return seeds


def register_prompt_seeds(conn: DatabaseConnection, config: Config, *, actor: str = "operator") -> list[str]:
    prompt_ids = []
    for path, role in scan_prompt_seeds(config):
        source_path = _prompt_source_path(path, config)
        metadata = PROMPT_METADATA.get(path.name, {})
        version = metadata.get("version", "seed-1")
        status = metadata.get("status", "seed")
        notes = metadata.get("notes", "Imported from supervised manual prompt seed.")
        existing = prompt_repo.get_prompt_definition(conn, source_path=source_path, version=version)
        if existing:
            if not existing["input_schema_ref"] or not existing["output_schema_ref"]:
                input_schema_ref, output_schema_ref = _schema_refs(conn, config, path.name, role, actor=actor)
                prompt_repo.update_prompt_schema_refs(
                    conn,
                    prompt_id=existing["id"],
                    input_schema_ref=existing["input_schema_ref"] or input_schema_ref,
                    output_schema_ref=existing["output_schema_ref"] or output_schema_ref,
                )
            prompt_ids.append(existing["id"])
            continue
        input_schema_ref, output_schema_ref = _schema_refs(conn, config, path.name, role, actor=actor)
        prompt_id = str(uuid.uuid4())
        prompt_repo.insert_prompt_definition(
            conn,
            prompt_id=prompt_id,
            role=role,
            source_path=source_path,
            version=version,
            status=status,
            notes=notes,
            input_schema_ref=input_schema_ref,
            output_schema_ref=output_schema_ref,
            created_at=now(),
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="prompt.registered",
            target_type="prompt_definition",
            target_id=prompt_id,
            metadata={"role": role, "source_path": source_path},
        )
        prompt_ids.append(prompt_id)
    return prompt_ids


def list_prompts(conn: DatabaseConnection) -> list[sqlite3.Row]:
    return prompt_repo.list_prompt_definitions(conn)


def _prompt_source_path(path: Path, config: Config) -> str:
    try:
        return str(path.relative_to(config.root))
    except ValueError:
        return str(path.relative_to(config.prompts_dir.parent))


def _schema_refs(
    conn: DatabaseConnection,
    config: Config,
    file_name: str,
    role: str,
    *,
    actor: str,
) -> tuple[str, str]:
    input_ref = write_artifact(
        conn,
        config,
        "prompt_definition",
        _input_schema(role),
        created_by=actor,
        suffix=".input-schema.json",
    )
    output_ref = write_artifact(
        conn,
        config,
        "prompt_definition",
        _output_schema(file_name, role),
        created_by=actor,
        suffix=".output-schema.json",
    )
    return input_ref, output_ref


def _input_schema(role: str) -> dict[str, object]:
    return {
        "schema_version": 1,
        "role": role,
        "type": "object",
        "additionalProperties": True,
        "required": ["context"],
        "properties": {"context": {"type": "object"}},
    }


def _output_schema(file_name: str, role: str) -> dict[str, object]:
    required = {
        "project_manager.md": [
            "mode",
            "client_response",
            "requirements_update",
            "questions",
            "completeness",
            "next_action",
        ],
        "software_architect.md": [
            "architecture_package",
            "adrs",
            "team_boundaries",
            "risks",
            "approval_readiness",
            "next_action",
        ],
        "engineering_lead.md": [
            "review",
            "architecture_alignment",
            "team_boundary_feedback",
            "sprint_planning_readiness",
            "questions_for_pm",
            "next_action",
        ],
        "sprint_planner.md": [
            "sprint_plan",
            "task_candidates",
            "capability_assumptions",
            "risks",
            "next_action",
        ],
        "team_and_team_lead.md": ["team_tasks", "coordination_plan", "risks", "next_action"],
        "general_software_engineer.md": ["result", "tool_requests", "deliverables", "next_action"],
    }.get(file_name, ["next_action"])
    return {
        "schema_version": 1,
        "role": role,
        "type": "object",
        "additionalProperties": True,
        "required": required,
    }
