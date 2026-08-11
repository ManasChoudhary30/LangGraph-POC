"""The typed, shared graph state — the heart of a LangGraph app.

In LangGraph you don't pass arguments between functions; every node reads from
and writes to ONE shared state object. This `TypedDict` *is* that object. A node
returns a partial dict (e.g. `{"classification": ...}`) and LangGraph merges it
into the running state. That merge is the whole model:

  * Most fields are overwritten by the last write (plain merge).
  * `evidence` uses an ADDITIVE REDUCER (`Annotated[list, operator.add]`) so each
    tool observation is APPENDED instead of replacing the list. That accumulating
    list is the audit trail of the investigation loop.

Read this file first — once you understand the state, the nodes are just
functions that fill in fields.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class InvestigationState(TypedDict, total=False):
    # --- INPUT: the problem statement / search query the user submits -------
    query: str

    # --- pre-agent, single-shot steps (one prompt in, one answer out) -------
    normalized: dict[str, Any]        # NormalizedTicket  (search query cleaned into fields)
    classification: dict[str, Any]    # Classification
    context: dict[str, Any]           # RAG search results: past incidents + runbooks
    dedupe: dict[str, Any]            # duplicate-vs-novel triage (deterministic, no LLM)

    # --- Agent 1: planning --------------------------------------------------
    plan: dict[str, Any]              # InvestigationPlan

    # --- Agent 2: the plan -> act -> observe -> decide tool loop ------------
    evidence: Annotated[list[dict[str, Any]], operator.add]  # ACCUMULATES (reducer)
    iterations: int
    max_iterations: int
    next_action: dict[str, Any] | None  # ToolCall, or None when the agent is done
    correlation: str

    # --- OUTPUT: RCA + resolution steps -------------------------------------
    rca: dict[str, Any]               # RootCauseAnalysis
    resolution: dict[str, Any]        # Resolution (fix + validation + prevention)
