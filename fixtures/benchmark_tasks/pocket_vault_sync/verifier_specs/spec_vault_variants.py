from pocket_vault import Vault
def test_indices_and_agenda_survive_delete_restore():
 v=Vault(); v.add("a","[[b]] #todo 2026-02-01",["work"]); v.add("b","target"); v.delete("b"); assert not v.search("target"); v.restore_document("b"); assert v.backlinks("b")==["a"] and v.agenda("2026-02-01")[0]["id"]=="a"
def test_snapshot_restores_content_but_preserves_history():
 v=Vault(); v.add("a","one"); snap=v.snapshot(); v.edit("a","two"); before=len(v.state["history"]); v.restore_snapshot(snap); assert v.search("one") and len(v.state["history"])>before
def test_sync_merges_and_conflicts_idempotently():
 left,right=Vault(),Vault(); left.add("a","one"); right.import_documents([{"id":"a","body":"one","revision":1}]); left.edit("a","left"); right.edit("a","right"); result=left.sync(right.export_peer()); assert result["conflicts"]==["a"] and left.sync(right.export_peer())==result
