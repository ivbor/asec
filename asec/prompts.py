from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

from .artifacts import now
from .audit import record_event
from .config import Config
from .prompt_eval import evaluate_pm_prompt_file


ROLE_BY_FILE = {
    "project_manager.md": "project_manager",
    "engineering_lead.md": "engineering_lead",
    "software_architect.md": "software_architect",
    "team_and_team_lead.md": "team_and_team_lead",
    "general_software_engineer.md": "general_software_engineer",
}

PROMPT_METADATA = {
    "project_manager.md": {
        "version": "pm-v1",
        "status": "draft",
        "notes": "Structured Phase 1 PM prompt with static contract tests.",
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


def register_prompt_seeds(conn: sqlite3.Connection, config: Config, *, actor: str = "operator") -> list[str]:
    prompt_ids = []
    for path, role in scan_prompt_seeds(config):
        source_path = str(path.relative_to(config.root))
        metadata = PROMPT_METADATA.get(path.name, {})
        version = metadata.get("version", "seed-1")
        status = metadata.get("status", "seed")
        evaluation_status = _evaluation_status(path, role, status)
        notes = metadata.get("notes", "Imported from supervised manual prompt seed.")
        existing = conn.execute(
            "SELECT id FROM prompt_definitions WHERE source_path = ? AND version = ?",
            (source_path, version),
        ).fetchone()
        if existing:
            prompt_ids.append(existing["id"])
            continue
        prompt_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO prompt_definitions
                (id, role, source_path, version, status, input_schema_ref, output_schema_ref,
                 evaluation_status, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                prompt_id,
                role,
                source_path,
                version,
                status,
                None,
                None,
                evaluation_status,
                notes,
                now(),
            ),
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


def list_prompts(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(conn.execute("SELECT * FROM prompt_definitions ORDER BY role").fetchall())


def _evaluation_status(path: Path, role: str, status: str) -> str:
    if role == "project_manager" and status == "draft":
        result = evaluate_pm_prompt_file(path)
        return "static_passed" if result.passed else "static_failed"
    return "pending"
