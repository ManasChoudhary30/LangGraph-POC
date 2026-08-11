# IncidentIQ — a LangGraph learning MVP

A small, heavily-commented **LangGraph** app that teaches the agentic-framework
basics through the IncidentIQ use case: you give it a **problem statement (a
search query)**, it searches incident memory, runs an **agent tool-loop** to
gather evidence, and generates a **root-cause analysis + resolution steps**.

It runs **offline with no API key** (a scripted "brain" stands in for the model),
so you can read the code, run it, and see every step immediately. Add a free
Gemini key to make it reason over any query for real.

> No human-in-the-loop gate in this version — it runs straight through so the
> graph is easy to follow.

---

## 1. Run it (30 seconds)

```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run_demo.py
```

Try your own problem statement:

```
python run_demo.py "Users can't log in, seeing 500 errors on the auth service"
```

You'll see the stages print in order: normalize → classify → retrieve → dedupe
→ plan → investigate (the tool loop) → RCA → resolution.

### Or use the dashboard (search box + presentable results)

```
streamlit run dashboard.py
```

Opens a web UI: type a problem statement, click **Investigate**, and get a
formatted result — category/severity/confidence metrics, retrieved memory, the
dedupe/triage verdict, the investigation evidence table, the root cause, and the
resolution steps. Pick a model and paste a key in the sidebar to go live (or
leave it on Mock). Screenshot-worthy and good for demos.

---

## 2. The one idea behind LangGraph

A LangGraph app is a **state machine**:

- There is **one shared state object** (a `TypedDict`). Every step reads it and
  writes part of it back.
- Each step is a **node** (a plain function `state -> partial update`).
- **Edges** connect nodes. A normal edge always goes A → B. A **conditional
  edge** runs a small router function that *returns the name of the next node* —
  this is how you get branching and **loops**.
- You `compile()` the graph once, then `invoke()` it with the initial state.

That's the whole model. Everything in this repo is those four things.

### The flow in this app

```
   query (problem statement)
        |
   normalize -> classify -> retrieve -> dedupe -> rca -> resolution -> END
                              (RAG)     (triage)  (WHY)   (WHAT-TO-DO)
```

This build is **RAG-driven**: the RCA and resolution are generated purely from
the retrieved similar **past incidents + runbooks**. The live-investigation
**tool loop is intentionally disabled** — `tools.py` (mock Splunk/Deploy/DB
monitor) and the Agent-2 nodes still exist but nothing calls them during
generation. Re-enable them when you have real monitoring/MCP tools (see the
commented block in `incidentiq/graph.py`).

The `dedupe` node is a good teaching counter-example: a plain deterministic step
(no model at all) that flags whether the incident is a recurrence of a past one.

---

## 3. Where each concept lives (read in this order)

| File | What it teaches |
|---|---|
| [`incidentiq/state.py`](incidentiq/state.py) | **The shared state** + the additive **reducer** (`evidence` accumulates). Start here. |
| [`incidentiq/schemas.py`](incidentiq/schemas.py) | **Structured output** — every node returns a validated Pydantic object. |
| [`incidentiq/nodes.py`](incidentiq/nodes.py) | **Nodes** (the step functions) + the **conditional-edge router** that makes the loop. Includes `dedupe_node` — a deterministic, no-LLM step. |
| [`config.yaml`](config.yaml) | **All settings** — provider, models, retriever mode. (Secrets stay in `.env`.) |
| [`incidentiq/retriever.py`](incidentiq/retriever.py) | **RAG source** — `canned` corpus vs your real `vector_db`, chosen in `config.yaml`. |
| [`dashboard.py`](dashboard.py) | **Streamlit UI** — search box + presentable results (runs the graph per search). |
| [`incidentiq/graph.py`](incidentiq/graph.py) | **The wiring** — `add_node` / `add_edge` / `add_conditional_edges` / `compile`. The whole graph in one screen. |
| [`incidentiq/tools.py`](incidentiq/tools.py) | The **tools** the agent can call (mock Splunk/Deploy/DB monitor). Present but currently unused. |
| [`incidentiq/mock_brain.py`](incidentiq/mock_brain.py) | The **offline** scripted model (so it runs with no key). |
| [`incidentiq/llm.py`](incidentiq/llm.py) | The **online** path — routes to a real model with structured output. |
| [`run_demo.py`](run_demo.py) | Builds the graph and runs it end to end. |

---

## 4. What "offline mode" actually does

With no API key, the nodes call `mock_brain` instead of a model. Your query
flows through `normalize` and `retrieve` (so you see the graph react to input),
but the deeper investigation is the **scripted checkout example** from the
strategy doc, and the RCA/resolution text is written into `mock_brain.py`. It is
a demonstration of the *flow*, not real analysis.

To make it reason over an arbitrary problem statement, add a real model (below).

---

## 5. Use a real model (free Gemini key)

Google's Gemini has a genuinely free tier — the easiest way to see live
reasoning:

1. Get a free key at **https://aistudio.google.com/apikey**.
2. Put the **key** in `.env` (secrets only ever go here):
   ```
   GOOGLE_API_KEY=your_key_here
   ```
3. The **provider and models** live in `config.yaml` (not `.env`):
   ```yaml
   llm_provider: google_genai
   models:
     cheap: gemini-3.5-flash-lite      # free tier: ~500 requests/day
     mid: gemini-3.5-flash-lite
     strong: gemini-3.5-flash-lite
   ```
4. Install the provider package:
   ```
   pip install langchain langchain-google-genai
   ```
5. Run again — the banner says `LIVE via google_genai`, and the RCA + resolution
   are generated from your actual query.

Notes: free-tier model quotas are small — if you hit a 404 "model no longer
available" or a 429, run `python list_models.py` and pick a model your key
supports (the `flash-lite` line has the highest free daily cap). Anthropic /
OpenAI / Groq also work — set `llm_provider` in `config.yaml` and the matching
key in `.env`.

---

## 6. Try changing something (best way to learn)

- **Switch the RAG source:** in `config.yaml` set `retriever.mode: vector_db`
  (and point `retriever.vector_db.url` / `namespace` at your Pinecone `:8001`
  service) to search your real historical incidents instead of the canned
  corpus. Leave it `canned` for offline learning. (If `vector_db` can't reach
  the service, it prints a warning and falls back to canned.)
- **Change any setting:** everything non-secret is in `config.yaml` — models,
  provider, `max_iterations`, `top_k`. No code edits, no hardcoding.
- **Add a tool:** add a function to `tools.py` and register it in the `TOOLS`
  dict. (Tools are currently disabled in the flow — see `graph.py` to re-enable
  the loop.)
- **Add a node:** write a function in `nodes.py`, then `add_node` + `add_edge`
  it in `graph.py`. For example, add a `dedupe` node between `retrieve` and
  `plan`.
- **Raise/lower the loop budget:** set `MAX_ITERATIONS` in `.env` and watch the
  agent take more or fewer tool calls.
- **Plug in your real vector DB:** replace the body of `retrieve()` in
  `retriever.py` — everything else stays the same.
- **Add HITL back:** compile with `MemorySaver()` and add an `interrupt()` node
  before `resolution` (this is what a production, human-gated version does).

---

## 7. How this maps to the IncidentIQ project

This is the **agentic core** (Phase 4 → resolution) of the 16-step workflow, in
isolation, so you can learn LangGraph without the rest of the system:

- `retrieve` is where your existing **vector DB** (Step 1, already built) plugs in.
- `tools.py` is where real **monitoring tools / MCP servers** replace the mocks.
- `rca` + `resolution` are the outputs you'd write back to the ticket.
