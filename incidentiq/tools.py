"""Observability tools the investigation agent can call.

In production these are the strategy's MCP tool servers (Splunk, Datadog,
Deploy API, DB monitor, ...), exposed read-only with least-privilege creds.
For the MVP they are mock functions returning canned, realistic observations
so the plan -> act -> observe -> decide loop is fully demonstrable offline.

Swap-in path: replace the function bodies with MCP client calls; keep the
`TOOLS` registry shape and the graph stays identical.
"""

from __future__ import annotations

from typing import Any, Callable


def splunk_search(query: str) -> dict[str, Any]:
    """Search logs / error rates (read-only)."""
    return {
        "source": "splunk",
        "query": query,
        "result": "Checkout error rate flat until 14:03, then a 9x spike. "
        "Errors dominated by 'DB connection timeout'. Spike ongoing.",
        "signal": {"spike_at": "14:03", "top_error": "DB connection timeout"},
    }


def deploy_api(query: str) -> dict[str, Any]:
    """List recent deployments to a service (read-only)."""
    return {
        "source": "deploy_api",
        "query": query,
        "result": "Deploys to 'checkout' service in the last 3h: "
        "1 deploy at 13:58 (build 2f9a1c, 'increase worker concurrency').",
        "signal": {"deploy_at": "13:58", "build": "2f9a1c"},
    }


def db_monitor(query: str) -> dict[str, Any]:
    """Inspect database connection-pool / query metrics (read-only)."""
    return {
        "source": "db_monitor",
        "query": query,
        "result": "Connection pool usage jumped from ~40% to 100% (maxed) "
        "starting 13:59 and has stayed saturated. Wait-queue growing.",
        "signal": {"pool_saturated_at": "13:59", "state": "maxed"},
    }


def payment_api_latency(query: str) -> dict[str, Any]:
    """Check upstream payment-API latency (read-only)."""
    return {
        "source": "payment_api",
        "query": query,
        "result": "Payment API p95 latency normal (~180ms) across the window. "
        "No upstream degradation detected.",
        "signal": {"p95_ms": 180, "status": "normal"},
    }


# Registry the agent selects from. `name -> (callable, one-line description)`.
TOOLS: dict[str, tuple[Callable[[str], dict[str, Any]], str]] = {
    "splunk_search": (splunk_search, "Search logs and error rates for a service/time window."),
    "deploy_api": (deploy_api, "List recent deployments to a service."),
    "db_monitor": (db_monitor, "Inspect DB connection-pool and query metrics."),
    "payment_api_latency": (payment_api_latency, "Check upstream payment-API latency."),
}


def tool_catalog() -> str:
    """Human/LLM-readable catalogue for the planning + decision prompts."""
    return "\n".join(f"- {name}: {desc}" for name, (_, desc) in TOOLS.items())


def run_tool(name: str, query: str) -> dict[str, Any]:
    """Execute a tool by name with basic guardrails."""
    if name not in TOOLS:
        return {"source": name, "query": query, "result": f"ERROR: unknown tool '{name}'.",
                "signal": {}}
    fn, _ = TOOLS[name]
    return fn(query)
