"""
BM25-based keyword search index for hybrid retrieval.

Complements FAISS semantic search by rewarding tickets that contain the
exact terms the user typed — especially domain acronyms (NIGO, SSN, ALIP)
that a semantic model may embed similarly to other concepts.

No LLM required; BM25 is a classical probabilistic ranking algorithm (Okapi BM25).
"""

import re
from typing import List, Tuple

import numpy as np
import pandas as pd
from rank_bm25 import BM25Okapi

import config

# ---------------------------------------------------------------------------
# Stopwords — common English words excluded from BM25 tokenisation.
# Keep this list short; over-removing hurts recall.
# ---------------------------------------------------------------------------
_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "is", "it", "its", "be", "was", "are",
    "were", "has", "have", "had", "do", "does", "did", "not", "no", "so",
    "this", "that", "these", "those", "as", "up", "out", "can", "will",
    "just", "also", "any", "all", "when", "how", "what", "which", "if",
    "my", "we", "our", "they", "their", "i", "me", "him", "her", "us",
    "been", "being", "would", "could", "should", "may", "might", "must",
    "please", "help", "need", "want", "get", "got", "via", "per", "re",
}


def tokenize(text: str) -> List[str]:
    """Lowercase, split on non-alphanumeric, filter stopwords and very short tokens."""
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS]


# ---------------------------------------------------------------------------
# Build index
# ---------------------------------------------------------------------------

def build_bm25_index(df: pd.DataFrame) -> Tuple[BM25Okapi, List[List[str]]]:
    """
    Tokenise SEARCH_TEXT_COLUMNS for every row and return a BM25Okapi instance
    plus the tokenised corpus (needed for IDF lookups later).

    Called once at server startup; 200k rows takes ~5-15 s on a laptop.
    """
    texts = []
    for col in config.SEARCH_TEXT_COLUMNS:
        if col in df.columns:
            col_text = df[col].fillna("").astype(str)
        else:
            col_text = pd.Series([""] * len(df))
        if not texts:
            texts = col_text.tolist()
        else:
            texts = [a + " " + b for a, b in zip(texts, col_text.tolist())]

    tokenized = [tokenize(t) for t in texts]
    bm25 = BM25Okapi(tokenized)
    return bm25, tokenized


# ---------------------------------------------------------------------------
# Mandatory term extraction
# ---------------------------------------------------------------------------

_QUOTED_RE = re.compile(r'"([^"]+)"|\'([^\']+)\'')
_ACRONYM_RE = re.compile(r'\b[A-Z][A-Z0-9]{1,}\b')  # 2+ char all-caps


def extract_mandatory_terms(query: str) -> List[str]:
    """
    Return terms that MUST appear in a matched ticket for it to be considered
    relevant.  No LLM needed — purely rule-based:

    1. All-caps words ≥ 2 chars: NIGO, SSN, ALIP, RITM, INC, etc.
       These are domain acronyms the user typed deliberately.
    2. Quoted phrases: "unsubmitted status" — user explicitly scoped the search.
    """
    terms: List[str] = []

    # Quoted phrases
    for m in _QUOTED_RE.finditer(query):
        phrase = (m.group(1) or m.group(2)).strip()
        if phrase:
            terms.append(phrase.lower())

    # All-caps acronyms (exclude lone letters like "I" or "A")
    for m in _ACRONYM_RE.finditer(query):
        word = m.group(0)
        # Skip if it's a common English uppercase word people often type in caps
        if word.lower() not in _STOPWORDS:
            terms.append(word.lower())

    return list(dict.fromkeys(terms))  # de-dupe, preserve order


def extract_significant_terms(query: str, bm25: BM25Okapi) -> List[str]:
    """
    Return query terms with above-median IDF — these are rare in the corpus
    and therefore discriminative.  Used for soft boosting (not hard filtering).

    Falls back gracefully if the BM25 index isn't available.
    """
    tokens = tokenize(query)
    if not tokens or bm25 is None:
        return tokens

    idfs = []
    for tok in tokens:
        # BM25Okapi stores idf in a dict keyed by token
        idf = bm25.idf.get(tok, 0.0)
        idfs.append((tok, idf))

    if not idfs:
        return tokens

    median_idf = float(np.median([v for _, v in idfs]))
    return [tok for tok, idf in idfs if idf >= median_idf]


# ---------------------------------------------------------------------------
# BM25 retrieval
# ---------------------------------------------------------------------------

def bm25_search(query: str, bm25: BM25Okapi, top_n: int) -> List[Tuple[int, float]]:
    """
    Score all documents against `query` and return the top_n as
    [(doc_index, bm25_score), ...] sorted descending.
    """
    tokens = tokenize(query)
    if not tokens or bm25 is None:
        return []

    scores = bm25.get_scores(tokens)  # numpy array, length = corpus size
    top_idxs = np.argpartition(scores, -min(top_n, len(scores)))[-top_n:]
    top_idxs = top_idxs[np.argsort(scores[top_idxs])[::-1]]
    return [(int(i), float(scores[i])) for i in top_idxs if scores[i] > 0]


# ---------------------------------------------------------------------------
# Mandatory-term check against a single ticket row
# ---------------------------------------------------------------------------

def ticket_contains_terms(row: pd.Series, mandatory_terms: List[str]) -> bool:
    """
    Return True if the ticket text contains ALL mandatory_terms.
    Checks short_description + description + comments/work notes.
    """
    if not mandatory_terms:
        return True

    ticket_text = " ".join([
        str(row.get(config.COL_SHORT_DESCRIPTION, "") or ""),
        str(row.get(config.COL_DESCRIPTION, "") or ""),
        str(row.get(config.COL_COMMENTS_WORK_NOTES, "") or ""),
    ]).lower()

    return all(term in ticket_text for term in mandatory_terms)
