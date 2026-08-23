"""
Persists user feedback (helpful / not relevant) and applies it as score
adjustments to future searches.

Storage: DATA_DIR/feedback.json
  {
    "INC001234": [
      {"query": "...", "embedding": [...384 floats...], "delta": 0.20},
      ...
    ],
    ...
  }

Score adjustment is proportional to cosine similarity between the stored
feedback query embedding and the current search embedding, so:
  - Exact same query  = full delta applied
  - Similar query     = partial delta applied
  - Unrelated query   = no effect
"""

import json

import numpy as np

import config

FEEDBACK_PATH = config.DATA_DIR / "feedback.json"

DELTA_POSITIVE = 0.20
DELTA_NEGATIVE = -0.20
MIN_SIMILARITY = 0.50  # ignore feedback for queries less similar than this


def _load() -> dict:
    if not FEEDBACK_PATH.exists():
        return {}
    with open(FEEDBACK_PATH, encoding="utf-8") as f:
        return json.load(f)


def _save(data: dict) -> None:
    FEEDBACK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(FEEDBACK_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f)


def record(ticket_number: str, query: str, query_embedding: list, is_positive: bool) -> None:
    data = _load()
    data.setdefault(ticket_number, []).append({
        "query": query,
        "embedding": query_embedding,
        "delta": DELTA_POSITIVE if is_positive else DELTA_NEGATIVE,
    })
    _save(data)


def undo_last(ticket_number: str, query: str) -> bool:
    """Remove the most recent feedback entry for this ticket+query. Returns True if found."""
    data = _load()
    entries = data.get(ticket_number, [])
    for i in range(len(entries) - 1, -1, -1):
        if entries[i]["query"] == query:
            entries.pop(i)
            data[ticket_number] = entries
            _save(data)
            return True
    return False


def score_adjustments(ticket_numbers: list, q_vec: np.ndarray) -> dict:
    """
    Returns {ticket_number: cumulative_delta} for tickets with relevant stored feedback.
    q_vec must be a 1-D normalized numpy array (shape: (384,)).
    """
    data = _load()
    if not data:
        return {}

    q_norm = q_vec / (np.linalg.norm(q_vec) + 1e-10)
    result = {}

    for ticket_number in ticket_numbers:
        if ticket_number not in data:
            continue
        total = 0.0
        for entry in data[ticket_number]:
            fb = np.array(entry["embedding"], dtype="float32")
            fb_norm = fb / (np.linalg.norm(fb) + 1e-10)
            sim = float(np.dot(q_norm, fb_norm))
            if sim >= MIN_SIMILARITY:
                total += entry["delta"] * sim
        if total != 0.0:
            result[ticket_number] = total

    return result
