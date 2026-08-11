"""RAG retrieval — two selectable sources (set `retriever.mode` in config.yaml).

  * mode: canned     -> the small built-in demo corpus below (offline; no
                        services needed). Good for learning/demos.
  * mode: vector_db  -> YOUR real IncidentIQ vector DB — the Pinecone
                        `historical_incidents` namespace on :8001 (already built
                        in project_repo). This is the real historical data.

Both return the SAME shape (a list of memory dicts), so the rest of the graph
doesn't care which source ran. `retrieve()` just dispatches on the config mode.
"""

from __future__ import annotations

import sys
from typing import Any

from .config import settings

# A tiny stand-in "incident memory" for the canned mode. In production this is
# what your vector DB returns: top-k past incidents + runbook chunks.
_CANNED_MEMORY: list[dict[str, Any]] = [
    {
        "id": "#4471",
        "kind": "past_incident",
        "title": "Checkout DB connection pool exhausted",
        "summary": "A deploy raised concurrency; the DB connection pool maxed "
        "out and checkout requests timed out. Fixed by rolling back the deploy.",
        "resolution": "Rolled back the offending deploy; raised pool size.",
    },
    {
        "id": "#3980",
        "kind": "past_incident",
        "title": "Payment API latency spike",
        "summary": "Upstream payment provider latency caused checkout slowness. "
        "Mitigated with a circuit breaker.",
        "resolution": "Enabled circuit breaker on payment API calls.",
    },
    {
        "id": "RB-142",
        "kind": "runbook",
        "title": "Checkout latency triage",
        "summary": "1) check error rate  2) check recent deploys  3) check DB "
        "pool  4) check payment API  5) correlate on timeline; roll back suspect "
        "deploy if it aligns with onset.",
    },
]


# --------------------------------------------------------------------------- #
# Mode 1: canned demo corpus (offline).                                        #
# --------------------------------------------------------------------------- #
def retrieve_canned(query: str, k: int) -> list[dict[str, Any]]:
    """Naive keyword-overlap search over the built-in demo corpus."""
    q = query.lower()
    scored = []
    for doc in _CANNED_MEMORY:
        blob = f"{doc['title']} {doc['summary']}".lower()
        score = sum(1 for w in q.split() if len(w) > 3 and w in blob)
        scored.append((score, doc))
    scored.sort(key=lambda s: s[0], reverse=True)
    ranked = [doc for score, doc in scored if score > 0] or _CANNED_MEMORY
    return ranked[:k]


# --------------------------------------------------------------------------- #
# Mode 2: your real IncidentIQ vector DB (Pinecone :8001 /search).             #
# --------------------------------------------------------------------------- #
def retrieve_from_incident_db(query: str, k: int) -> list[dict[str, Any]]:
    """Semantic search against your real vector DB (URL/namespace from config).

    Talks to the same REST surface as project_repo's vector-db service:
    POST /search -> list of {id, score, document, metadata}. Maps each hit into
    the memory shape the graph expects.
    """
    import httpx  # imported lazily so canned mode needs no HTTP dependency

    resp = httpx.post(
        f"{settings.vector_db_url.rstrip('/')}/search",
        json={"query": query, "top_k": k, "namespace": settings.vector_db_namespace},
        timeout=60,
    )
    resp.raise_for_status()
    hits = resp.json()
    return [
        {
            "id": (h.get("metadata") or {}).get("number", h.get("id", "")),
            "kind": "past_incident",
            "title": (h.get("metadata") or {}).get("short_description", ""),
            "summary": h.get("document", ""),
            "resolution": (h.get("metadata") or {}).get("resolution", ""),
        }
        for h in hits
    ]


# --------------------------------------------------------------------------- #
# Dispatcher — picks the source from config.yaml (`retriever.mode`).           #
# --------------------------------------------------------------------------- #
def retrieve(query: str, k: int | None = None) -> list[dict[str, Any]]:
    """Return the top-k relevant memories, using the configured source."""
    k = k or settings.retriever_top_k
    if settings.retriever_mode == "vector_db":
        try:
            return retrieve_from_incident_db(query, k)
        except Exception as exc:  # noqa: BLE001 - don't crash the graph if DB is down
            print(f"[retriever] vector_db mode failed ({exc}); "
                  f"falling back to canned corpus.", file=sys.stderr)
            return retrieve_canned(query, k)
    return retrieve_canned(query, k)
