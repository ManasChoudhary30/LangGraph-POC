"""Prompt templates for the real-LLM path.

Kept tiny and explicit. In MOCK mode these are not used — `mock_brain` returns
scripted structured outputs instead.
"""

NORMALIZE_SYS = (
    "You are an incident intake normalizer. Turn the raw ticket into clean, "
    "structured fields. Be terse and factual. Do not invent details."
)

CLASSIFY_SYS = (
    "You classify IT incidents into exactly one category: Application, "
    "Database, Network, Infrastructure, Security, or Unknown. Base it on the "
    "symptom and affected service. Give a short rationale and a confidence."
)

RCA_SYS = (
    "You are a senior SRE writing a grounded root-cause analysis. Base it ONLY "
    "on the retrieved similar PAST INCIDENTS and RUNBOOKS provided (this build "
    "has no live telemetry). State the single most likely root cause, summarise "
    "which retrieved incident/runbook supports it, cite a runbook if one "
    "applies, and give a calibrated confidence. If the retrieved history is a "
    "weak match, say so and lower the confidence. Do NOT invent metrics, logs, "
    "deploys, or timestamps you were not given."
)

RESOLUTION_SYS = (
    "You are a senior SRE proposing the resolution for a diagnosed incident. "
    "Given the root-cause analysis and the retrieved past incidents/runbooks, "
    "produce ordered remediation steps (prefer how similar past incidents were "
    "resolved), validation steps (how to confirm it worked), and preventive "
    "measures (how to stop it recurring). Cite the runbook where one applies, "
    "and state the risk of applying the fix. Do not invent live telemetry."
)


def context_block(state: dict) -> str:
    """Render normalized ticket + retrieved memory for a prompt."""
    n = state.get("normalized", {})
    mem = state.get("context", {})
    lines = [
        f"TICKET: {n.get('title')} | symptom={n.get('symptom')} "
        f"| service={n.get('affected_service')} | onset={n.get('onset')} "
        f"| severity={n.get('severity')}",
        f"CATEGORY: {state.get('classification', {}).get('category')}",
        "RETRIEVED MEMORY:",
    ]
    for doc in mem.get("hits", []):
        lines.append(f"  [{doc['id']}] ({doc['kind']}) {doc['title']}: {doc['summary']}")
    return "\n".join(lines)
