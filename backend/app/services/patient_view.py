"""Patient-level read models: a dated timeline and a per-condition overview.

Everything here is derived from stored documents and stored case results. Nothing is inferred by a model, and nothing is
approved: a finding keeps the coverage state the pipeline gave it, and an unsupported finding is labelled as not established.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from ..core.errors import NotFoundError
from ..knowledge.concepts import CONCEPTS
from ..schemas.models import CaseResult, Coverage, ReviewState

PENDING_STATES = {ReviewState.READY_FOR_REVIEW.value, ReviewState.NEEDS_MORE_EVIDENCE.value,
                  ReviewState.CONFLICT_DETECTED.value, ReviewState.ABSTAINED.value}
FINAL_STATES = {ReviewState.APPROVED_BY_REVIEWER.value, ReviewState.REJECTED_BY_REVIEWER.value}

# Condition status, most urgent first. A status is about what the documents show, never about a diagnosis.
STATUS_ORDER = ["CONFLICTING", "NOT_ESTABLISHED", "PARTIALLY_SUPPORTED", "SUPPORTED"]
COVERAGE_STATUS = {Coverage.SUPPORTED.value: "SUPPORTED", Coverage.PARTIALLY_SUPPORTED.value: "PARTIALLY_SUPPORTED",
                   Coverage.UNSUPPORTED.value: "NOT_ESTABLISHED"}


def _label(key: str) -> str:
    c = CONCEPTS.get(key)
    return c.label if c else key.replace("_", " ")


def _patient_docs(state, pid: str) -> List[Any]:
    return sorted([d for d in state.documents.values() if d.patient_id == pid], key=lambda d: (d.date, d.doc_id))


def _patient_cases(state, pid: str) -> List[CaseResult]:
    """Patient's cases with their reviewer decisions. list_cases() does not load decisions, so they are loaded here;
    without this the record could never show that a finding was approved."""
    out = []
    for c in state.db.list_cases():
        if c.patient_id == pid:
            c.review_decisions = state.db.decisions(c.case_id)
            out.append(c)
    return out


def _require_patient(state, pid: str) -> List[Any]:
    """A patient is known while documents or analyses exist. If every document was deleted, stored citations stay visible
    (flagged as unavailable) rather than disappearing."""
    docs = _patient_docs(state, pid)
    if not docs and not _patient_cases(state, pid):
        raise NotFoundError("No documents are recorded for this patient.")
    return docs


def _evidence_dict(state, e) -> Dict[str, Any]:
    return {"evidence_id": e.evidence_id, "doc_id": e.doc_id, "chunk_id": e.chunk_id, "doc_date": e.doc_date, "doc_type": e.doc_type,
            "section": e.section, "quote": e.quote, "char_start": e.char_start, "char_end": e.char_end, "verified": e.verified,
            "assertion": e.assertion.value, "source_available": e.doc_id in state.documents}


def _statement_dict(state, s) -> Dict[str, Any]:
    return {"doc_id": s.doc_id, "chunk_id": s.chunk_id, "doc_date": s.doc_date, "quote": s.quote, "char_start": s.char_start,
            "char_end": s.char_end, "status": s.status.value, "source_available": s.doc_id in state.documents}


def timeline(state, pid: str) -> Dict[str, Any]:
    """Documents and verified evidence in date order. Each event carries the document id and the exact character span."""
    docs = _require_patient(state, pid)
    events: List[Dict[str, Any]] = []
    for d in docs:
        # Only document dates exist in the source data. Upload time is never used as a date, and no clinical event date is inferred.
        events.append({"kind": "document", "date": d.date, "date_basis": "document_date", "doc_id": d.doc_id, "doc_type": d.doc_type,
                       "title": d.title, "source_available": True})
    seen = set()
    for c in _patient_cases(state, pid):
        for e in c.evidence:
            # An unverifiable citation has no real source date (the pipeline stores a placeholder), so it never reaches the timeline.
            if not e.verified:
                continue
            key = (e.doc_id, e.char_start, e.char_end, e.concept_key)
            if key in seen:
                continue
            seen.add(key)
            events.append({"kind": "evidence", "date": e.doc_date, "date_basis": "document_date", "doc_id": e.doc_id, "doc_type": e.doc_type,
                           "chunk_id": e.chunk_id,
                           "char_start": e.char_start, "char_end": e.char_end, "quote": e.quote, "concept_key": e.concept_key,
                           "concept_label": _label(e.concept_key), "assertion": e.assertion.value, "verified": e.verified,
                           "basis": "verbatim_quote" if e.verified else "not_verified",
                           "source_available": e.doc_id in state.documents})
    events.sort(key=lambda ev: (ev["date"], 0 if ev["kind"] == "document" else 1, ev["doc_id"], ev.get("char_start", 0)))
    dates = [d.date for d in docs if d.date]
    return {"patient_id": pid, "date_range": [min(dates), max(dates)] if dates else None, "date_basis": "document_date",
            "coverage_note": "Timeline coverage is limited to the 13 concepts in the existing lexicon. Dates are document dates, not clinical event dates.",
            "events": events}


def _resolved_evidence(state, case, ids) -> List[Dict[str, Any]]:
    """Verified evidence only, with an explicit flag for whether its source document still exists."""
    by_id = {e.evidence_id: e for e in case.evidence}
    out = []
    for i in ids:
        e = by_id.get(i)
        if e is None or not e.verified:
            continue
        out.append({"evidence_id": e.evidence_id, "doc_id": e.doc_id, "doc_date": e.doc_date, "quote": e.quote, "verified": True,
                    "char_start": e.char_start, "char_end": e.char_end, "source_available": e.doc_id in state.documents})
    return out


def _review_status(case, finding_id: str) -> str:
    """Derived from the decision record. Approving a finding never validates the codes suggested for it."""
    if case.review_state.value == ReviewState.REJECTED_BY_REVIEWER.value:
        return "CASE_REJECTED"
    for d in case.review_decisions:
        if d.decision == "APPROVE" and finding_id in d.approved_finding_ids:
            return "FINDING_APPROVED_BY_REVIEWER"
    return "NOT_APPROVED"


def _build(state, pid: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Findings grouped by condition. Each group has a status, the coverage of every finding, every conflict shown in full,
    and the documentation gaps and lookup candidates that relate to it. Gaps and codes never change the status."""
    _require_patient(state, pid)
    groups: Dict[str, Dict[str, Any]] = {}
    seen_conflicts = set()
    cases = sorted(_patient_cases(state, pid), key=lambda c: c.processing_metadata.created_at, reverse=True)

    def group(key: str, label: str) -> Dict[str, Any]:
        return groups.setdefault(key, {"concept_key": key, "label": label or _label(key), "findings": [], "contradictions": []})

    for c in cases:
        evid = {e.evidence_id: e for e in c.evidence}
        for f in c.suggested_findings:
            g = group(f.concept_key, f.label)
            g["findings"].append({
                "case_id": c.case_id, "query": c.query, "created_at": c.processing_metadata.created_at.isoformat(),
                "review_state": c.review_state.value, "coverage": f.coverage.value, "assertion": f.assertion.value,
                "approvable": f.approvable, "blocked_reason": f.blocked_reason,
                "evidence": [_evidence_dict(state, evid[i]) for i in f.evidence_ids if i in evid],
                "has_conflict": bool(f.conflict_flag_ids),
            })
        for fl in c.contradiction_flags:
            sig = (fl.concept_key, tuple(sorted((s.doc_id, s.char_start, s.char_end, s.status.value) for s in fl.statements)))
            if sig in seen_conflicts:
                continue
            seen_conflicts.add(sig)
            g = group(fl.concept_key, fl.concept_label)
            g["contradictions"].append({
                "flag_id": fl.flag_id, "category": fl.category.value, "summary": fl.summary, "temporal_note": fl.temporal_note,
                "date_gap_days": fl.date_gap_days, "resolution": fl.resolution, "requires_human_review": fl.requires_human_review,
                "statements": [_statement_dict(state, s) for s in fl.statements],
            })

    # Gaps and codes never create a condition. A gap is attached to a condition only when the same analysis produced a finding
    # for that condition and the gap is not model-written text. Every other gap is shown in the case-level section.
    gap_seen: Dict[tuple, Dict[str, Any]] = {}
    case_gap_list: List[Dict[str, Any]] = []
    code_seen: Dict[tuple, Dict[str, Any]] = {}
    for c in cases:
        finding_concepts = {f.concept_key for f in c.suggested_findings}
        for gp in c.gaps:
            key = (gp.concept_key, gp.kind.value, gp.message)
            if key in gap_seen:
                gap_seen[key]["seen_in_cases"] += 1
                continue
            attach = gp.kind.value != "MODEL_REPORTED" and gp.concept_key in finding_concepts and gp.concept_key in groups
            row = {"gap_id": gp.gap_id, "kind": gp.kind.value, "source": gp.source,
                   "derived_from_verified_text": gp.derived_from_verified_text, "concept_key": gp.concept_key,
                   "concept_label": gp.concept_label, "message": gp.message, "insufficiency": gp.insufficiency,
                   "missing_elements": gp.missing_elements, "clarification": gp.clarification,
                   "documents_examined": gp.documents_examined, "note": gp.note,
                   "case_id": c.case_id, "query": c.query, "created_at": c.processing_metadata.created_at.isoformat(), "seen_in_cases": 1,
                   "evidence": _resolved_evidence(state, c, gp.evidence_ids), "attached": attach}
            gap_seen[key] = row
            if not attach:
                case_gap_list.append(row)
        for lk in c.code_lookups:
            for cand in lk.candidates:
                key = (cand.concept_key, cand.code)
                if key in code_seen:
                    continue
                finding_views = []
                for fid in cand.finding_ids:
                    f = next((x for x in c.suggested_findings if x.finding_id == fid), None)
                    if f is None:
                        continue
                    finding_views.append({"finding_id": fid, "label": f.label, "coverage": f.coverage.value,
                                          "review_status": _review_status(c, fid),
                                          "evidence": _resolved_evidence(state, c, f.evidence_ids)})
                code_seen[key] = {"code": cand.code, "description": cand.description, "concept_key": cand.concept_key,
                                  "lookup_status": cand.lookup_status.value, "validation": cand.validation.value,
                                  "matched_terms": cand.matched_terms, "missing_required_terms": cand.missing_required_terms,
                                  "excluded_by_terms": cand.excluded_by_terms, "why_retrieved": cand.why_retrieved,
                                  "listed_as_candidate": cand.listed_as_candidate, "suggested_by_model": cand.suggested_by_model,
                                  "case_id": c.case_id, "created_at": c.processing_metadata.created_at.isoformat(),
                                  "findings": finding_views, "note": cand.note}

    for (ckey, _kind, _msg), gp in gap_seen.items():
        if gp["attached"] and ckey in groups:
            groups[ckey].setdefault("gaps", []).append(gp)
    for (ckey, _code), cd in code_seen.items():
        if ckey in groups:
            groups[ckey].setdefault("codes", []).append(cd)

    out = []
    for g in groups.values():
        g["findings"].sort(key=lambda f: f["created_at"], reverse=True)
        g.setdefault("gaps", [])
        g.setdefault("codes", [])
        latest = g["findings"][0] if g["findings"] else None
        counts = {"supported": 0, "partially_supported": 0, "not_established": 0}
        for f in g["findings"]:
            counts[{"SUPPORTED": "supported", "PARTIALLY_SUPPORTED": "partially_supported", "UNSUPPORTED": "not_established"}[f["coverage"]]] += 1
        if g["contradictions"]:
            status = "CONFLICTING"
        elif latest is None:
            status = "NOT_ESTABLISHED"
        else:
            status = COVERAGE_STATUS[latest["coverage"]]
        g["status"] = status
        g["counts"] = counts
        g["gap_count"] = len(g["gaps"])
        g["open_reviews"] = sorted({f["case_id"] for f in g["findings"] if f["review_state"] in PENDING_STATES})
        out.append(g)
    out.sort(key=lambda g: (STATUS_ORDER.index(g["status"]), g["label"]))
    return out, case_gap_list


