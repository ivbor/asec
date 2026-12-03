"""Held-out behavioural decisions implied by the PocketVault product brief."""

import json
import subprocess
import sys

from mobile_export import payload
from pocket_vault import Vault


def _peers(body="alpha beta"):
    seed = Vault()
    seed.add("note", body)
    return Vault(seed.export_peer()), Vault(seed.export_peer())


def test_v2_front_matter_preserves_nested_unknown_fields_and_false_values():
    vault = Vault()
    vault.import_documents([
        {
            "body": "---\nid: migrated\ndeleted: false\ncustom: {\"nested\": {\"level\": 2}}\n---\nhello",
        }
    ])

    document = vault.state["documents"]["migrated"]
    assert document["body"] == "hello"
    assert document["deleted"] is False
    assert document["custom"] == {"nested": {"level": 2}}


def test_tags_and_backlinks_follow_rename_without_mutating_deleted_results():
    vault = Vault()
    vault.add("source", "See [[old]].", ["work"])
    vault.add("old", "target")
    vault.rename("old", "new")

    assert [document["id"] for document in vault.by_tag("work")] == ["source"]
    assert vault.backlinks("new") == ["source"]
    assert vault.backlinks("old") == []


def test_sync_merges_non_overlapping_inline_edits_and_conflicts_delete_vs_edit():
    left, right = _peers()
    left.edit("note", "ALPHA beta")
    right.edit("note", "alpha BETA")

    assert left.sync(right.export_peer())["conflicts"] == []
    assert left.state["documents"]["note"]["body"] == "ALPHA BETA"

    left, right = _peers()
    left.delete("note")
    right.edit("note", "alpha revised")
    assert left.sync(right.export_peer())["conflicts"] == ["note"]


def test_mobile_export_hides_tombstones_and_cli_reports_json_imports(tmp_path):
    vault = Vault()
    vault.add("gone", "private")
    vault.delete("gone")
    assert payload(vault) == []

    source = tmp_path / "notes.json"
    state = tmp_path / "vault.json"
    source.write_text(json.dumps([{"id": "json-note", "body": "from json"}]), encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-m", "pocket_vault", "--state", str(state), "import", str(source)],
        check=True,
        text=True,
        capture_output=True,
    )
    assert json.loads(completed.stdout) == ["json-note"]
