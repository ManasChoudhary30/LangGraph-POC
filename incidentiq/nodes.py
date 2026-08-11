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
from .config import settings
from .llm import router
from .retriever import retrieve
from .schemas import (
    Classification,
    InvestigationPlan,
    NormalizedTicket,
    Resolution,
    RootCauseAnalysis,
    ToolCall,
)
from .state import InvestigationState
from .tools import run_tool, tool_catalog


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
# Agent 1 — investigation planning from RAG context.                           #
# --------------------------------------------------------------------------- #
def plan_node(state: InvestigationState) -> dict[str, Any]:
    if router.mock:
        result: InvestigationPlan = mock_brain.plan(state)
    else:
        user = prompts.context_block(state) + f"\n\nTOOLS:\n{tool_catalog()}"
        result = router.structured("mid", InvestigationPlan, prompts.PLAN_SYS, user)
    return {
        "plan": result.model_dump(mode="json"),
        "iterations": 0,
        "max_iterations": settings.max_iterations,
        "evidence": [],
    }


# --------------------------------------------------------------------------- #
# Agent 2 — the plan -> act -> observe -> decide loop.                         #
#                                                                             #
# NOTE: these nodes (and tools.py) are NOT wired into the current graph — the  #
# build is RAG-only. They're kept for when real monitoring/MCP tools exist;    #
# see the commented block in graph.py to re-enable them.                       #
# --------------------------------------------------------------------------- #
def decide_node(state: InvestigationState) -> dict[str, Any]:
    """Choose the next tool to call, or stop."""
    if router.mock:
        action: ToolCall = mock_brain.decide_next_action(state)
    else:
        user = (
            f"PLAN:\n{state['plan']}\n\n"
            f"EVIDENCE SO FAR:\n{prompts.evidence_block(state)}\n\n"
            f"TOOL CATALOGUE:\n{tool_catalog()}"
        )
        action = router.structured("mid", ToolCall, prompts.DECIDE_SYS, user)
    done = action.tool.upper() == "DONE"
    return {"next_action": None if done else action.model_dump(mode="json")}


def act_node(state: InvestigationState) -> dict[str, Any]:
    """Execute the chosen tool and append the observation to the evidence log."""
    action = state["next_action"]
    assert action is not None  # routed here only when an action exists
    observation = run_tool(action["tool"], action.get("query", ""))
    observation["reason"] = action.get("reason", "")
    return {
        "evidence": [observation],       # additive reducer appends this
        "iterations": state["iterations"] + 1,
    }


def correlate_node(state: InvestigationState) -> dict[str, Any]:
    if router.mock:
        text = mock_brain.correlate(state)
    else:
        user = f"EVIDENCE:\n{prompts.evidence_block(state)}"
        # Reuse the strong tier for the causal reasoning; wrap in a 1-field schema.
        from pydantic import BaseModel, Field

        class _Corr(BaseModel):
            timeline: str = Field(description="One or two sentence causal timeline.")

        text = router.structured("mid", _Corr, prompts.CORRELATE_SYS, user).timeline
    return {"correlation": text}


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


# --------------------------------------------------------------------------- #
# Conditional-edge router — this is what makes the tool loop a LOOP.           #
# --------------------------------------------------------------------------- #
def route_after_decide(state: InvestigationState) -> str:
    """Return the NAME of the next node to run.

    A conditional edge is how LangGraph does branching/looping: after `decide`,
    this function inspects the state and returns either "act" (run the chosen
    tool, then come back to `decide`) or "correlate" (stop looping). The loop
    ends when the agent says DONE *or* the iteration budget is hit — the
    strategy doc's "deterministic cap" that prevents runaway cost.
    """
    if state.get("next_action") is None:
        return "correlate"                       # agent decided it's DONE
    if state["iterations"] >= state["max_iterations"]:
        return "correlate"                       # budget exhausted — stop looping
    return "act"                                 # otherwise, run another tool
