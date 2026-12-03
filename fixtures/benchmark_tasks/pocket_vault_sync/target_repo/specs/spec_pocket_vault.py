import json,subprocess,sys
from pathlib import Path
from pocket_vault import Vault
from terminal_export import render
from mobile_export import payload
def test_legacy_import_and_public_contract(tmp_path):
 v=Vault(); v.import_documents([{"path":"old.md","body":"# Work\n#todo ship","tags":["work"]}]); assert v.state["version"]==3 and v.search("ship")[0]["id"]
def test_public_vault_lifecycle_and_sync_contract():
 v=Vault(); v.add("a","[[b]] #todo 2026-02-01",["work"]); v.add("b","one")
 v.edit("b","two"); v.delete("b"); assert not v.search("two"); v.restore_document("b")
 assert v.backlinks("b")==["a"] and v.agenda("2026-02-01")[0]["id"]=="a"
 snapshot=v.snapshot(); v.edit("b","three"); v.restore_snapshot(snapshot); assert v.search("two")
 peer=Vault(); peer.import_documents(v.export_peer()); assert peer.sync(v.export_peer())["conflicts"]==[]
def test_consumers_and_cli(tmp_path):
 v=Vault(); v.add("n","hello",["x"]); assert render(v,"hello")==["n"] and payload(v)[0]["id"]=="n"
 source=tmp_path/"note.md"; state=tmp_path/"state.json"; source.write_text("# hello")
 subprocess.run([sys.executable,"-m","pocket_vault","--state",str(state),"import",str(source)],check=True)
 assert json.loads(subprocess.run([sys.executable,"-m","pocket_vault","--state",str(state),"search","hello"],check=True,text=True,capture_output=True).stdout)
 text=(Path(__file__).parents[1]/"README.md").read_text().lower(); assert "privacy" in text and "recovery" in text
