# IncidentIQ — LangGraph MVP Documentation

This document explains the project end-to-end: what it is, how the graph is
wired, and **what each step does and why it is necessary**. It reflects the
current code exactly — a straight-through, RAG-driven diagnosis pipeline.

---

## 1. What this project is

IncidentIQ is an AI incident-investigation system (NuWare internship project).
The full vision is a 16-step workflow: a messy support ticket comes in, and the
system cleans it, searches historical incident memory, diagnoses the root cause,
and proposes a fix.

**This MVP is the diagnosis core of that workflow, built on LangGraph.** You give
it a *problem statement* (a search query such as *"Checkout page is timing out
for some users since 2pm"*) and it returns:

- a **normalized, classified** version of the ticket,
- the **most similar past incidents + runbooks** retrieved from memory,
- a **triage verdict** (is this a recurrence or something new?),
- a grounded **root-cause analysis (RCA)** — the *why*,
- concrete **resolution steps** — the *what-to-do*.

It runs **fully offline** (a scripted "brain" stands in for the model) so the
flow is inspectable with zero setup, and switches to a **real LLM** the moment
you provide an API key.

### Design principle: use an LLM only where it earns its cost

The framework-strategy doc's golden rule is *"use an agent only where the loop
is actually needed."* This MVP takes the conservative version of that: it is a
**single linear pass**, not an agent loop. Each step is either one cheap model
call, one strong model call, one lookup, or plain deterministic code. There is
no tool-calling, no multi-step agent loop, and no human-in-the-loop gate in this
build — that keeps it fast, predictable, cheap, and easy to reason about.

---

## 2. The core idea behind LangGraph (30 seconds)

A LangGraph app is a **state machine** made of four things:

1. **One shared state object** (a `TypedDict`) — every step reads it and writes
   part of it back.
2. **Nodes** — plain functions `state -> partial update`.
3. **Edges** — connect nodes; a normal edge always goes `A -> B`.
4. **`compile()` once, then `invoke()`** with the initial state.

That's the whole model. In this build the edges form a simple straight line, so
the state just accumulates fields as it flows from node to node.

---

## 3. The graph flow

```
   query (problem statement)
        │
        ▼
   normalize ──▶ classify ──▶ retrieve ──▶ dedupe ──▶ rca ──▶ resolution ──▶ END
   (clean it)   (tag it)      (RAG search)  (triage)   (WHY)   (WHAT-TO-DO)
```

| # | Node | Kind | LLM tier | Reads from state | Writes to state |
|---|------|------|----------|------------------|-----------------|
| 1 | `normalize`   | single LLM call | cheap  | `query`                        | `normalized`     |
| 2 | `classify`    | single LLM call | cheap  | `normalized`                   | `classification` |
| 3 | `retrieve`    | RAG lookup      | — (no LLM) | `normalized`               | `context`        |
| 4 | `dedupe`      | deterministic   | — (no LLM) | `normalized`, `context`    | `dedupe`         |
| 5 | `rca`         | single LLM call | strong | `context`, `dedupe`            | `rca`            |
| 6 | `resolution`  | single LLM call | strong | `rca`, `context`              | `resolution`     |

Wiring lives in [`incidentiq/graph.py`](incidentiq/graph.py); the step functions
live in [`incidentiq/nodes.py`](incidentiq/nodes.py).

---

## 4. Each step — what it does and why it's needed

### Step 1 — `normalize`  *(cheap model, single call)*

**What it does.** Turns the raw free-text query into structured fields:
`title`, `symptom`, `affected_service`, `onset`, `severity` (validated by the
`NormalizedTicket` schema).

**Why it's necessary.** Real tickets are messy, inconsistent free text. Every
downstream step (search, triage, diagnosis) works far better against clean,
predictable fields than against a raw sentence. Normalization is the contract
that lets the rest of the graph assume a known shape. It's a **single call, not
an agent** — one prompt in, one structured answer out — because there's nothing
to loop over.

### Step 2 — `classify`  *(cheap model, single call)*

**What it does.** Tags the incident with a single `category` (Application,
Database, Network, Infrastructure, Security, Unknown), a `confidence`, and a
short `rationale` (the `Classification` schema).

**Why it's necessary.** Category is the routing/prioritisation signal — in a
full system it decides which team, runbooks, and tools are relevant, and feeds
dashboards/metrics. It's deliberately a **cheap single call**: classification is
a one-shot judgement, so spending a strong model or an agent loop on it would
just burn tokens and latency for no gain.

### Step 3 — `retrieve`  *(RAG lookup, no LLM)*

**What it does.** Searches **incident memory** for the most relevant past
incidents and runbooks, using the normalized ticket as the query. Returns the
top-k memories (`context`). It has two interchangeable sources, chosen in
`config.yaml`:
- `canned` — a small built-in demo corpus (offline, no services), and
- `vector_db` — your **real IncidentIQ vector DB** (the Pinecone
  `historical_incidents` namespace built in Step 1 of the project), via a
  `POST /search` call.

Both return the same shape, so the graph doesn't care which ran; if `vector_db`
is unreachable it logs a warning and falls back to `canned`.

**Why it's necessary.** This is the **grounding** step — it's what makes the
diagnosis trustworthy rather than a hallucination. The whole build is
*RAG-driven*: the RCA and resolution are derived from real, retrieved history
("we've seen this before, here's what it was and how we fixed it") instead of
the model's imagination. No retrieval → no evidence → no grounded answer.

### Step 4 — `dedupe`  *(deterministic, no LLM)*

**What it does.** Compares the ticket against the retrieved past incidents by
word overlap (boosted when the affected service name matches) and flags whether
this is likely a **recurrence** of a known incident or something **novel** —
recording `is_duplicate`, `duplicate_of`, `similarity`, and a human-readable
`note`.

**Why it's necessary.** Two reasons. Operationally, duplicate/recurring
incidents shouldn't each be investigated from scratch — catching a recurrence
early points straight at the known cause and fix. Pedagogically, it's the
deliberate counter-example in the graph: **not every step needs a model.** A
plain, cheap, fully-deterministic function is the right tool here, and showing
that keeps the "LLM only where needed" principle concrete.

### Step 5 — `rca`  *(strong model, single call)*

**What it does.** Produces the **root-cause analysis** (`RootCauseAnalysis`
schema): `root_cause`, `evidence_summary`, `runbook_ref`, and a calibrated
`confidence`. It reasons **only** over the retrieved history + the triage note —
it is explicitly told not to invent metrics, logs, or timestamps it wasn't given.

**Why it's necessary.** This is the actual product — the answer to *"why is this
happening?"* It uses the **strong** model tier because root-cause reasoning is
the hardest, highest-value step, where accuracy matters most (the strategy's
cost-aware model routing: cheap models for the easy steps, a strong model here).
Grounding it strictly in retrieved evidence is what keeps it honest.

### Step 6 — `resolution`  *(strong model, single call)*

**What it does.** Turns the RCA into an actionable plan (`Resolution` schema):
ordered `resolution_steps` (preferring how similar past incidents were fixed),
`validation_steps` (how to confirm the fix worked), `preventive_measures` (how
to stop it recurring), and the `risk` of applying the fix.

**Why it's necessary.** A diagnosis without a fix is only half the job. This step
converts the *why* into the *what-to-do*, and by always including validation and
prevention it closes the loop — including feeding the incident + resolution back
into memory so the **next** similar ticket retrieves it. It reuses the strong
tier because writing a safe, correct remediation plan is reasoning-heavy.

---

## 5. Two execution modes + model routing

Every LLM-backed node branches on one flag, `router.mock`:

- **MOCK mode** (no API key, or `FORCE_MOCK=true`): nodes call
  [`incidentiq/mock_brain.py`](incidentiq/mock_brain.py), which returns the same
  Pydantic schemas a real model would — the RCA/resolution are drawn from the
  closest retrieved past incident. Lets the whole graph run offline.
- **LIVE mode** (a provider key is set): nodes call
  [`incidentiq/llm.py`](incidentiq/llm.py) → the configured model, using
  structured output so the result is a validated schema object.

Either way the **state shape is identical**, so the graph doesn't care which
path ran.

**Model routing (tiers).** Settings live in [`config.yaml`](config.yaml):
- `cheap` → `normalize`, `classify` (easy, single-shot),
- `strong` → `rca`, `resolution` (heavy reasoning).

This is the strategy doc's "cheap vs strong per step" — pay for a powerful model
only on the steps that need it.

---

## 6. Data contracts (schemas)

Every node returns a **validated Pydantic object** (in
[`incidentiq/schemas.py`](incidentiq/schemas.py)) before it's stored in state.
This is the "schema-validated output" requirement, and it means a malformed
model response fails fast instead of corrupting downstream steps.

| Schema | Produced by | Purpose |
|---|---|---|
| `NormalizedTicket` | `normalize`   | Clean structured fields from raw text |
| `Classification`   | `classify`    | Category + confidence + rationale |
| `RootCauseAnalysis`| `rca`         | The diagnosed cause + evidence + confidence |
| `Resolution`       | `resolution`  | Fix + validation + prevention + risk |

(`Severity` and `Category` are the enums those schemas use.)

---

## 7. File map

| File | Role |
|---|---|
| [`incidentiq/state.py`](incidentiq/state.py) | The shared `InvestigationState` TypedDict |
| [`incidentiq/schemas.py`](incidentiq/schemas.py) | Pydantic I/O contracts |
| [`incidentiq/nodes.py`](incidentiq/nodes.py) | The six step functions |
| [`incidentiq/graph.py`](incidentiq/graph.py) | Wires nodes + edges, `compile()`s the graph |
| [`incidentiq/retriever.py`](incidentiq/retriever.py) | RAG source (`canned` / `vector_db`) |
| [`incidentiq/mock_brain.py`](incidentiq/mock_brain.py) | Offline scripted "model" |
| [`incidentiq/llm.py`](incidentiq/llm.py) | Live model router (cheap/strong tiers) |
| [`incidentiq/prompts.py`](incidentiq/prompts.py) | System prompts for the live path |
| [`incidentiq/config.py`](incidentiq/config.py) | Loads `config.yaml` + `.env` |
| [`config.yaml`](config.yaml) | Non-secret settings (provider, models, retriever) |
| [`run_demo.py`](run_demo.py) | Runs the graph once and prints each stage |
| [`run_json.py`](run_json.py) | Runs the graph and emits final state as JSON |
| [`dashboard.py`](dashboard.py) | Streamlit UI over the graph |

---

## 8. How to run

Offline (no key needed):

```bash
pip install -r requirements.txt
python run_demo.py
python run_demo.py "Users can't log in, seeing 500 errors on the auth service"
```

Live (real reasoning) — add a free Gemini key to `.env`, set the provider in
`config.yaml`, then:

```bash
pip install langchain-google-genai
python run_demo.py
```

Dashboard:

```bash
streamlit run dashboard.py
```

See the [README](README.md) for the full free-API-key walkthrough.

---

## 9. What this build intentionally leaves out (and why)

To keep the MVP a clean, predictable RAG pipeline, three capabilities from the
broader strategy are **not** in this version:

- **Live tool-calling** (Splunk / Deploy API / DB monitor via MCP),
- **The multi-step agent loop** (plan → act → observe → decide),
- **The human-in-the-loop approval gate.**

They were removed because this version diagnoses purely from retrieved history —
it never touches live production systems, so there's nothing to gate and no loop
to run. They belong to a later, higher-risk phase (an agent that queries live
monitoring and proposes real remediations), which is deliberately kept as a
separate project with its own guardrails.

**Where they'd re-attach:** live tools would slot in as new nodes between
`dedupe` and `rca` (gathering fresh evidence before diagnosis), and a
human-in-the-loop gate would sit between `rca`/`resolution` and any node that
writes to production — compiling the graph with a checkpointer and pausing on an
`interrupt()`.
