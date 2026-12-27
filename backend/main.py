import re
from datetime import datetime
from typing import List, Optional

import faiss
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer

import config
import feedback_store
import keyword_search
import llm_service

app = FastAPI(title="Ticket Resolution Search API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Load everything once at startup
# ---------------------------------------------------------------------------
_state = {}


@app.on_event("startup")
def load_resources():
    if not config.FAISS_INDEX_PATH.exists() or not config.METADATA_PATH.exists():
        raise RuntimeError(
            "Index files not found. Run `python build_index.py` first "
            "(see README.md)."
        )
    print("Loading FAISS index...")
    _state["index"] = faiss.read_index(str(config.FAISS_INDEX_PATH))

    print("Loading metadata...")
    df = pd.read_parquet(config.METADATA_PATH)
    _state["df"] = df

    print(f"Loading embedding model '{config.EMBED_MODEL_NAME}'...")
    _state["model"] = SentenceTransformer(config.EMBED_MODEL_NAME)

    # Precompute a case-insensitive lookup: token -> list of row positions,
    # for fast exact/contains matching on Number / Reference.
    _state["number_upper"] = df[config.COL_NUMBER].fillna("").astype(str).str.upper()
    ref_col = df[config.COL_REFERENCE].fillna("").astype(str).str.upper() \
        if config.COL_REFERENCE in df.columns else pd.Series([""] * len(df))
    _state["reference_upper"] = ref_col

    print("Building BM25 keyword index (this may take ~10-30 s for large datasets)...")
    bm25, tokenized_corpus = keyword_search.build_bm25_index(df)
    _state["bm25"] = bm25
    _state["tokenized_corpus"] = tokenized_corpus

    print(f"Ready. {len(df):,} tickets loaded.")


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------
class SearchFilters(BaseModel):
    priority: Optional[List[str]] = None
    assignment_group: Optional[List[str]] = None
    state: Optional[List[str]] = None
    date_field: Optional[str] = None       # "Created" or "Resolved"
    date_from: Optional[str] = None        # "YYYY-MM-DD"
    date_to: Optional[str] = None          # "YYYY-MM-DD"


class SearchRequest(BaseModel):
    query: str
    top_k: int = config.DEFAULT_TOP_K
    filters: Optional[SearchFilters] = None
    search_mode: str = "vector"  # "vector" | "hybrid" | "llm"


class FeedbackRequest(BaseModel):
    ticket_number: str
    query: str
    is_positive: bool


class UndoFeedbackRequest(BaseModel):
    ticket_number: str
    query: str


class RationaleRequest(BaseModel):
    query: str
    provider: str = "azure"  # "azure" | "ollama"


class TicketScore(BaseModel):
    number: str
    match_pct: float


class AutoAssignRequest(BaseModel):
    query: str
    tickets: List[TicketScore]


# ---------------------------------------------------------------------------
# Ticket-number detection
# ---------------------------------------------------------------------------
_prefix_pattern = re.compile(
    r"\b(" + "|".join(config.TICKET_PREFIXES) + r")[-_]?\d{3,}\b", re.IGNORECASE
)
_bare_number_pattern = re.compile(r"\b\d{5,}\b")



def extract_ticket_tokens(query: str) -> List[str]:
    """Pull out anything in the query that looks like a ticket number."""
    tokens = [m.group(0).upper().replace("_", "").replace("-", "")
              for m in _prefix_pattern.finditer(query)]
    # Only fall back to bare numbers if the user actually signaled intent
    # (e.g. "ticket 123456", "#123456") to avoid hijacking normal searches
    # that happen to contain a number.
    if re.search(r"\b(ticket|number|no\.?|#)\b", query, re.IGNORECASE):
        tokens += [m.group(0) for m in _bare_number_pattern.finditer(query)]
    return list(dict.fromkeys(tokens))  # de-dupe, keep order


def lookup_by_ticket_tokens(tokens: List[str]) -> pd.DataFrame:
    df = _state["df"]
    number_upper = _state["number_upper"]
    reference_upper = _state["reference_upper"]
    mask = pd.Series(False, index=df.index)
    for tok in tokens:
        mask = mask | number_upper.str.contains(re.escape(tok), na=False) \
                     | reference_upper.str.contains(re.escape(tok), na=False)
    return df[mask]


# ---------------------------------------------------------------------------
# Filtering
# ---------------------------------------------------------------------------
def apply_filters(df: pd.DataFrame, filters: Optional[SearchFilters]) -> pd.DataFrame:
    if filters is None:
        return df
    out = df
    if filters.priority:
        out = out[out[config.COL_PRIORITY].isin(filters.priority)]
    if filters.assignment_group:
        out = out[out[config.COL_ASSIGNMENT_GROUP].isin(filters.assignment_group)]
    if filters.state:
        out = out[out[config.COL_STATE].isin(filters.state)]
    if filters.date_field and (filters.date_from or filters.date_to):
        col = config.COL_CREATED if filters.date_field.lower() == "created" else config.COL_RESOLVED
        dates = pd.to_datetime(out[col], errors="coerce")
        if filters.date_from:
            out = out[dates >= pd.to_datetime(filters.date_from)]
            dates = pd.to_datetime(out[col], errors="coerce")
        if filters.date_to:
            out = out[dates <= pd.to_datetime(filters.date_to)]
    return out


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def snippet(text: Optional[str], length: int = 220) -> str:
    if not text or pd.isna(text):
        return ""
    text = str(text).strip()
    return text if len(text) <= length else text[: length].rsplit(" ", 1)[0] + "..."


def safe_get(row: pd.Series, col: str, default: str = "") -> str:
    val = row.get(col, default)
    return default if pd.isna(val) else val



def row_to_card(row: pd.Series, match_pct: Optional[float] = None) -> dict:
    resolution_text = ""
    for col in config.RESOLUTION_COLUMNS:
        if col in row and pd.notna(row[col]) and str(row[col]).strip():
            resolution_text = str(row[col]).strip()
            break
    return {
        "number": str(row.get(config.COL_NUMBER, "") or "").strip(),
        "short_description": safe_get(row, config.COL_SHORT_DESCRIPTION),
        "description_snippet": snippet(row.get(config.COL_DESCRIPTION, "")),
        "resolution_snippet": snippet(resolution_text),
        "priority": safe_get(row, config.COL_PRIORITY),
        "state": safe_get(row, config.COL_STATE),
        "assignment_group": safe_get(row, config.COL_ASSIGNMENT_GROUP),
        "created": safe_get(row, config.COL_CREATED),
        "resolved": safe_get(row, config.COL_RESOLVED),
        "match_pct": match_pct,
    }


def row_to_detail(row: pd.Series, match_pct: Optional[float] = None) -> dict:
    resolution_text = ""
    for col in config.RESOLUTION_COLUMNS:
        if col in row and pd.notna(row[col]) and str(row[col]).strip():
            resolution_text = str(row[col]).strip()
            break
    return {
        "number": str(row.get(config.COL_NUMBER, "") or "").strip(),
        "reference": safe_get(row, config.COL_REFERENCE),
        "short_description": safe_get(row, config.COL_SHORT_DESCRIPTION),
        "description": safe_get(row, config.COL_DESCRIPTION),
        "resolution": resolution_text,
        "comments_and_work_notes": safe_get(row, config.COL_COMMENTS_WORK_NOTES),
        "priority": safe_get(row, config.COL_PRIORITY),
        "state": safe_get(row, config.COL_STATE),
        "assignment_group": safe_get(row, config.COL_ASSIGNMENT_GROUP),
        "assigned": safe_get(row, config.COL_ASSIGNED),
        "created": safe_get(row, config.COL_CREATED),
        "updated": safe_get(row, config.COL_UPDATED),
        "resolved": safe_get(row, config.COL_RESOLVED),
        "response_date": safe_get(row, config.COL_RESPONSE_DATE),
        "match_pct": match_pct,
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health():
    df = _state.get("df")
    return {"status": "ok", "tickets_loaded": 0 if df is None else len(df)}


@app.get("/api/ai-status")
def ai_status():
    """Reports which AI providers are configured and reachable."""
    return {
        "azure": llm_service.azure_configured(),
        "ollama": llm_service.ollama_configured(),
        "ollama_model": config.OLLAMA_MODEL,
        "azure_deployment": config.AZURE_OPENAI_DEPLOYMENT,
    }


@app.get("/api/filters")
def get_filters():
    df = _state["df"]

    def uniq(col):
        if col not in df.columns:
            return []
        vals = df[col].dropna().astype(str).str.strip()
        vals = vals[vals != ""]
        return sorted(vals.unique().tolist())

    return {
        "priorities": uniq(config.COL_PRIORITY),
        "assignment_groups": uniq(config.COL_ASSIGNMENT_GROUP),
        "states": uniq(config.COL_STATE),
    }


@app.post("/api/search")
def search(req: SearchRequest):
    query = req.query.strip()
    if not query:
        raise HTTPException(400, "Query cannot be empty.")

    top_k = max(1, min(req.top_k, 50))

    # 1) Direct ticket-number lookup — bypasses all scoring
    tokens = extract_ticket_tokens(query)
    if tokens:
        matches = lookup_by_ticket_tokens(tokens)
        matches = apply_filters(matches, req.filters)
        if len(matches) > 0:
            cards = [row_to_card(r, match_pct=100.0) for _, r in matches.head(top_k).iterrows()]
            return {"mode": "ticket_lookup", "matched_on": tokens, "results": cards}

    model: SentenceTransformer = _state["model"]
    index = _state["index"]
    df = _state["df"]

    # 2) Optionally rewrite the query via an LLM (llm / llm_ollama modes)
    search_query = query
    llm_query = None
    if req.search_mode in ("llm", "llm_ollama"):
        provider = "ollama" if req.search_mode == "llm_ollama" else "azure"
        rewritten = llm_service.rewrite_query(query, provider=provider)
        if rewritten and rewritten.lower() != query.lower():
            llm_query = rewritten
            search_query = rewritten

    # 3a) HYBRID mode — BM25 keyword + FAISS semantic, no LLM needed
    if req.search_mode == "hybrid":
        candidates, response_mode = _hybrid_search(query, top_k, req.filters, model, index, df)
    else:
        # 3b) VECTOR / LLM mode — pure FAISS semantic search
        if req.search_mode == "llm":
            mode_label = "llm_enhanced_azure"
        elif req.search_mode == "llm_ollama":
            mode_label = "llm_enhanced_ollama"
        else:
            mode_label = "semantic"
        candidates, response_mode = _semantic_search(
            search_query, query, top_k, req.filters, model, index, df,
            mode_label=mode_label,
        )

    cards = [
        row_to_card(row, match_pct=round(float(row["_score"]) * 100, 1))
        for _, row in candidates.iterrows()
    ]
    response: dict = {"mode": response_mode, "results": cards}
    if llm_query:
        response["llm_query"] = llm_query
    return response


def _semantic_search(
    search_query: str,
    raw_query: str,
    top_k: int,
    filters,
    model,
    index,
    df: pd.DataFrame,
    mode_label: str,
):
    """Pure FAISS semantic search with feedback adjustments and critical-term penalty."""
    q_vec = model.encode([search_query], normalize_embeddings=True, convert_to_numpy=True).astype("float32")

    fetch_n = min(top_k * config.CANDIDATE_MULTIPLIER, index.ntotal)
    scores, idxs = index.search(q_vec, fetch_n)
    scores, idxs = scores[0], idxs[0]

    valid = idxs >= 0
    idxs, scores = idxs[valid], scores[valid]

    candidates = df.iloc[idxs].copy()
    candidates["_score"] = scores
    candidates = apply_filters(candidates, filters)

    # Feedback adjustments
    ticket_nums = candidates[config.COL_NUMBER].fillna("").astype(str).str.strip().tolist()
    adjustments = feedback_store.score_adjustments(ticket_nums, q_vec[0])
    if adjustments:
        candidates["_score"] = candidates.apply(
            lambda r: float(np.clip(
                r["_score"] + adjustments.get(str(r.get(config.COL_NUMBER, "") or "").strip(), 0.0),
                0.0, 1.0,
            )),
            axis=1,
        )

    # Critical-term penalty (pre-configured patterns in config.CRITICAL_TERM_PATTERNS)
    crit_in_query = [
        p for p in config.CRITICAL_TERM_PATTERNS
        if re.search(p, raw_query, re.IGNORECASE) or re.search(p, search_query, re.IGNORECASE)
    ]
    if crit_in_query:
        def _crit_penalty(row):
            ticket_text = " ".join([safe_get(row, config.COL_SHORT_DESCRIPTION), safe_get(row, config.COL_DESCRIPTION)])
            if any(re.search(p, ticket_text, re.IGNORECASE) for p in crit_in_query):
                return row["_score"]
            return row["_score"] * config.CRITICAL_TERM_PENALTY
        candidates["_score"] = candidates.apply(_crit_penalty, axis=1)

    return candidates.sort_values("_score", ascending=False).head(top_k), mode_label


def _hybrid_search(query: str, top_k: int, filters, model, index, df: pd.DataFrame):
    """
    Combines BM25 keyword scoring with FAISS semantic scoring using linear
    interpolation of min-max normalised scores.

    Mandatory terms (all-caps acronyms, quoted phrases) extracted from the
    query MUST appear in a ticket's text.  Missing ones multiply the score by
    HYBRID_MANDATORY_PENALTY (~0.05), effectively pushing them out of results.
    """
    bm25 = _state.get("bm25")
    fetch_n = min(top_k * config.CANDIDATE_MULTIPLIER, index.ntotal)

    # --- Semantic candidates ---
    q_vec = model.encode([query], normalize_embeddings=True, convert_to_numpy=True).astype("float32")
    sem_scores_raw, sem_idxs = index.search(q_vec, fetch_n)
    sem_scores_raw, sem_idxs = sem_scores_raw[0], sem_idxs[0]
    valid = sem_idxs >= 0
    sem_idxs, sem_scores_raw = sem_idxs[valid], sem_scores_raw[valid]
    sem_map = dict(zip(sem_idxs.tolist(), sem_scores_raw.tolist()))

    # --- BM25 candidates ---
    bm25_results = keyword_search.bm25_search(query, bm25, top_n=fetch_n) if bm25 else []
    bm25_map = {idx: score for idx, score in bm25_results}

    # --- Union of candidate indices ---
    all_idxs = list(dict.fromkeys(list(sem_map.keys()) + list(bm25_map.keys())))

    # --- Normalise each signal to [0, 1] ---
    def _norm(values):
        arr = np.array(values, dtype=float)
        mn, mx = arr.min(), arr.max()
        return arr / mx if mx > 0 else arr  # keep relative scale; just cap at 1

    sem_vals = [sem_map.get(i, 0.0) for i in all_idxs]
    bm25_vals = [bm25_map.get(i, 0.0) for i in all_idxs]

    sem_norm = _norm(sem_vals)
    bm25_norm = _norm(bm25_vals)

    hybrid_scores = (
        config.HYBRID_SEMANTIC_WEIGHT * sem_norm
        + config.HYBRID_BM25_WEIGHT * bm25_norm
    )

    # --- Build candidate DataFrame ---
    candidates = df.iloc[all_idxs].copy()
    candidates["_score"] = hybrid_scores

    # --- Apply filters ---
    candidates = apply_filters(candidates, filters)

    # --- Mandatory term penalty ---
    mandatory = keyword_search.extract_mandatory_terms(query)
    if mandatory:
        def _mandatory_penalty(row):
            if keyword_search.ticket_contains_terms(row, mandatory):
                return row["_score"]
            return row["_score"] * config.HYBRID_MANDATORY_PENALTY
        candidates["_score"] = candidates.apply(_mandatory_penalty, axis=1)

    # --- Feedback adjustments ---
    ticket_nums = candidates[config.COL_NUMBER].fillna("").astype(str).str.strip().tolist()
    adjustments = feedback_store.score_adjustments(ticket_nums, q_vec[0])
    if adjustments:
        candidates["_score"] = candidates.apply(
            lambda r: float(np.clip(
                r["_score"] + adjustments.get(str(r.get(config.COL_NUMBER, "") or "").strip(), 0.0),
                0.0, 1.0,
            )),
            axis=1,
        )

    return candidates.sort_values("_score", ascending=False).head(top_k), "hybrid"


@app.post("/api/feedback")
def record_feedback(req: FeedbackRequest):
    model: SentenceTransformer = _state["model"]
    q_vec = model.encode([req.query], normalize_embeddings=True, convert_to_numpy=True)[0]
    feedback_store.record(
        ticket_number=req.ticket_number.strip(),
        query=req.query,
        query_embedding=q_vec.tolist(),
        is_positive=req.is_positive,
    )
    return {"status": "ok"}


@app.post("/api/feedback/undo")
def undo_feedback(req: UndoFeedbackRequest):
    removed = feedback_store.undo_last(
        ticket_number=req.ticket_number.strip(),
        query=req.query,
    )
    return {"status": "ok", "removed": removed}


@app.post("/api/auto-assign")
def auto_assign(req: AutoAssignRequest):
    df = _state["df"]
    number_upper = _state["number_upper"]
    resolver_map: dict = {}

    for t in req.tickets:
        number = t.number.strip()
        hits = number_upper[number_upper == number.upper()].index
        if len(hits) == 0:
            continue
        row = df.loc[hits[0]]

        # To change logic of who gets assigned: change here
        resolver = safe_get(row, config.COL_ASSIGNED) or None

        if not resolver:
            continue
        if resolver not in resolver_map:
            resolver_map[resolver] = {"total_score": 0.0, "tickets": []}
        resolver_map[resolver]["total_score"] += t.match_pct
        resolver_map[resolver]["tickets"].append({
            "number": number,
            "short_description": safe_get(row, config.COL_SHORT_DESCRIPTION),
            "match_pct": t.match_pct,
        })

    sorted_resolvers = sorted(resolver_map.items(), key=lambda x: x[1]["total_score"], reverse=True)
    if not sorted_resolvers:
        return {"suggestions": []}

    top_score = sorted_resolvers[0][1]["total_score"]
    suggestions = []
    for name, data in sorted_resolvers[:3]:
        if suggestions and data["total_score"] < top_score * 0.15:
            break
        tickets_sorted = sorted(data["tickets"], key=lambda x: x["match_pct"], reverse=True)
        count = len(tickets_sorted)
        suggestions.append({
            "name": name,
            "ticket_count": count,
            "avg_match_pct": round(data["total_score"] / count, 1),
            "tickets": tickets_sorted,
        })

    return {"suggestions": suggestions}


# This is used to double check what keywords the LLM is pulling from the ticket's data.
@app.post("/api/ticket/{number}/rationale")
def get_ticket_rationale(number: str, req: RationaleRequest):
    df = _state["df"]
    match = df[df[config.COL_NUMBER].fillna("").astype(str).str.strip().str.upper() == number.strip().upper()]
    if len(match) == 0:
        return {"rationale": ""}
    row = match.iloc[0]
    rationale = llm_service.get_match_rationale(
        query=req.query,
        ticket_short_desc=safe_get(row, config.COL_SHORT_DESCRIPTION),
        ticket_description=safe_get(row, config.COL_DESCRIPTION),
        work_comments=safe_get(row, config.COL_COMMENTS_WORK_NOTES),
        provider=req.provider,
    )
    return {"rationale": rationale}


@app.get("/api/ticket/{number}")
def get_ticket(number: str):
    df = _state["df"]
    match = df[df[config.COL_NUMBER].fillna("").astype(str).str.strip().str.upper() == number.strip().upper()]
    if len(match) == 0 and config.COL_REFERENCE in df.columns:
        match = df[df[config.COL_NUMBER].fillna("").astype(str).str.strip().str.upper() == number.strip().upper()]
    if len(match) == 0:
        raise HTTPException(404, f"No ticket found matching '{number}'.")
    return row_to_detail(match.iloc[0])


# Serve the frontend (static HTML/CSS/JS) from the same server so there's
# no CORS setup needed when you just open http://localhost:8000
_frontend_dir = config.BASE_DIR.parent / "frontend"
app.mount("/", StaticFiles(directory=str(_frontend_dir), html=True), name="frontend")
