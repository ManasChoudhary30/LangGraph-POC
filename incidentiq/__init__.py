"""IncidentIQ investigation — a teaching-focused LangGraph MVP.

Give it a problem statement (a search query); it searches incident memory,
triages it, then generates a root-cause analysis and concrete resolution steps.

Flow: normalize -> classify -> retrieve -> dedupe -> rca -> resolution.

This build is RAG-driven: the RCA and resolution come purely from the retrieved
similar past incidents + runbooks. It runs straight through so the graph is easy
to follow.
"""

__all__ = ["build_graph"]

from .graph import build_graph
