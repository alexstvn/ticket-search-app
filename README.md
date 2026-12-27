# Ticket Resolution Search

A ticket-handling tool that helps support teams find **previously resolved tickets for a similar issue**. Describe a problem in plain English (or type a ticket number) and the app returns the closest past tickets along with how they were resolved, so you can reuse a known fix instead of starting from scratch.

> **About this project & confidentiality**
>
> I originally built this tool during a project at Accenture for New York Life. This public version has been scrubbed for confidentiality:
>
> - **No original data is included.** All ticket data in this repo is **fully synthetic**, produced by [`backend/generate_sample_data.py`](backend/generate_sample_data.py) from generic IT-helpdesk templates. Every ticket, person, team, and note is fictional.
> - **No derived artifacts are included.** Search indexes, embeddings, and feedback files built from the original data have been removed and are not part of this repo or its history.
> - **Client-specific references have been removed.** System names, internal terminology, domain acronyms, team names, and dataset details from the original engagement have been replaced with generic equivalents.
>
> The code shows the approach and architecture only. It contains no proprietary data or client information.

---

## Features

- **Natural-language search** over past tickets using sentence embeddings + FAISS
- **Direct ticket lookup:** typing `INC0010042` jumps straight to that ticket
- **Four search modes**

  | Mode | What it does | Needs AI? |
  |---|---|---|
  | **Standard** | Pure semantic similarity: finds tickets that *mean* the same thing even if the words differ | No |
  | **Smart Search** | Hybrid BM25 keyword + semantic scoring; acronyms and quoted phrases in the query are treated as must-match terms | No |
  | **Azure AI** | Rewrites the query with Azure OpenAI before searching, and explains each match with keywords | Azure credentials |
  | **Ollama AI** | Same as Azure AI, using a local model | Ollama installed |

- **Feedback loop:** "Helpful / Not relevant" votes adjust future rankings for similar queries (weighted by query-embedding similarity)
- **Auto-Assign:** suggests who should take a new ticket based on who resolved the most similar past tickets
- **Filters** by priority, assignment group, state, and created/resolved date range
- **Runs locally.** Standard and Smart Search work fully offline after the one-time index build.

## Tech stack

**Backend:** Python, FastAPI, sentence-transformers (`all-MiniLM-L6-v2`), FAISS, rank-bm25, pandas
**Frontend:** vanilla HTML/CSS/JS (served by FastAPI)
**Optional LLM:** Azure OpenAI or Ollama (OpenAI-compatible API)

---

## Quick start

Requires **Python 3.10+**.

```bash
cd backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# (Optional) regenerate the synthetic dataset; a 300-row sample is already included
python generate_sample_data.py --rows 300

# Build the search index (first run downloads the ~90 MB embedding model)
python build_index.py

# Start the app
uvicorn main:app --reload
```

Open **http://localhost:8000**. Try queries like *"vpn keeps dropping when working from home"*, *"outlook not getting new mail"*, or *"SSN showing in export"*.

---

## Using your own data

Point `RAW_EXCEL_PATH` in [`backend/config.py`](backend/config.py) at an Excel export with these columns (or edit the `COL_*` values to match your headers), then re-run `python build_index.py`:

| Column | Description |
|---|---|
| `Number` | Ticket number, e.g. INC0012345 |
| `Reference` | Alternate reference ID |
| `Priority` | e.g. 1 - Critical, 2 - High |
| `Created` / `Updated` / `Resolved` | Timestamps |
| `Response Date` | SLA response date |
| `State` | e.g. Resolved, Closed |
| `Assignment group` | Team assigned to the ticket |
| `Assigned to` | Person assigned |
| `Short description` | One-line summary |
| `Description` | Full problem description |
| `Close notes` | Resolution summary |
| `Comments and Work notes` | Notes thread (`YYYY-MM-DD HH:MM:SS - Name (Work notes)` headers) |

`backend/data/index/` and `backend/data/feedback.json` are gitignored, so generated artifacts are never committed.

---

## Optional: AI search modes

### Azure OpenAI

Create `backend/.env` (gitignored):

```
AZURE_OPENAI_ENDPOINT=https://your-resource-name.openai.azure.com/
AZURE_OPENAI_API_KEY=your-key-here
AZURE_OPENAI_DEPLOYMENT=gpt-4o
AZURE_OPENAI_API_VERSION=2024-02-01
```

Then `pip install python-dotenv` and add `from dotenv import load_dotenv; load_dotenv()` to the top of `backend/main.py`, or simply export the variables in your shell. Restart the server and pick **Azure AI** in the mode dropdown. A green dot means it's connected.

### Ollama (fully local)

Install [Ollama](https://ollama.com), run `ollama pull llama3.2`, and restart the server. Set `OLLAMA_MODEL` in `config.py` (or as an env var) to use a different model.

---

## How ranking works

1. **Ticket-number detection:** queries containing `INC…`, `RITM…`, `CHG…`, etc. bypass scoring and return exact matches.
2. **Candidate retrieval:** FAISS inner-product search over normalised embeddings (and BM25 in Smart Search), over-fetching `top_k × CANDIDATE_MULTIPLIER` before filters are applied.
3. **Hybrid scoring:** normalised semantic and BM25 scores are blended (`HYBRID_SEMANTIC_WEIGHT` / `HYBRID_BM25_WEIGHT`). Tickets missing a must-match term (all-caps acronym or quoted phrase) are heavily penalised.
4. **Critical terms:** if the query mentions a configured sensitive term (e.g. PII/SSN), tickets that don't mention it are down-weighted.
5. **Feedback:** stored votes nudge scores by ±0.2, scaled by how similar the current query is to the query the vote was cast on.
6. **Auto-Assign:** sums match percentages per resolver across the visible results and returns the top 3 (cut-off at 15% of the leader's score).

All tunables live in [`backend/config.py`](backend/config.py).

## Project layout

```
backend/
  main.py                  FastAPI server (API + serves the frontend)
  build_index.py           Builds the FAISS index + metadata from the Excel file
  generate_sample_data.py  Generates the synthetic demo dataset
  config.py                Column names, model choice, weights, paths
  keyword_search.py        BM25 index + must-match term extraction
  llm_service.py           Azure OpenAI / Ollama clients for query rewrite & rationale
  feedback_store.py        Persists feedback and computes score adjustments
  data/tickets.xlsx        Synthetic sample data
frontend/
  index.html, style.css, app.js
```
