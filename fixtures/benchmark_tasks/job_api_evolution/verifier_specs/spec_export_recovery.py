import json
import pytest

from exports_core import ExportService
from exports_core.storage import load, save


def test_request_id_idempotency_and_conflicts():
    service = ExportService()
    first = service.submit_export("daily", [{"id": "a"}], "r1")
    assert service.submit_export("daily", [{"id": "a"}], "r1") == first
    with pytest.raises(ValueError, match="request"):
        service.submit_export("daily", [{"id": "b"}], "r1")


def test_failure_and_retry_state_machine():
    service = ExportService()
    job = service.submit_export("broken", [{"id": "a"}], "r1")
    failed = service.run_next_job()
    assert failed["status"] == "failed" and "renderer" in failed["error"]
    retried = service.retry_job(job["id"])
    assert retried["status"] == "queued" and retried["attempts"] == 1
    with pytest.raises(ValueError, match="failed"):
        service.retry_job(job["id"])


def test_legacy_state_migration_is_canonical(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"completed_exports": [{"report": "daily", "content": "x"}]}), encoding="utf-8")
    service = ExportService(load(path))
    save(path, service.state)
    assert load(path)["version"] == 2
    assert path.read_text(encoding="utf-8") == json.dumps(load(path), indent=2, sort_keys=True) + "\n"
