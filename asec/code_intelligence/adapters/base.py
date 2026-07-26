from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class LanguageDetection:
    language: str
    adapter_name: str | None
    supported: bool
    detection_strength: str
    reason: str
    path: str | None = None
    manifest_paths: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ExtractedSymbolDescription:
    description: str
    source_type: str
    source_quality: str
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractedSymbol:
    symbol_type: str
    name: str
    qualified_name: str
    signature: str | None
    line_start: int | None
    line_end: int | None
    visibility: str
    parent_qualified_name: str | None = None
    descriptions: list[ExtractedSymbolDescription] = field(default_factory=list)


@dataclass(frozen=True)
class DependencyEdge:
    source_path: str
    target: str
    target_path: str | None
    dependency_type: str
    is_resolved: bool
    language: str


class CodeIntelligenceAdapter(Protocol):
    name: str
    language: str

    def supports_file(self, path: Path, repo_root: Path | None = None) -> bool:
        ...

    def detect_file(self, path: Path, repo_root: Path | None = None) -> LanguageDetection:
        ...

    def detect_project(self, repo_root: Path) -> LanguageDetection | None:
        ...

    def extract_symbols(self, path: Path, content: str) -> list[ExtractedSymbol]:
        ...

    def extract_dependencies(self, path: Path, content: str, *, source_path: str) -> list[DependencyEdge]:
        ...
