from pathlib import Path

from asec.control.target_capabilities import discover_repository_capabilities


def test_target_capability_discovery_detects_existing_excel_stack(tmp_path: Path):
    (tmp_path / "excel_parcer" / "excel_parcer" / "migrations").mkdir(parents=True)
    (tmp_path / "frontend").mkdir()
    (tmp_path / "excel_parcer" / "manage.py").write_text("", encoding="utf-8")
    (tmp_path / "excel_parcer" / "requirements.txt").write_text(
        "django\ndjangorestframework\nopenpyxl\n", encoding="utf-8"
    )
    (tmp_path / "excel_parcer" / "excel_parcer" / "migrations" / "0001_initial.py").write_text("", encoding="utf-8")
    (tmp_path / "excel_parcer" / "excel_parcer" / "settings.py").write_text(
        "django.contrib.auth django.contrib.sessions AuthenticationMiddleware SessionMiddleware",
        encoding="utf-8",
    )
    (tmp_path / "excel_parcer" / "excel_parcer" / "views.py").write_text(
        "MultiPartParser request.FILES", encoding="utf-8"
    )
    (tmp_path / "excel_parcer" / "excel_parcer" / "models.py").write_text(
        "models.FileField", encoding="utf-8"
    )
    (tmp_path / "frontend" / "package.json").write_text(
        '{"dependencies":{"react":"18"},"scripts":{"test":"react-scripts test"}}',
        encoding="utf-8",
    )

    discovered = {item.name: item for item in discover_repository_capabilities(tmp_path)}

    assert discovered["database migration tool"].status == "available"
    assert discovered["Excel file parsing dependency"].status == "available"
    assert discovered["multipart upload handling"].status == "available"
    assert discovered["frontend test runner"].status == "available"
    assert discovered["browser or end-to-end smoke test tooling"].status == "unavailable"


def test_target_capability_discovery_does_not_infer_missing_tools(tmp_path: Path):
    discovered = {item.name: item for item in discover_repository_capabilities(tmp_path)}

    assert discovered["large-fixture generation"].status == "unavailable"
    assert discovered["application logging facility"].status == "unavailable"
    assert discovered["existing backend framework"].status == "unavailable"
