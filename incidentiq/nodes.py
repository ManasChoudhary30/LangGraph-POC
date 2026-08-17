"""Graph node functions — each node is one step of the investigation.

A LangGraph node is just a function: it takes the shared `state`, does its work,
and RETURNS A PARTIAL DICT that LangGraph merges back into the state. It never
mutates the state in place and never calls the next node directly — the graph's
edges decide what runs next. That separation is what makes the flow inspectable.

Every node branches on `router.mock`: offline it uses the scripted brain, online
it calls the routed model with structured (Pydantic) output. Either way the
state shape is identical, so the graph doesn't care which path ran.
"""

from __future__ import annotations

import re
from typing import Any

from . import mock_brain, prompts
from .llm import router
from .retriever import retrieve
from .schemas import (
    Classification,
    NormalizedTicket,
    Resolution,
    RootCauseAnalysis,
)
from .state import InvestigationState


# --------------------------------------------------------------------------- #
# Pre-agent single-shot steps (NOT agents — one prompt in, one answer out).    #
# --------------------------------------------------------------------------- #
def normalize_node(state: InvestigationState) -> dict[str, Any]:
    """Clean the raw problem-statement query into structured fields."""
    query = state["query"]
    if router.mock:
        result: NormalizedTicket = mock_brain.normalize(query)
    else:
        result = router.structured("cheap", NormalizedTicket, prompts.NORMALIZE_SYS, query)
    return {"normalized": result.model_dump(mode="json")}


def classify_node(state: InvestigationState) -> dict[str, Any]:
    n = state["normalized"]
    if router.mock:
        result: Classification = mock_brain.classify(n)
    else:
        user = f"{n['title']} | {n['symptom']} | service={n['affected_service']}"
        result = router.structured("cheap", Classification, prompts.CLASSIFY_SYS, user)
    return {"classification": result.model_dump(mode="json")}


def retrieve_node(state: InvestigationState) -> dict[str, Any]:
    """RAG (Step 1 vector DB plugs in here). Not an agent — a single lookup."""
    n = state["normalized"]
    query = f"{n['title']} {n['symptom']} {n['affected_service']}"
    hits = retrieve(query)  # top_k + source (canned/vector_db) come from config.yaml
    return {"context": {"query": query, "hits": hits}}


def dedupe_node(state: InvestigationState) -> dict[str, Any]:
    """Triage: is this a recurrence of a past incident, or something novel?

    A deliberately NON-LLM node — a good example that not every graph step needs a
    model. It just measures word overlap between the ticket and each retrieved
    past incident. In production this is where the strategy doc's "deduplication
    / incident correlation" lives (so you investigate a recurring issue once).
    """
    n = state["normalized"]
    service = str(n.get("affected_service", "")).lower()
    text = f"{n.get('title', '')} {n.get('symptom', '')} {service}".lower()
    words = {w for w in re.findall(r"[a-z0-9]{4,}", text)}

    best_hit, best_overlap, best_score = None, 0.0, 0.0
    for hit in state.get("context", {}).get("hits", []):
        if hit.get("kind") != "past_incident":
            continue
        blob = f"{hit.get('title', '')} {hit.get('summary', '')}".lower()
        hwords = {w for w in re.findall(r"[a-z0-9]{4,}", blob)}
        if not words or not hwords:
            continue
        overlap = len(words & hwords) / len(words)
        # Boost when the affected service is named in the past incident — the
        # strongest same-incident signal we have without embeddings.
        service_hit = bool(service and service != "unknown" and service[:5] in blob)
        score = overlap + (0.4 if service_hit else 0.0)
        if score > best_score:
            best_score, best_overlap, best_hit = score, overlap, hit

    is_dup = best_hit is not None and best_score >= 0.34
    return {
        "dedupe": {
            "is_duplicate": is_dup,
            "duplicate_of": best_hit["id"] if (is_dup and best_hit) else "",
            "similarity": round(best_overlap, 2),
            "note": (
                f"Likely a recurrence of {best_hit['id']} — {best_hit['title']}."
                if is_dup else
                "No strong match to a past incident — treat as novel."
            ),
        }
    }


# --------------------------------------------------------------------------- #
# RCA (the WHY) then Resolution (the WHAT-TO-DO) — the two outputs we want.     #
# --------------------------------------------------------------------------- #
def rca_node(state: InvestigationState) -> dict[str, Any]:
    """Diagnose the root cause from RAG only — the retrieved similar past
    incidents + runbooks (no live tool evidence in this build)."""
    if router.mock:
        result: RootCauseAnalysis = mock_brain.rca(state)
    else:
        d = state.get("dedupe", {})
        user = prompts.context_block(state) + f"\n\nTRIAGE: {d.get('note', '')}"
        result = router.structured("strong", RootCauseAnalysis, prompts.RCA_SYS, user)
    return {"rca": result.model_dump(mode="json")}


def resolution_node(state: InvestigationState) -> dict[str, Any]:
    """Turn the RCA + runbook into concrete fix / validation / prevention steps."""
    if router.mock:
        result: Resolution = mock_brain.resolution(state)
    else:
        user = (
            f"ROOT CAUSE: {state['rca']['root_cause']}\n"
            f"EVIDENCE: {state['rca']['evidence_summary']}\n"
            f"RUNBOOK REF: {state['rca'].get('runbook_ref')}\n\n"
            f"{prompts.context_block(state)}"
        )
        result = router.structured("strong", Resolution, prompts.RESOLUTION_SYS, user)
    return {"resolution": result.model_dump(mode="json")}
