"""
Run this ONCE (and again any time your Excel file changes) to turn the raw
200k-row spreadsheet into:
  1. a FAISS vector index for semantic search, and
  2. a parquet file with the row metadata the API needs to display results.

Usage:
    python build_index.py
    python build_index.py --input /path/to/your_export.xlsx
"""

import argparse
import json
import sys

import faiss
import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer
from tqdm import tqdm

import config


def load_excel(path) -> pd.DataFrame:
    print(f"Reading {path} ...")
    df = pd.read_excel(path, dtype=str)  # read everything as text; we format later
    print(f"Loaded {len(df):,} rows.")

    missing = [c for c in [config.COL_NUMBER, *config.SEARCH_TEXT_COLUMNS] if c not in df.columns]
    if missing:
        print(f"ERROR: these expected columns are missing from the file: {missing}")
        print(f"Columns found: {list(df.columns)}")
        sys.exit(1)
    return df


def build_search_text(df: pd.DataFrame) -> pd.Series:
    """Concatenate the relevant text columns into one string per row for embedding."""
    parts = []
    for col in config.SEARCH_TEXT_COLUMNS:
        parts.append(df[col].fillna("").astype(str))
    combined = parts[0]
    for p in parts[1:]:
        combined = combined + ". " + p
    # collapse whitespace, drop rows that end up empty
    combined = combined.str.replace(r"\s+", " ", regex=True).str.strip()
    return combined


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(config.RAW_EXCEL_PATH),
                         help="Path to the source Excel file")
    parser.add_argument("--model", default=config.EMBED_MODEL_NAME,
                         help="sentence-transformers model name")
    args = parser.parse_args()

    config.INDEX_DIR.mkdir(parents=True, exist_ok=True)

    df = load_excel(args.input)

    print("Building combined search text for each ticket...")
    df["_search_text"] = build_search_text(df)

    # Keep rows that actually have some text to search on
    before = len(df)
    df = df[df["_search_text"].str.len() > 0].reset_index(drop=True)
    print(f"Dropped {before - len(df):,} rows with no usable text. {len(df):,} remain.")

    print(f"Loading embedding model '{args.model}' (first run downloads it, ~90MB)...")
    model = SentenceTransformer(args.model)

    print("Encoding tickets into vectors (this is the slow part, runs once)...")
    texts = df["_search_text"].tolist()
    embeddings = model.encode(
        texts,
        batch_size=config.EMBED_BATCH_SIZE,
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True,  # so we can use inner product = cosine similarity
    ).astype("float32")

    dim = embeddings.shape[1]
    print(f"Embeddings shape: {embeddings.shape}")

    print("Building FAISS index...")
    index = faiss.IndexFlatIP(dim)  # exact cosine search via normalized inner product
    index.add(embeddings)
    faiss.write_index(index, str(config.FAISS_INDEX_PATH))
    print(f"Saved FAISS index -> {config.FAISS_INDEX_PATH}")

    # Save metadata (everything except the giant search text blob, which we
    # don't need again after embedding) for fast lookups by row position.
    meta_cols = [c for c in df.columns if c != "_search_text"]
    df[meta_cols].to_parquet(config.METADATA_PATH, index=True)
    print(f"Saved metadata -> {config.METADATA_PATH}")

    with open(config.EMBED_INFO_PATH, "w") as f:
        json.dump({"model_name": args.model, "dim": dim, "num_rows": len(df)}, f)
    print(f"Saved embed info -> {config.EMBED_INFO_PATH}")

    print("\nDone! You can now start the API with: uvicorn main:app --reload")


if __name__ == "__main__":
    main()
