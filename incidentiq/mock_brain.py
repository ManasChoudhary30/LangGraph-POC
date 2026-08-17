"""Deterministic offline "brain".

When no LLM key is configured, these functions stand in for the model and
return the SAME Pydantic schemas the real path produces, so the whole flow
(normalize -> classify -> retrieve -> dedupe -> rca -> resolution) can be
demonstrated with zero external dependencies. The RCA and resolution are
grounded in the retrieved past incidents + runbooks, mirroring the RAG-only
real path.
"""

from __future__ import annotations

from typing import Any

from .schemas import (
    Category,
    Classification,
    NormalizedTicket,
    Resolution,
    RootCauseAnalysis,
    Severity,
)


def normalize(query: str) -> NormalizedTicket:
    """Reflect the user's search query into structured fields.

    Offline we don't have a model, so this is light keyword extraction — enough
    that you can *see* your input flow through the graph. The deeper scripted
    investigation below is the strategy doc's worked checkout example; set an
    API key (see README) to have a real model reason over an arbitrary query.
    """
    q = (query or "").strip()
    low = q.lower()
    service = "checkout" if "checkout" in low else (
        "payments" if "payment" in low else "unknown")
    return NormalizedTicket(
        title=(q[:80] or "Incident"),
        symptom=(q or "unspecified symptom"),
        affected_service=service,
        onset="14:00",
        severity=Severity.sev2,
    )


def classify(_normalized: dict[str, Any]) -> Classification:
    return Classification(
        category=Category.application,
        confidence=0.72,
        rationale="User-facing checkout timeouts; likely app/DB interaction "
        "rather than pure network or security.",
    )


def _top_incident(state: dict[str, Any]) -> dict[str, Any] | None:
    hits = (state.get("context") or {}).get("hits", [])
    return next((h for h in hits if h.get("kind") == "past_incident"), None)


def _runbook_ref(state: dict[str, Any]) -> str:
    hits = (state.get("context") or {}).get("hits", [])
    rb = next((h for h in hits if h.get("kind") == "runbook"), None)
    return rb["id"] if rb else ""


def rca(state: dict[str, Any]) -> RootCauseAnalysis:
    """RAG-grounded RCA: base the diagnosis on the closest retrieved incident."""
    past = _top_incident(state)
    if past:
        return RootCauseAnalysis(
            root_cause=f"Most likely the same cause as past incident "
            f"{past['id']} ({past['title']}): {past.get('summary', '')}",
            evidence_summary=f"Closest match in incident memory is {past['id']} "
            f"— {past.get('summary', '')}",
            runbook_ref=_runbook_ref(state),
            confidence=0.7,
        )
    return RootCauseAnalysis(
        root_cause="No strong match in incident history — root cause undetermined "
        "from historical data alone.",
        evidence_summary="Retrieval returned no closely matching past incident.",
        runbook_ref=_runbook_ref(state),
        confidence=0.3,
    )


def resolution(state: dict[str, Any]) -> Resolution:
    """RAG-grounded resolution: reuse how the closest past incident was fixed."""
    past = _top_incident(state)
    steps: list[str] = []
    if past and past.get("resolution"):
        steps.append(f"Apply the resolution that worked for {past['id']}: "
                     f"{past['resolution']}")
    steps.append("Roll the fix out to a canary/subset first, then fully once healthy.")
    return Resolution(
        resolution_steps=steps,
        validation_steps=[
            "Confirm the reported symptom clears after the fix.",
            "Confirm key service metrics (error rate, latency) return to baseline.",
        ],
        preventive_measures=[
            "Capture this incident + resolution back into the incident memory "
            "so future similar tickets retrieve it.",
            "Add an alert for the signal that preceded this incident.",
        ],
        risk="Low — applying a previously-successful, runbook-backed fix.",
    )
