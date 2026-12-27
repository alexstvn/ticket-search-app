"""
Central place for settings you may need to tweak.
If your real spreadsheet's column names differ slightly from what's below,
just update the values here -- nothing else needs to change.
"""

from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
INDEX_DIR = DATA_DIR / "index"

RAW_EXCEL_PATH = DATA_DIR / "tickets.xlsx"       # synthetic sample; see generate_sample_data.py
FAISS_INDEX_PATH = INDEX_DIR / "tickets.faiss"
METADATA_PATH = INDEX_DIR / "tickets_meta.parquet"
EMBED_INFO_PATH = INDEX_DIR / "embed_info.json"

# ---------------------------------------------------------------------------
# Column names (must match your Excel headers exactly)
# ---------------------------------------------------------------------------
COL_NUMBER = "Number"
COL_REFERENCE = "Reference"
COL_PRIORITY = "Priority"
COL_UPDATED = "Updated"
COL_CREATED = "Created"
COL_ASSIGNMENT_GROUP = "Assignment group"
COL_STATE = "State"
COL_DESCRIPTION = "Description"
COL_SHORT_DESCRIPTION = "Short description"
COL_ASSIGNED = "Assigned to"
COL_CLOSE_NOTES = "Close notes"
COL_RESOLVED = "Resolved"
COL_RESPONSE_DATE = "Response Date"
COL_COMMENTS_WORK_NOTES = "Comments and Work notes"

# Columns whose text gets concatenated and embedded for semantic search.
# This is what the model "reads" to judge similarity.
SEARCH_TEXT_COLUMNS = [COL_SHORT_DESCRIPTION, COL_DESCRIPTION, COL_COMMENTS_WORK_NOTES]

# Columns shown in the "Resolution" section of the ticket detail panel.
RESOLUTION_COLUMNS = [COL_CLOSE_NOTES, COL_COMMENTS_WORK_NOTES]

# ---------------------------------------------------------------------------
# Embedding model
# ---------------------------------------------------------------------------
# all-MiniLM-L6-v2: fast + small (384-dim), great default for large datasets on CPU.
# For higher-quality retrieval at the cost of speed, try "BAAI/bge-small-en-v1.5"
# or "all-mpnet-base-v2" (768-dim).
EMBED_MODEL_NAME = "all-MiniLM-L6-v2"
EMBED_BATCH_SIZE = 128

# ---------------------------------------------------------------------------
# Search behavior
# ---------------------------------------------------------------------------
DEFAULT_TOP_K = 5
# We over-fetch from FAISS then apply any filters (date/priority/group), so
# ask for more candidates than we'll ultimately show.
CANDIDATE_MULTIPLIER = 8

# Regex-ish prefixes ServiceNow-style ticket numbers commonly use.
# Tweak/add to match whatever your organization actually uses.
TICKET_PREFIXES = ["INC", "REQ", "RITM", "CHG", "PRB", "CS", "CASE", "TASK"]

# ---------------------------------------------------------------------------
# LLM (Azure OpenAI) - query rewriting / enhancement
# Set these via environment variables or a .env file.
# The app falls back to pure vector search if any value is missing.
#
# How to get these values:
#   1. Go to portal.azure.com -> your Azure OpenAI resource -> Keys and Endpoint
#   2. Copy "Endpoint" -> AZURE_OPENAI_ENDPOINT
#   3. Copy "Key 1"    -> AZURE_OPENAI_API_KEY
#   4. Go to Azure OpenAI Studio -> Deployments -> copy your deployment name
# ---------------------------------------------------------------------------
import os as _os

AZURE_OPENAI_ENDPOINT   = _os.getenv("AZURE_OPENAI_ENDPOINT", "")
AZURE_OPENAI_API_KEY    = _os.getenv("AZURE_OPENAI_API_KEY", "")
AZURE_OPENAI_DEPLOYMENT = _os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")
AZURE_OPENAI_API_VERSION = _os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01")
AZURE_OPENAI_TIMEOUT    = 30  # seconds; falls back to original query if exceeded

# ---------------------------------------------------------------------------
# LLM (Ollama) - local AI model for query rewriting / enhancement
# Ollama must be running locally (https://ollama.com) with a model pulled.
# Default assumes Ollama is running on localhost with llama3.2.
#
# How to set up:
#   1. Install Ollama from https://ollama.com
#   2. Run: ollama pull llama3.2  (or another model of your choice)
#   3. Ollama starts automatically; no API key needed
# ---------------------------------------------------------------------------
OLLAMA_BASE_URL = _os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL    = _os.getenv("OLLAMA_MODEL", "llama3.2")
OLLAMA_TIMEOUT  = 60  # seconds; local models can be slower

# ---------------------------------------------------------------------------
# Critical-term score penalty  (vector mode)
# If the query mentions any of these terms but a candidate ticket does not,
# that ticket's score is multiplied by CRITICAL_TERM_PENALTY before ranking.
# ---------------------------------------------------------------------------
CRITICAL_TERM_PATTERNS = [
    r"\bPII\b",
    r"\bSSN\b",
    r"\bsocial\s+security\b",
]
CRITICAL_TERM_PENALTY = 0.50  # halve the score if the critical term is absent

# ---------------------------------------------------------------------------
# Hybrid search (Smart Search mode)
# Combines BM25 keyword scoring with FAISS semantic scoring — no LLM needed.
# Mandatory terms (all-caps acronyms, quoted phrases) extracted from the query
# MUST appear in the ticket text; missing ones apply HYBRID_MANDATORY_PENALTY.
# ---------------------------------------------------------------------------
# How much weight to give each signal when merging scores (must sum to 1.0).
HYBRID_SEMANTIC_WEIGHT = 0.45   # FAISS cosine similarity
HYBRID_BM25_WEIGHT = 0.55       # BM25 keyword relevance

# Score multiplier applied when a mandatory term is absent from a ticket.
# 0.05 = effectively filtered out; raise toward 1.0 to soften the penalty.
HYBRID_MANDATORY_PENALTY = 0.05
