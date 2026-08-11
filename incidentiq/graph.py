"""Wire the nodes into a LangGraph StateGraph.

Current flow (RAG-driven — no live tools):

    normalize -> classify -> retrieve -> dedupe -> rca -> resolution -> END

The RCA and resolution are generated purely from RAG: the retrieved similar
PAST INCIDENTS + RUNBOOKS. The live-investigation tool loop (Agent 2:
plan -> decide <-> act -> correlate, which calls the monitoring tools in
tools.py) is intentionally NOT wired in right now — `tools.py` stays in the repo
but nothing calls it during generation. Add it back once you have real
monitoring / MCP servers (see the commented block at the bottom).

LangGraph vocabulary used here:
  * add_node(name, fn)  -> register a step
  * add_edge(a, b)      -> always go a -> b
  * compile()           -> turn the definition into a runnable graph

No checkpointer / no HITL — a single .invoke() runs the whole flow.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from . import nodes
from .state import InvestigationState


def build_graph(checkpointer=None):
    g = StateGraph(InvestigationState)

    # Register the active steps (all RAG / reasoning — none call tools.py).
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

    return g.compile(checkpointer=checkpointer)


# --- To re-enable the live-investigation tool loop later ---------------------
# The nodes still exist in nodes.py (plan_node, decide_node, act_node,
# correlate_node, route_after_decide) and the tools in tools.py. Once you have
# real monitoring/MCP tools, register them and insert the loop between `dedupe`
# and `rca`:
#
#     g.add_node("plan", nodes.plan_node)
#     g.add_node("decide", nodes.decide_node)
#     g.add_node("act", nodes.act_node)
#     g.add_node("correlate", nodes.correlate_node)
#     g.add_edge("dedupe", "plan")
#     g.add_edge("plan", "decide")
#     g.add_conditional_edges("decide", nodes.route_after_decide,
#                             {"act": "act", "correlate": "correlate"})
#     g.add_edge("act", "decide")
#     g.add_edge("correlate", "rca")   # (replace the direct dedupe -> rca edge)
