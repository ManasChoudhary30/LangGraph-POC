"""IncidentIQ dashboard — search a problem statement, get a presentable result.

A Streamlit UI over the LangGraph investigation. Type an incident description,
click Investigate, and see the whole pipeline: normalization, RAG search,
dedupe/triage, the agent tool-loop evidence, the root-cause analysis, and the
resolution steps.

Run it:
    streamlit run dashboard.py

Works offline (mock) with no key. To use a real model, pick a provider in the
sidebar and paste its key (Google Gemini has a free tier — get one at
https://aistudio.google.com/apikey). The graph runs in a fresh subprocess, so
the key you enter is used immediately — no restart needed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import streamlit as st

from run_json import RESULT_MARKER

ROOT = Path(__file__).resolve().parent

PROVIDERS = {
    "Mock (offline, no key)": None,
    "Google Gemini (free tier)": ("google_genai", "GOOGLE_API_KEY"),
    "Anthropic Claude": ("anthropic", "ANTHROPIC_API_KEY"),
    "OpenAI": ("openai", "OPENAI_API_KEY"),
    "Groq (free tier)": ("groq", "GROQ_API_KEY"),
}

st.set_page_config(page_title="IncidentIQ", page_icon="🛠️", layout="wide")


# --------------------------------------------------------------------------- #
# Run the graph in a subprocess so the chosen key is picked up immediately.    #
# --------------------------------------------------------------------------- #
def run_investigation(query: str, provider_choice: str, api_key: str,
                      max_iters: int) -> dict:
    env = dict(os.environ)
    env["MAX_ITERATIONS"] = str(max_iters)
    prov = PROVIDERS.get(provider_choice)
    if prov is None:
        env["FORCE_MOCK"] = "true"           # Mock selected -> offline scripted brain
    else:
        env["LLM_PROVIDER"] = prov[0]
        env["FORCE_MOCK"] = "false"
        if api_key.strip():
            env[prov[1]] = api_key.strip()   # sidebar key wins…
        # …otherwise run_json/Settings reads the key from your .env file.

    proc = subprocess.run(
        [sys.executable, "run_json.py", query],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "run_json.py failed")
    out = proc.stdout
    if RESULT_MARKER not in out:
        raise RuntimeError("No result produced.\n\n" + (proc.stderr or out)[-1500:])
    return json.loads(out.split(RESULT_MARKER, 1)[1].strip())


# --------------------------------------------------------------------------- #
# Sidebar — model selection.                                                   #
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.header("⚙️ Model")
    provider_choice = st.selectbox("Reasoning engine", list(PROVIDERS.keys()))
    api_key = ""
    if PROVIDERS[provider_choice] is not None:
        api_key = st.text_input(f"{provider_choice} API key", type="password",
                                placeholder="paste key…")
        if provider_choice.startswith("Google"):
            st.caption("Free key: https://aistudio.google.com/apikey")
    else:
        st.caption("No key needed. Runs the scripted offline demo.")
    max_iters = st.slider("Investigation step budget", 1, 10, 6,
                          help="Caps the agent's plan→act→observe→decide loop.")
    st.divider()
    st.caption("Flow: normalize → classify → retrieve → dedupe → RCA → "
               "resolution  ·  RAG-only (live tools disabled)")


# --------------------------------------------------------------------------- #
# Main — search box.                                                           #
# --------------------------------------------------------------------------- #
st.title("🛠️ IncidentIQ")
st.caption("Describe the problem; get a grounded root-cause analysis and a fix.")

query = st.text_area(
    "Problem statement",
    value="Checkout page is timing out for some users since 2pm.",
    height=80,
)
go = st.button("🔍 Investigate", type="primary", width='stretch')

if go:
    with st.spinner("Investigating…"):
        try:
            result = run_investigation(query, provider_choice, api_key, max_iters)
            st.session_state["result"] = result
        except Exception as exc:  # noqa: BLE001
            st.session_state["result"] = None
            st.error(f"Run failed: {exc}")


# --------------------------------------------------------------------------- #
# Render results.                                                              #
# --------------------------------------------------------------------------- #
def render(result: dict) -> None:
    s = result["state"]
    mode = result["mode"]
    if mode == "mock":
        st.info("🧪 **Offline mock mode** — scripted demo scenario. Add a key in "
                "the sidebar for real reasoning over your query.")
    else:
        st.success(f"🟢 **Live** — reasoning via `{mode.split(':', 1)[1]}`")

    n = s.get("normalized", {})
    c = s.get("classification", {})
    rca = s.get("rca", {})
    res = s.get("resolution", {})
    d = s.get("dedupe", {})

    # headline metrics
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Category", c.get("category", "—"),
              f"conf {c.get('confidence', '—')}")
    m2.metric("Severity", str(n.get("severity", "—")))
    m3.metric("RCA confidence", rca.get("confidence", "—"))
    m4.metric("Triage", "Duplicate" if d.get("is_duplicate") else "Novel",
              f"sim {d.get('similarity', '—')}")

    # normalized + triage
    left, right = st.columns(2)
    with left:
        st.subheader("📋 Normalized")
        st.write(f"**Title:** {n.get('title')}")
        st.write(f"**Symptom:** {n.get('symptom')}")
        st.write(f"**Service:** {n.get('affected_service')}  ·  "
                 f"**Onset:** {n.get('onset')}")
        if c.get("rationale"):
            st.caption(c["rationale"])
    with right:
        st.subheader("🔁 Dedupe / triage")
        (st.warning if d.get("is_duplicate") else st.info)(d.get("note", "—"))

    # retrieved memory
    st.subheader("🔎 Retrieved memory (RAG)")
    for doc in s.get("context", {}).get("hits", []):
        with st.expander(f"[{doc['id']}] {doc['title']}  ·  {doc['kind']}"):
            st.write(doc.get("summary", ""))
            if doc.get("resolution"):
                st.caption(f"Past resolution: {doc['resolution']}")

    # RCA
    st.subheader("🎯 Root cause (from retrieved history)")
    with st.container(border=True):
        st.write(f"**{rca.get('root_cause', '—')}**")
        st.write(rca.get("evidence_summary", ""))
        st.caption(f"Runbook: {rca.get('runbook_ref') or '(none)'}  ·  "
                   f"Confidence: {rca.get('confidence')}")

    # resolution
    st.subheader("✅ Resolution")
    r1, r2, r3 = st.columns(3)
    with r1:
        st.markdown("**Fix steps**")
        for step in res.get("resolution_steps", []):
            st.write(f"- {step}")
    with r2:
        st.markdown("**Validation**")
        for step in res.get("validation_steps", []):
            st.write(f"- {step}")
    with r3:
        st.markdown("**Prevention**")
        for step in res.get("preventive_measures", []):
            st.write(f"- {step}")
    st.caption(f"Risk: {res.get('risk', '—')}")


if st.session_state.get("result"):
    render(st.session_state["result"])
