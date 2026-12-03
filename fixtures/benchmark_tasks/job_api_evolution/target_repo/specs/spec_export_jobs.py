import json
import subprocess
import sys
from pathlib import Path

from dashboard_app import preview_export
from exports_core import ExportService
from exports_sdk import ExportClient


def test_legacy_sdk_and_dashboard_remain_compatible():
    client = ExportClient(ExportService())
    assert client.create_export("daily", [{"amount": 10, "id": "a"}]) == "amount,id\r\n10,a\r\n"
    assert preview_export(client, "daily", [{"amount": 10, "id": "a"}]) == "amount,id"


def test_cli_persists_job_lifecycle(tmp_path):
    state, rows = tmp_path / "state.json", tmp_path / "rows.json"
    rows.write_text(json.dumps([{"id": "a", "amount": 10}]), encoding="utf-8")
    submitted = subprocess.run([sys.executable, "-m", "exports_core", "--state", str(state), "submit", "daily", str(rows), "r1"], check=True, text=True, capture_output=True)
    job_id = json.loads(submitted.stdout)["id"]
    subprocess.run([sys.executable, "-m", "exports_core", "--state", str(state), "run-next"], check=True)
    status = subprocess.run([sys.executable, "-m", "exports_core", "--state", str(state), "status", job_id], check=True, text=True, capture_output=True)
    assert json.loads(status.stdout)["status"] == "succeeded"


def test_readme_documents_migration_and_recovery():
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8").lower()
    for term in ("synchronous", "job", "migration", "retry", "submit", "run-next", "recovery"):
        assert term in readme
