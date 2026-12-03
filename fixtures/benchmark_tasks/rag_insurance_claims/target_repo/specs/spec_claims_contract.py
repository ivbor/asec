import json
import subprocess
import sys

from claims_assistant import ClaimsAssistant


def test_public_ingestion_and_evaluation_contract(tmp_path):
    service = ClaimsAssistant()
    service.ingest_document({"id": "policy-v1", "type": "policy", "policy_number": "P1", "effective_from": "2026-01-01", "effective_to": "2026-12-31", "jurisdiction": "EU", "text": "Fire coverage limit 1000 deductible 100."})
    result = service.evaluate_claim({"id": "c1", "policy_number": "P1", "incident_date": "2026-02-01", "jurisdiction": "EU", "loss_type": "fire", "amount": 400, "documents": ["invoice"]})
    assert set(result) == {"recommendation", "rationale", "citations", "similar_outcomes", "exceptions", "confidence", "missing_information", "human_review_required"}


def test_cli_reindex_and_documentation(tmp_path):
    state, document = tmp_path / "state.json", tmp_path / "document.json"
    document.write_text(json.dumps({"id": "p", "type": "policy", "policy_number": "P1", "effective_from": "2026-01-01", "effective_to": "2026-12-31", "jurisdiction": "EU", "text": "coverage"}), encoding="utf-8")
    subprocess.run([sys.executable, "-m", "claims_assistant", "--state", str(state), "ingest", str(document)], check=True)
    subprocess.run([sys.executable, "-m", "claims_assistant", "--state", str(state), "reindex"], check=True)
