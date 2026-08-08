import json

import pytest

from asec.control.approvals import create_approval, list_approvals
from asec.monitoring.artifacts import read_artifact
from asec.control.models import ApprovalCreate


def test_create_approval_writes_row_and_artifact(conn, config):
    approval_id = create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="tool_request",
            target_id="tool-1",
            decision="approved",
            actor="operator",
            reason="safe read-only request",
            metadata={"permission_class": "read_only"},
        ),
    )
    row = list_approvals(conn, target_type="tool_request", target_id="tool-1")[0]
    assert row["id"] == approval_id
    assert row["decision"] == "approved"
    assert row["actor"] == "operator"
    assert row["artifact_id"]

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (row["artifact_id"],)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["target_id"] == "tool-1"
    assert payload["metadata"] == {"permission_class": "read_only"}


def test_approval_requires_valid_decision(conn, config):
    with pytest.raises(ValueError, match="decision"):
        create_approval(
            conn,
            config,
            ApprovalCreate(
                target_type="requirements",
                target_id="project-1",
                decision="maybe",
                actor="operator",
            ),
        )
