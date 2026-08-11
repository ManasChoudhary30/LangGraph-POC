"""End-to-end demo of the IncidentIQ LangGraph investigation.

You give it a PROBLEM STATEMENT (a search query); the graph searches memory,
runs the agent tool-loop to gather evidence, then generates a root-cause
analysis and concrete resolution steps.

Usage:
    python run_demo.py
    python run_demo.py "Checkout page is timing out for some users since 2pm."
    python run_demo.py "Users can't log in, seeing 500 errors on the auth service"

Runs fully offline in MOCK mode when no API key is set (see .env.example). In
mock mode the deep investigation is the scripted checkout example, but your
query still flows through normalization and retrieval so you can watch the
graph react to it.
"""

from __future__ import annotations

import sys

# Make the arrows/em-dashes render on the Windows console (cp1252 by default).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

from incidentiq.config import settings
from incidentiq.graph import build_graph

DEFAULT_QUERY = "Checkout page is timing out for some users since 2pm."


def hr(title: str = "") -> None:
    print("\n" + "=" * 72)
    if title:
        print(title)
        print("=" * 72)


def main() -> None:
    query = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_QUERY

    mode = "MOCK (offline, no API key)" if settings.mock_mode else \
        f"LIVE via {settings.llm_provider}"
    hr(f"IncidentIQ — LangGraph investigation   [{mode}]")
    print(f"Problem statement (query): {query!r}")

    # Build and run the graph to completion. No checkpointer / no HITL, so a
    # single .invoke() runs the whole flow and returns the final state.
    graph = build_graph()
    final = graph.invoke({"query": query})

    # --- what the graph produced along the way -------------------------------
    n = final.get("normalized", {})
    c = final.get("classification", {})
    hr("1) NORMALIZE + CLASSIFY  (single-shot, no agent)")
    print(f"Title    : {n.get('title')}")
    print(f"Symptom  : {n.get('symptom')}")
    print(f"Service  : {n.get('affected_service')}   Onset: {n.get('onset')}   "
          f"Severity: {n.get('severity')}")
    print(f"Category : {c.get('category')} (confidence {c.get('confidence')})")

    hr("2) RETRIEVE  (RAG search over incident memory)")
    for doc in final.get("context", {}).get("hits", []):
        print(f"  [{doc['id']}] ({doc['kind']}) {doc['title']}")

    d = final.get("dedupe", {})
    hr("2b) DEDUPE / TRIAGE  (deterministic — no LLM)")
    flag = "DUPLICATE" if d.get("is_duplicate") else "NOVEL"
    print(f"[{flag}] similarity={d.get('similarity')}  {d.get('note')}")

    rca = final.get("rca", {})
    hr("3) ROOT CAUSE ANALYSIS  (from retrieved history — the WHY)")
    print(f"Root cause : {rca.get('root_cause')}")
    print(f"Evidence   : {rca.get('evidence_summary')}")
    print(f"Runbook    : {rca.get('runbook_ref') or '(none)'}")
    print(f"Confidence : {rca.get('confidence')}")

    res = final.get("resolution", {})
    hr("4) RESOLUTION  (the WHAT-TO-DO)")
    print("Fix steps:")
    for i, step in enumerate(res.get("resolution_steps", []), 1):
        print(f"  {i}. {step}")
    print("Validation:")
    for step in res.get("validation_steps", []):
        print(f"  - {step}")
    print("Prevention:")
    for step in res.get("preventive_measures", []):
        print(f"  - {step}")
    print(f"Risk: {res.get('risk')}")
    hr("Done.")


if __name__ == "__main__":
    main()
