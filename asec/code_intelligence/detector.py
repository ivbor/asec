from __future__ import annotations

from pathlib import Path

from .adapters import CodeIntelligenceAdapter, LanguageDetection, PythonAdapter


class AdapterRegistry:
    def __init__(self, adapters: list[CodeIntelligenceAdapter] | None = None) -> None:
        self._adapters = adapters or [PythonAdapter()]

    @property
    def adapters(self) -> list[CodeIntelligenceAdapter]:
        return list(self._adapters)

    def adapter_for_file(self, path: Path, repo_root: Path | None = None) -> CodeIntelligenceAdapter | None:
        for adapter in self._adapters:
            if adapter.supports_file(path, repo_root):
                return adapter
        return None

    def detect_file(self, path: str | Path, repo_root: str | Path | None = None) -> LanguageDetection:
        normalized_root = Path(repo_root).resolve() if repo_root is not None else None
        normalized_path = Path(path)
        if normalized_root is not None and not normalized_path.is_absolute():
            normalized_path = normalized_root / normalized_path
        adapter = self.adapter_for_file(normalized_path, normalized_root)
        if adapter is None:
            return _unsupported_detection(normalized_path, normalized_root)
        return adapter.detect_file(normalized_path, normalized_root)

    def detect_project(self, repo_root: str | Path) -> list[LanguageDetection]:
        normalized_root = Path(repo_root).resolve()
        detections = [
            detection
            for adapter in self._adapters
            if (detection := adapter.detect_project(normalized_root)) is not None
        ]
        return sorted(detections, key=lambda detection: detection.language)


def detect_file_language(
    path: str | Path,
    *,
    repo_root: str | Path | None = None,
    registry: AdapterRegistry | None = None,
) -> LanguageDetection:
    return (registry or AdapterRegistry()).detect_file(path, repo_root)


def detect_project_languages(
    repo_root: str | Path,
    *,
    registry: AdapterRegistry | None = None,
) -> list[LanguageDetection]:
    return (registry or AdapterRegistry()).detect_project(repo_root)


def _unsupported_detection(path: Path, repo_root: Path | None) -> LanguageDetection:
    suffix = path.suffix or "<none>"
    return LanguageDetection(
        language="unknown",
        adapter_name=None,
        supported=False,
        detection_strength="unsupported",
        reason=f"unsupported file extension: {suffix}",
        path=_relative_path(path, repo_root),
    )


def _relative_path(path: Path, repo_root: Path | None) -> str:
    if repo_root is None:
        return str(path)
    try:
        return str(path.relative_to(repo_root))
    except ValueError:
        return str(path)
