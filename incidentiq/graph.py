"""Wire the nodes into a LangGraph StateGraph.

Flow (RAG-driven):

    normalize -> classify -> retrieve -> dedupe -> rca -> resolution -> END

The RCA and resolution are generated purely from RAG: the retrieved similar
PAST INCIDENTS + RUNBOOKS.

LangGraph vocabulary used here:
  * add_node(name, fn)  -> register a step
  * add_edge(a, b)      -> always go a -> b
  * compile()           -> turn the definition into a runnable graph

A single .invoke() runs the whole flow start to finish.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from . import nodes
from .state import InvestigationState


def build_graph():
    g = StateGraph(InvestigationState)

    # Register the steps.
    g.add_node("normalize", nodes.normalize_node)
    g.add_node("classify", nodes.classify_node)
    g.add_node("retrieve", nodes.retrieve_node)
    g.add_node("dedupe", nodes.dedupe_node)
    g.add_node("rca", nodes.rca_node)
    g.add_node("resolution", nodes.resolution_node)

    # Linear flow: clean the query -> classify -> search memory -> triage ->
    # diagnose from that memory -> propose the fix.
    g.add_edge(START, "normalize")
    g.add_edge("normalize", "classify")
    g.add_edge("classify", "retrieve")
    g.add_edge("retrieve", "dedupe")
    g.add_edge("dedupe", "rca")
    g.add_edge("rca", "resolution")
    g.add_edge("resolution", END)

    return g.compile()
