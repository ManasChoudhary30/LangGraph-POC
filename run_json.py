"""Run the graph once and print the final state as JSON.

Used by the Streamlit dashboard: running the graph in a fresh subprocess means
any API key the dashboard passes via environment is picked up cleanly (no
module-singleton/reload issues). Also handy for scripting.

Usage:  python run_json.py "Checkout page is timing out since 2pm"
"""

from __future__ import annotations

import json
import sys

from incidentiq.config import settings
from incidentiq.graph import build_graph

RESULT_MARKER = "<<<INCIDENTIQ_JSON>>>"


def main() -> None:
    query = sys.argv[1] if len(sys.argv) > 1 else ""
    graph = build_graph()
    final = graph.invoke({"query": query})
    payload = {
        "mode": "mock" if settings.mock_mode else f"live:{settings.llm_provider}",
        "state": final,
    }
    # Marker lets the caller ignore any provider log noise before the JSON.
    print(RESULT_MARKER)
    print(json.dumps(payload, default=str))


if __name__ == "__main__":
    main()
