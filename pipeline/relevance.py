"""
Relevance layer
----------------
Goal: keep only items that are (a) about the FMCG sector AND (b) about a
deal (M&A, investment, stake purchase, JV, spin-off/divestiture) -- not
generic FMCG company news (product launches, earnings, marketing campaigns).

Approach: explainable rule-based scoring (no LLM call) so every score can be
justified in one line for a business reviewer:

  relevance_score = 0.55 * sector_score + 0.45 * deal_score

  sector_score (0-1): fraction-based match against an FMCG keyword/company
    lexicon (categories: food & beverage, personal care & home care,
    tobacco, retail-FMCG, plus a curated list of ~90 major FMCG company
    names so "Nestle", "Unilever", "ITC", "Britannia" etc. count strongly
    even if the word "FMCG" never appears in the text).

  deal_score (0-1): presence of deal-type keywords (acquire, acquisition,
    merger, buyout, stake, invests in, funding round, divest, spin-off,
    joint venture, takeover) plus a bonus if a deal size ("$X billion/
    million", "Rs X crore") is detected via regex -- deals with a disclosed
    value are weighted as more newsletter-worthy than vague "in talks" pieces
    (though those are still kept, just ranked lower).

Items below RELEVANCE_THRESHOLD are dropped before the newsletter stage.
Everything else is ranked (relevance_score, desc) so the newsletter can
apply an editorial cutoff ("top N stories") on top of a hard relevance floor.
"""

from __future__ import annotations

import re
from typing import Dict, List

RELEVANCE_THRESHOLD = 0.35

FMCG_SECTOR_TERMS = {
    "fmcg", "consumer packaged goods", "cpg", "consumer goods",
    "food and beverage", "food & beverage", "snacks", "beverage", "beverages",
    "packaged food", "dairy", "confectionery", "cereal", "personal care",
    "home care", "household products", "hygiene", "cosmetics", "beauty brand",
    "tobacco", "grocery", "supermarket", "retail brand",
}

# Curated (non-exhaustive) list of major global + India FMCG players so brand
# name mentions count toward sector relevance even without generic keywords.
FMCG_COMPANIES = {
    "nestle", "unilever", "procter & gamble", "p&g", "pepsico", "coca-cola",
    "coca cola", "mondelez", "mars", "ferrero", "hershey", "kellanova",
    "kellogg", "wk kellogg", "general mills", "kraft heinz", "danone",
    "colgate-palmolive", "colgate", "clorox", "kimberly-clark", "reckitt",
    "henkel", "loreal", "l'oreal", "estee lauder", "beiersdorf",
    "diageo", "heineken", "ab inbev", "anheuser-busch", "molson coors",
    "constellation brands", "keurig dr pepper", "monster beverage",
    "celsius", "conagra", "campbell", "j.m. smucker", "smucker",
    "tyson foods", "hormel", "mccormick", "church & dwight",
    "britannia", "itc", "hindustan unilever", "hul", "godrej consumer",
    "dabur", "marico", "nestle india", "tata consumer", "parle",
    "emami", "patanjali", "adani wilmar", "varun beverages", "haldiram",
    "suntory", "asahi", "kirin", "danone", "fonterra", "arla foods",
    "lactalis", "grupo bimbo", "jbs", "wilmar international",
    "gojo industries", "poppi", "alani nu", "lesserevil", "fmc corp",
    "corteva",
}

DEAL_KEYWORDS = {
    "acquire", "acquires", "acquired", "acquisition", "merger", "merges",
    "buyout", "buys", "to buy", "takeover", "stake", "invests in",
    "investment", "funding round", "raises funding", "divest", "divests",
    "divestiture", "spin-off", "spinoff", "spin off", "joint venture",
    "private equity", "majority stake", "minority stake", "ipo",
    "in talks to", "deal to", "agreed to buy", "definitive agreement",
}

DEAL_SIZE_PATTERN = re.compile(
    r"(\$|USD|Rs\.?|INR|€|£)\s?\d[\d,]*(\.\d+)?\s?(billion|bn|million|mn|crore|lakh)?",
    re.IGNORECASE,
)


def _term_hits(text: str, terms: set) -> int:
    text = text.lower()
    return sum(1 for t in terms if t in text)


def sector_score(text: str) -> float:
    hits = _term_hits(text, FMCG_SECTOR_TERMS) + _term_hits(text, FMCG_COMPANIES) * 1.5
    # Squash to 0-1 with diminishing returns after ~3 strong hits
    return min(1.0, hits / 3.0)


def deal_score(text: str) -> float:
    hits = _term_hits(text, DEAL_KEYWORDS)
    base = min(1.0, hits / 2.0)
    if DEAL_SIZE_PATTERN.search(text):
        base = min(1.0, base + 0.25)
    return base


def extract_deal_size(text: str) -> str:
    m = DEAL_SIZE_PATTERN.search(text)
    return m.group(0) if m else ""


def score_item(item: Dict) -> Dict:
    text = f"{item.get('title', '')} {item.get('summary', '')}"
    s = sector_score(text)
    d = deal_score(text)
    relevance = round(0.55 * s + 0.45 * d, 3)

    out = dict(item)
    out["sector_score"] = round(s, 2)
    out["deal_score"] = round(d, 2)
    out["relevance_score"] = relevance
    out["deal_size_detected"] = extract_deal_size(text)
    out["matched_companies"] = sorted({
        c for c in FMCG_COMPANIES if c in text.lower()
    })
    return out


def filter_and_rank(items: List[Dict], threshold: float = RELEVANCE_THRESHOLD) -> List[Dict]:
    scored = [score_item(it) for it in items]
    kept = [it for it in scored if it["relevance_score"] >= threshold]
    kept.sort(key=lambda it: it["relevance_score"], reverse=True)
    return kept
