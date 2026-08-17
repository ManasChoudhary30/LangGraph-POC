"""The typed, shared graph state — the heart of a LangGraph app.

In LangGraph you don't pass arguments between functions; every node reads from
and writes to ONE shared state object. This `TypedDict` *is* that object. A node
returns a partial dict (e.g. `{"classification": ...}`) and LangGraph merges it
into the running state — the last write to a field wins (plain merge).

Read this file first — once you understand the state, the nodes are just
functions that fill in fields.
"""

from __future__ import annotations

from typing import Any, TypedDict


class InvestigationState(TypedDict, total=False):
    # --- INPUT: the problem statement / search query the user submits -------
    query: str

    # --- single-shot steps (one prompt in, one answer out) ------------------
    normalized: dict[str, Any]        # NormalizedTicket  (search query cleaned into fields)
    classification: dict[str, Any]    # Classification
    context: dict[str, Any]           # RAG search results: past incidents + runbooks
    dedupe: dict[str, Any]            # duplicate-vs-novel triage (deterministic, no LLM)

    # --- OUTPUT: RCA + resolution steps -------------------------------------
    rca: dict[str, Any]               # RootCauseAnalysis
    resolution: dict[str, Any]        # Resolution (fix + validation + prevention)
