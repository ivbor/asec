"""Normalize independent, brief-level benchmark audits.

Deterministic verifier specs demonstrate that a published behavioral slice
works.  They intentionally cannot prove that an open-ended client brief has
been delivered.  This module keeps the second signal explicit and benchmark
owned: an independent reviewer assesses a completed repository against the
original brief and returns evidence for every acceptance criterion.
"""

from __future__ import annotations

from collections import Counter
from typing import Any


AUDIT_STATUSES = frozenset({"complete", "partial", "missing", "not_verifiable"})
AUDIT_VERDICTS = frozenset({"complete", "substantial_partial", "prototype", "insufficient"})


def build_brief_audit_prompt(fixture: dict[str, Any]) -> str:
    """Create the fixed, evidence-first instruction for an external reviewer."""
    criteria = fixture.get("acceptance_criteria") or []
    rendered_criteria = "\n".join(f"- {criterion}" for criterion in criteria)
    return (
        "You are an independent software-delivery auditor. Inspect the current repository "
        "read-only. Assess the implementation against the original client brief below, not "
        "merely whether its tests pass. Treat unimplemented production behavior as missing; "
        "do not give credit for a claim without path- or symbol-level evidence.\n\n"
        f"Client brief:\n{fixture['task']}\n\n"
        f"Published acceptance criteria:\n{rendered_criteria}\n\n"
        "Assess every published criterion exactly once, in order, using its one-based "
        "requirement_index. Return JSON only with this exact shape: "
        '{"score":0,"verdict":"complete|substantial_partial|prototype|insufficient",'
        '"requirements":[{"requirement_index":1,"status":"complete|partial|missing|not_verifiable",'
        '"evidence":["path or symbol"],"reason":"concise explanation"}],'
        '"critical_gaps":["..."],"confidence":0.0}. '
        "Score is 0-100 and reflects delivered brief coverage, not test pass rate."
    )


def normalize_brief_audit(payload: dict[str, Any], *, criteria: list[str]) -> dict[str, Any]:
    """Validate a reviewer response while preserving only portable benchmark data."""
    if not isinstance(payload, dict):
        raise ValueError("brief audit must be a JSON object")
    verdict = str(payload.get("verdict") or "")
    if verdict not in AUDIT_VERDICTS:
        raise ValueError(f"unsupported brief-audit verdict: {verdict!r}")
    score = payload.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 100:
        raise ValueError("brief-audit score must be a number from 0 to 100")
    confidence = payload.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        raise ValueError("brief-audit confidence must be a number from 0 to 1")

    raw_requirements = payload.get("requirements")
    if not isinstance(raw_requirements, list):
        raise ValueError("brief-audit requirements must be a list")
    by_index: dict[int, dict[str, Any]] = {}
    for item in raw_requirements:
        if not isinstance(item, dict):
            raise ValueError("brief-audit requirements must contain objects")
        index = item.get("requirement_index")
        if isinstance(index, bool) or not isinstance(index, int) or not 1 <= index <= len(criteria):
            raise ValueError("brief-audit requirement_index must identify a published criterion")
        if index in by_index:
            raise ValueError("brief-audit requirements must not repeat a criterion")
        by_index[index] = item
    if set(by_index) != set(range(1, len(criteria) + 1)):
        raise ValueError("brief-audit must assess every published criterion")
    requirements = []
    for index, criterion in enumerate(criteria, start=1):
        item = by_index[index]
        status = str(item.get("status") or "")
        if status not in AUDIT_STATUSES:
            raise ValueError(f"unsupported brief-audit requirement status: {status!r}")
        evidence = item.get("evidence")
        if not isinstance(evidence, list) or not all(isinstance(value, str) for value in evidence):
            raise ValueError("brief-audit evidence must be a list of strings")
        reason = item.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("brief-audit requirement reason must be non-empty")
        requirements.append({"name": criterion, "status": status, "evidence": evidence, "reason": reason})

    critical_gaps = payload.get("critical_gaps")
    if not isinstance(critical_gaps, list) or not all(isinstance(value, str) for value in critical_gaps):
        raise ValueError("brief-audit critical_gaps must be a list of strings")
    return {
        "score": round(float(score), 1),
        "verdict": verdict,
        "requirements": requirements,
        "critical_gaps": critical_gaps,
        "confidence": round(float(confidence), 3),
        "measurement": {"source": "independent_brief_reviewer", "status": "observed"},
    }


def summarize_brief_audits(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate completion evidence without turning it into a live quality gate."""
    observed = [record for record in records if isinstance(record.get("brief_audit"), dict)]
    scores = [float(record["brief_audit"]["score"]) for record in observed]
    statuses = Counter(
        requirement["status"]
        for record in observed
        for requirement in record["brief_audit"].get("requirements", [])
    )
    return {
        "audited_runs": len(observed),
        "average_score": round(sum(scores) / len(scores), 1) if scores else None,
        "lowest_score": min(scores) if scores else None,
        "highest_score": max(scores) if scores else None,
        "requirement_statuses": dict(sorted(statuses.items())),
        "measurement": {"source": "independent_brief_reviewer", "status": "observed" if observed else "not_run"},
    }


