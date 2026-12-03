from claims_assistant import ClaimsAssistant


def service_with_documents():
    service = ClaimsAssistant()
    service.ingest_document({"id": "old", "type": "policy", "policy_number": "P1", "effective_from": "2025-01-01", "effective_to": "2025-12-31", "jurisdiction": "EU", "text": "Theft coverage limit 100."})
    service.ingest_document({"id": "new", "type": "policy", "policy_number": "P1", "effective_from": "2026-01-01", "effective_to": "2026-12-31", "jurisdiction": "EU", "text": "Theft coverage limit 1000 deductible 50. Fraud requires human review."})
    service.ingest_document({"id": "decision", "type": "prior_decision", "policy_number": "P1", "jurisdiction": "EU", "text": "Theft claim approved after invoice verification.", "outcome": "approved"})
    return service


def test_policy_version_and_jurisdiction_filtering():
    result = service_with_documents().evaluate_claim({"id": "c", "policy_number": "P1", "incident_date": "2026-02-01", "jurisdiction": "EU", "loss_type": "theft", "amount": 200, "documents": ["invoice"]})
    assert any(citation["document_id"] == "new" for citation in result["citations"])
    assert not any(citation["document_id"] == "old" for citation in result["citations"])


def test_hybrid_retrieval_citations_and_ranking():
    result = service_with_documents().evaluate_claim({"id": "c", "policy_number": "P1", "incident_date": "2026-02-01", "jurisdiction": "EU", "loss_type": "theft", "amount": 200, "documents": ["invoice"]})
    assert result["citations"] and result["citations"] == sorted(result["citations"], key=lambda item: (-item["score"], item["document_id"], item["chunk_id"]))
    assert "decision" in [item["document_id"] for item in result["citations"]]


def test_hard_rules_missing_information_and_human_review():
    service = service_with_documents()
    missing = service.evaluate_claim({"id": "c", "policy_number": "P1", "incident_date": "2026-02-01", "jurisdiction": "EU", "loss_type": "theft", "amount": 200, "documents": []})
    assert "invoice" in missing["missing_information"] and missing["human_review_required"] is True
    fraud = service.evaluate_claim({"id": "f", "policy_number": "P1", "incident_date": "2026-02-01", "jurisdiction": "EU", "loss_type": "theft", "amount": 200, "documents": ["invoice"], "fraud_indicator": True})
    assert fraud["human_review_required"] is True
