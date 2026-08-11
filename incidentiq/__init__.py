"""IncidentIQ investigation loop — a teaching-focused LangGraph MVP.

Give it a problem statement (a search query); it searches incident memory,
runs an agentic tool-loop to gather evidence, then generates a root-cause
analysis and concrete resolution steps.

Flow: normalize -> classify -> retrieve -> dedupe -> rca -> resolution.

This build is RAG-driven: the RCA and resolution come purely from the retrieved
similar past incidents + runbooks. The live-investigation tool loop (Agent 2,
tools.py) is present but NOT wired into the graph — re-enable it when real
monitoring/MCP tools exist (see graph.py). No human-in-the-loop gate — it runs
straight through so the graph is easy to follow.
"""

__all__ = ["build_graph"]

from .graph import build_graph
