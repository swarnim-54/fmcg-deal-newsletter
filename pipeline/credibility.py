"""
Credibility layer
------------------
Deliberately simple and TRANSPARENT rather than a trained model: for a
business-facing newsletter, "why do you trust this source" needs a one-line
answer, not a black-box score. Approach is a tiered publisher list plus two
cheap heuristics:

Tier 3 (score 1.0) - Tier-1 wire services & major financial press. These
  fact-check and rarely retract. Examples: Reuters, Bloomberg, Financial
  Times, Wall Street Journal, Associated Press.
Tier 2 (score 0.75) - Reputable trade / business press with sector focus.
  Examples: Food Dive, FoodBev Media, Just Food, CNBC, Forbes, PitchBook,
  Fortune, Business Standard, Economic Times, Mint.
Tier 1 (score 0.5) - General news outlets / regional press not specialized
  in deals but generally reliable.
Tier 0 (score 0.25) - Unrecognized publisher (blogs, PR aggregators,
  content farms). Not excluded outright (small/regional deals often break
  there first) but flagged and down-weighted, and never allowed alone to
  push a story to the newsletter's top section (see relevance.py).

Heuristics layered on top of the tier:
  + Corroboration boost: an item independently reported by multiple outlets
    (see dedupe.py's corroboration_count) gets a small credibility boost,
    capped, since independent corroboration is itself a trust signal.
  + Press-release penalty: items whose source or URL pattern looks like a
    company's own PR/IR page (e.g. "prnewswire", "businesswire", "*/investors/")
    are flagged `is_press_release=True`. Not penalized in score (press
    releases are accurate about deal terms) but labeled in the newsletter so
    a reader knows it's the company's own framing, not independent reporting.

This is an assumption-transparent heuristic, not a certification of factual
accuracy -- documented explicitly in the README's "Assumptions & Limitations".
"""

from __future__ import annotations

import re
from typing import Dict

TIER_3 = {
    "reuters", "bloomberg", "financial times", "the wall street journal",
    "wsj", "associated press", "ap news",
}

TIER_2 = {
    "food dive", "foodbev media", "foodbev", "just food", "cnbc", "forbes",
    "pitchbook", "fortune", "business standard", "the economic times",
    "economic times", "mint", "food navigator", "fooddive", "food business news",
    "supermarket news", "food dive.", "grocery dive", "beveragedaily",
    "just-food", "the drum", "marketing week", "campaign", "axios",
    "tech crunch", "techcrunch", "crunchbase news",
}

# Regional / general reliable press (tier 1 default bucket) -- anything not
# matched above but not matching junk patterns falls here.
JUNK_URL_PATTERNS = [
    r"blogspot\.com", r"medium\.com/@", r"substack\.com", r"wordpress\.com",
]

PRESS_RELEASE_PATTERNS = [
    r"prnewswire\.com", r"businesswire\.com", r"globenewswire\.com",
    r"/press-release", r"/investors/", r"/newsroom/",
]

SCORE_BY_TIER = {3: 1.0, 2: 0.75, 1: 0.5, 0: 0.25}


def _tier_for_source(source_name: str) -> int:
    s = source_name.strip().lower()
    if s in TIER_3:
        return 3
    if s in TIER_2:
        return 2
    return 1  # default: treat unrecognized-but-plausible outlets as tier 1


def is_press_release(url: str) -> bool:
    return any(re.search(p, url, re.I) for p in PRESS_RELEASE_PATTERNS)


def is_junk_domain(url: str) -> bool:
    return any(re.search(p, url, re.I) for p in JUNK_URL_PATTERNS)


def score_item(item: Dict) -> Dict:
    """Attach credibility fields to an item in place-safe fashion (returns a
    new dict). Fields added: credibility_tier, credibility_score,
    is_press_release, credibility_label."""
    source = item.get("source_name", "Unknown")
    url = item.get("url", "")

    tier = 0 if is_junk_domain(url) else _tier_for_source(source)
    score = SCORE_BY_TIER[tier]

    corroboration = item.get("corroboration_count", 1)
    if corroboration >= 4:
        score = min(1.0, score + 0.15)
    elif corroboration >= 2:
        score = min(1.0, score + 0.08)

    label = {3: "High (wire/major financial press)",
              2: "Medium-High (trade/business press)",
              1: "Medium (general press, unverified specialization)",
              0: "Low (unrecognized source)"}[tier]

    out = dict(item)
    out["credibility_tier"] = tier
    out["credibility_score"] = round(score, 2)
    out["credibility_label"] = label
    out["is_press_release"] = is_press_release(url)
    return out


def credibility_rank(source_name: str) -> int:
    """Used by dedupe.py to pick the best representative of a cluster."""
    return _tier_for_source(source_name)
