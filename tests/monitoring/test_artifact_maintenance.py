from __future__ import annotations

from asec.monitoring.artifact_maintenance import check_artifacts, repair_missing_context_bundles
from asec.monitoring.artifacts import write_artifact
from tests.worker.test_workers import create_ready_task_with_context


def test_check_artifacts_reports_missing_files(conn, config):
    artifact_id = write_artifact(conn, config, "summary", {"ok": True}, created_by="test")
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
    (config.root / artifact["content_ref"]).unlink()

    result = check_artifacts(conn, config, artifact_type="summary")

    assert result["checked"] == 1
    assert result["present"] == 0
    assert result["missing"] == 1
    assert result["missing_artifacts"][0]["artifact_id"] == artifact_id
    assert result["missing_artifacts"][0]["reason"] == "missing_file"
    assert result["missing_artifacts"][0]["suggested_action"] == (
        "consider deleting the stale artifact record; the file is unavailable and this artifact is not regeneratable"
    )


def test_repair_missing_context_bundles_regenerates_task_context(conn, config):
    _, task_id, context = create_ready_task_with_context(conn, config)
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (context["context_bundle_id"],)).fetchone()
    (config.root / artifact["content_ref"]).unlink()

    result = repair_missing_context_bundles(conn, config)

    repaired = result["repaired_context_bundles"][0]
    assert result["repaired"] == 1
    assert repaired["task_id"] == task_id
    assert repaired["old_context_bundle_id"] == context["context_bundle_id"]
    assert repaired["new_context_bundle_id"] != context["context_bundle_id"]


def test_check_artifacts_suggests_repair_for_missing_context_bundle(conn, config):
    _, _, context = create_ready_task_with_context(conn, config)
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (context["context_bundle_id"],)).fetchone()
    (config.root / artifact["content_ref"]).unlink()

    result = check_artifacts(conn, config, artifact_type="context_bundle")

    assert result["missing"] == 1
    assert result["missing_artifacts"][0]["suggested_action"] == (
        "run debug artifact repair-context to regenerate the task context bundle"
    )
