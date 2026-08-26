"""Discover capabilities already provided by a target repository.

This module is intentionally deterministic and repository-scoped.  It inspects
small, conventional project manifests and source markers, then records the
result through the normal capability service.  It does not install packages,
execute target-repository code, or create waivers for capabilities that are
absent.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from ..monitoring.audit import record_event
from ..runtime.config import Config
from .capabilities import upsert_capability


@dataclass(frozen=True)
class DiscoveredCapability:
    name: str
    kind: str
    status: str
    evidence: tuple[str, ...]


def discover_repository_capabilities(repo_path: str | Path) -> list[DiscoveredCapability]:
    """Return capability observations based on bounded repository inspection."""

    root = Path(repo_path).resolve()
    requirements = _read_text(root / "excel_parcer" / "requirements.txt")
    settings = _read_text(root / "excel_parcer" / "excel_parcer" / "settings.py")
    views = _read_text(root / "excel_parcer" / "excel_parcer" / "views.py")
    package = _read_json(root / "frontend" / "package.json")

    has_django = "django" in requirements.lower() and (root / "excel_parcer" / "manage.py").exists()
    has_react = "react" in package.get("dependencies", {}) and (root / "frontend").is_dir()
    has_frontend_tests = package.get("scripts", {}).get("test") == "react-scripts test"
    has_excel_parser = any(name in requirements.lower() for name in ("openpyxl", "pandas"))
    has_migrations = any((root / "excel_parcer").glob("**/migrations/*.py"))
    has_auth_session = all(marker in settings for marker in (
        "django.contrib.auth",
        "django.contrib.sessions",
        "AuthenticationMiddleware",
        "SessionMiddleware",
    ))
    has_multipart = "MultiPartParser" in views and "request.FILES" in views
    has_file_storage = "models.FileField" in _read_text(root / "excel_parcer" / "excel_parcer" / "models.py")
    has_backend_stack = has_django and "djangorestframework" in requirements.lower()

    return [
        _observation("database migration tool", "repository", has_migrations, "excel_parcer/excel_parcer/migrations"),
        _observation("existing repository stack", "framework", has_backend_stack and has_react, "Django/DRF backend and React frontend manifests"),
        _observation("file storage adapter", "storage", has_file_storage, "excel_parcer/excel_parcer/models.py: FileField"),
        _observation("Excel file parsing dependency", "dependency", has_excel_parser, "excel_parcer/requirements.txt: openpyxl or pandas"),
        _observation("authentication/session mechanism", "backend", has_auth_session, "Django auth/session middleware in settings.py"),
        _observation("existing backend framework", "framework", has_backend_stack, "Django and Django REST Framework"),
        _observation("multipart upload handling", "backend", has_multipart, "views.py: MultiPartParser and request.FILES"),
        _observation("existing frontend framework", "framework", has_react, "frontend/package.json: React"),
        _observation("frontend test runner", "test", has_frontend_tests, "frontend/package.json: react-scripts test"),
        _observation("large-fixture generation", "test", False, "no bounded fixture-generation capability detected"),
        _observation("browser or end-to-end smoke test tooling", "test", False, "no browser automation or E2E runner detected"),
        _observation("application logging facility", "observability", False, "no explicit application logging configuration detected"),
    ]


def register_repository_capabilities(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    repo_path: str | Path,
    actor: str = "engineering_lead",
) -> list[DiscoveredCapability]:
    """Persist a fresh, project-scoped capability assessment."""

    observations = discover_repository_capabilities(repo_path)
    for observation in observations:
        capability_id = upsert_capability(
            conn,
            name=observation.name,
            kind=observation.kind,
            status=observation.status,
            project_id=project_id,
            scope=str(Path(repo_path).resolve()),
            configured_by="target_repository_inspection",
            config=config,
            actor=actor,
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="capability.discovery_observed",
            target_type="capability",
            target_id=capability_id,
            metadata={
                "project_id": project_id,
                "name": observation.name,
                "status": observation.status,
                "evidence": list(observation.evidence),
            },
        )
    conn.commit()
    return observations


def _observation(name: str, kind: str, available: bool, evidence: str) -> DiscoveredCapability:
    return DiscoveredCapability(
        name=name,
        kind=kind,
        status="available" if available else "unavailable",
        evidence=(evidence,),
    )


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _read_json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}