def conditions(state, pid: str) -> List[Dict[str, Any]]:
    """Condition groups only. See _build for the case-level gaps that are not tied to a documented condition."""
    return _build(state, pid)[0]


def overview(state, pid: str) -> Dict[str, Any]:
    docs = _require_patient(state, pid)
    conds, case_gaps = _build(state, pid)
    cases = _patient_cases(state, pid)
    pending = [{"case_id": c.case_id, "query": c.query, "review_state": c.review_state.value}
               for c in cases if c.review_state.value in PENDING_STATES]
    decided = sum(1 for c in cases if c.review_state.value in FINAL_STATES)
    status_counts = {s: sum(1 for g in conds if g["status"] == s) for s in STATUS_ORDER}
    deleted_citations = sum(1 for g in conds for f in g["findings"] for e in f["evidence"] if not e["source_available"])
    handoff_items = [{"concept_key": g["concept_key"], "label": g["label"], "status": g["status"]}
                     for g in conds if g["status"] != "SUPPORTED"]
    dates = [d.date for d in docs if d.date]
    return {
        "patient_id": pid, "documents": len(docs), "date_range": [min(dates), max(dates)] if dates else None,
        "conditions": len(conds), "status_counts": status_counts,
        "contradictions": sum(len(g["contradictions"]) for g in conds),
        "cases": len(cases), "decided_cases": decided, "pending_reviews": pending,
        "deleted_source_citations": deleted_citations, "unresolved": handoff_items,
        "gaps_total": sum(g["gap_count"] for g in conds) + len(case_gaps), "case_gaps": case_gaps,
        "disclaimer": "Derived from stored documents and analysis results. Not a diagnosis. Approval is only ever made by a human reviewer.",
    }
