from asec.code_intelligence import AdapterRegistry, detect_file_language, detect_project_languages


def test_file_language_detection_selects_python_adapter_for_python_file(tmp_path):
    source = tmp_path / "asec" / "projects.py"
    source.parent.mkdir()
    source.write_text("def create_project():\n    pass\n", encoding="utf-8")

    detection = detect_file_language("asec/projects.py", repo_root=tmp_path)

    assert detection.language == "python"
    assert detection.adapter_name == "python_ast"
    assert detection.supported is True
    assert detection.detection_strength == "exact"
    assert detection.reason == "matched .py extension"
    assert detection.path == "asec/projects.py"


def test_file_language_detection_reports_unsupported_files_explicitly(tmp_path):
    readme = tmp_path / "README.md"
    readme.write_text("# Docs\n", encoding="utf-8")

    detection = detect_file_language(readme, repo_root=tmp_path)

    assert detection.language == "unknown"
    assert detection.adapter_name is None
    assert detection.supported is False
    assert detection.detection_strength == "unsupported"
    assert detection.reason == "unsupported file extension: .md"
    assert detection.path == "README.md"


def test_project_language_detection_uses_python_manifest(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'sample'\n", encoding="utf-8")

    detections = detect_project_languages(tmp_path)

    assert len(detections) == 1
    assert detections[0].language == "python"
    assert detections[0].adapter_name == "python_ast"
    assert detections[0].supported is True
    assert detections[0].detection_strength == "manifest"
    assert detections[0].manifest_paths == ["pyproject.toml"]


def test_adapter_registry_exposes_registered_adapters():
    registry = AdapterRegistry()

    assert [adapter.name for adapter in registry.adapters] == ["python_ast"]
