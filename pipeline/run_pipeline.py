"""
End-to-end pipeline runner: ingestion -> cleaning/dedup -> scoring -> newsletter.

Usage:
    python -m pipeline.run_pipeline --window-days 7 --top-n 5

Writes to data/:
    raw_items.json          (everything ingestion returned, before cleaning)
    deduped_scored.csv       (final scored, de-duplicated, ranked table)
    deduped_scored.json
    newsletter_structure.json
    newsletter.md
"""

from __future__ import annotations

import argparse
import json
import os

import pandas as pd

from pipeline import ingest, dedupe, credibility, relevance, newsletter

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")


def run(window_days: int = 7, top_n: int = 5, use_llm_polish: bool = False,
        min_relevance: float = relevance.RELEVANCE_THRESHOLD) -> dict:
    os.makedirs(DATA_DIR, exist_ok=True)

    # 1. INGESTION
    print("[1/4] Ingesting...")
    raw_items = ingest.fetch_all(window_days=window_days)
    with open(os.path.join(DATA_DIR, "raw_items.json"), "w") as f:
        json.dump(raw_items, f, indent=2)
    print(f"      {len(raw_items)} raw items fetched")

    # 2. CLEANING / DE-DUPLICATION
    print("[2/4] De-duplicating...")
    deduped = dedupe.deduplicate(raw_items, credibility.credibility_rank)
    print(f"      {len(deduped)} unique deal clusters after de-dup "
          f"(removed {len(raw_items) - len(deduped)} duplicates/near-duplicates)")

    # 3. SCORING (relevance + credibility)
    print("[3/4] Scoring relevance & credibility...")
    with_credibility = [credibility.score_item(it) for it in deduped]
    scored = relevance.filter_and_rank(with_credibility, threshold=min_relevance)
    print(f"      {len(scored)} items retained after relevance filtering "
          f"(threshold={min_relevance})")

    df = pd.DataFrame(scored)
    df.to_csv(os.path.join(DATA_DIR, "deduped_scored.csv"), index=False)
    with open(os.path.join(DATA_DIR, "deduped_scored.json"), "w") as f:
        json.dump(scored, f, indent=2)

    # 4. NEWSLETTER
    print("[4/4] Building newsletter...")
    structure = newsletter.build_structure(scored, top_n=top_n)
    if use_llm_polish:
        structure = newsletter.polish_with_llm(structure)
    md = newsletter.render_markdown(structure)

    with open(os.path.join(DATA_DIR, "newsletter_structure.json"), "w") as f:
        json.dump(structure, f, indent=2)
    with open(os.path.join(DATA_DIR, "newsletter.md"), "w") as f:
        f.write(md)

    print("Done. Outputs written to data/")
    return {"raw": raw_items, "scored": scored, "structure": structure, "markdown": md}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--window-days", type=int, default=7)
    parser.add_argument("--top-n", type=int, default=5)
    parser.add_argument("--min-relevance", type=float, default=relevance.RELEVANCE_THRESHOLD)
    parser.add_argument("--llm-polish", action="store_true")
    args = parser.parse_args()
    run(window_days=args.window_days, top_n=args.top_n,
        use_llm_polish=args.llm_polish, min_relevance=args.min_relevance)
