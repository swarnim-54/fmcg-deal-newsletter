"""
De-duplication layer
---------------------
News aggregation over multiple queries + multiple publishers produces two
kinds of duplicates:

1. EXACT duplicates - same URL (or same title+publisher) surfaced by more
   than one query.
2. NEAR duplicates - the *same underlying deal* covered by multiple outlets
   with different headlines ("PepsiCo to buy Poppi for $2B" vs "Poppi
   acquired by PepsiCo in $1.95bn 'no artificial ingredients' push"), or the
   same wire story (Reuters/AP) syndicated verbatim across many sites.

Approach (kept deliberately simple / explainable, not a black box):
  Step 1 - Exact dedup on URL.
  Step 2 - Normalize titles (lowercase, strip punctuation, strip publisher
           suffix, strip stopwords) to catch trivial re-phrasings cheaply.
  Step 3 - TF-IDF + cosine similarity over (normalized title + summary) to
           catch semantic near-duplicates that don't share exact tokens.
           Two items above SIMILARITY_THRESHOLD are linked; connected
           components of that link graph become "clusters" = one deal.
  Step 4 - Within each cluster, keep ONE representative item (the most
           credible source, tie-broken by earliest publish time) and record
           the rest as `also_reported_by` so the newsletter can show source
           corroboration -- which doubles as a cheap credibility signal
           (a deal reported by 4 outlets is more trustworthy than one
           reported by a single low-tier blog).

This is intentionally NOT an LLM call: dedup needs to be fast, deterministic,
and cheap to run over hundreds of articles per run.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Dict, List

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Two-tier threshold, because headlines about the same deal from different
# outlets often share surprisingly little vocabulary ("PepsiCo Completes
# $1.95B Poppi Acquisition" vs "PepsiCo Seals Deal for Poppi"). A single
# high cosine threshold misses these; a single low threshold false-merges
# unrelated stories that share generic dealmaking language ("Explores
# Bolt-On Acquisitions"). So: a HIGH cosine score is sufficient on its own;
# a LOWER cosine score only counts if the two headlines also share a
# specific named entity (a company/brand), since that's what actually ties
# two articles to the *same* deal rather than the same *topic*.
SIMILARITY_THRESHOLD_STRONG = 0.35   # text similarity alone is enough
SIMILARITY_THRESHOLD_WEAK = 0.12     # needs a shared named entity too
MAX_DAYS_APART = 5                    # same-deal articles are published close together

STOPWORDS = {
    "the", "a", "an", "to", "in", "of", "for", "and", "on", "with", "by",
    "at", "is", "as", "its", "will", "after", "over", "amid", "new",
}

# Generic headline vocabulary that gets capitalized in titles but doesn't
# identify a specific company/brand/deal -- excluded from entity extraction
# so two unrelated "Company X Explores Bolt-On Acquisition" headlines don't
# false-match on the word "Explores" or "Bolt-On".
GENERIC_HEADLINE_WORDS = {
    "deal", "deals", "acquisition", "acquisitions", "acquire", "acquires",
    "acquired", "merger", "mergers", "investment", "investments", "stake",
    "billion", "million", "explores", "explore", "announces", "announced",
    "completes", "completed", "closes", "closed", "seals", "sealed",
    "finalizes", "finalized", "finalise", "finalised", "bet", "trend",
    "portfolio", "executives", "says", "said", "talks", "reviews", "weighs",
    "weighing", "strategic", "options", "non-core", "bolt-on", "in", "for",
    "of", "on", "to", "and", "with", "at", "adding", "adds", "amid", "as",
    "startup", "startups", "firm", "firms", "takes", "brand", "brands",
    "company", "companies", "products", "consumer", "consumers", "group",
    "industries", "corp", "corporation", "inc", "ltd", "holdings", "better-for-you",
}


def extract_entities(title: str) -> set:
    """Pull likely named-entity tokens (companies/brands) out of a headline:
    capitalized words/hyphenated phrases, minus generic dealmaking
    vocabulary that happens to be capitalized in title case."""
    candidates = re.findall(r"[A-Z][a-zA-Z&\-']{2,}", title)
    return {c.lower() for c in candidates if c.lower() not in GENERIC_HEADLINE_WORDS}


def _days_apart(pub_a: str, pub_b: str) -> float:
    try:
        da = dt.datetime.fromisoformat(pub_a)
        db = dt.datetime.fromisoformat(pub_b)
        return abs((da - db).total_seconds()) / 86400
    except Exception:
        return 0.0  # if unparseable, don't let date gate the match


def normalize_title(title: str) -> str:
    # Strip " - Publisher" suffix commonly appended by Google News
    title = re.split(r"\s[-|]\s[A-Z][\w&.,' ]{2,30}$", title)[0]
    title = title.lower()
    title = re.sub(r"[^a-z0-9$%.\s]", " ", title)
    tokens = [t for t in title.split() if t not in STOPWORDS]
    return " ".join(tokens)


def exact_dedup(items: List[dict]) -> List[dict]:
    seen_urls = set()
    seen_title_source = set()
    out = []
    for it in items:
        key_url = it["url"].split("?")[0]  # ignore tracking params
        key_ts = (normalize_title(it["title"]), it["source_name"])
        if key_url in seen_urls or key_ts in seen_title_source:
            continue
        seen_urls.add(key_url)
        seen_title_source.add(key_ts)
        out.append(it)
    return out


def _union_find(n: int):
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    return find, union


def cluster_near_duplicates(items: List[dict]) -> List[List[dict]]:
    """Group articles that describe the same deal via TF-IDF cosine
    similarity on normalized title + summary text."""
    if len(items) <= 1:
        return [[it] for it in items]

    texts = [f"{normalize_title(it['title'])} {it.get('summary', '')}" for it in items]
    vectorizer = TfidfVectorizer(max_features=5000, ngram_range=(1, 2))
    tfidf = vectorizer.fit_transform(texts)
    sim = cosine_similarity(tfidf)
    entity_sets = [extract_entities(it["title"]) for it in items]

    find, union = _union_find(len(items))
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            score = sim[i, j]
            if score >= SIMILARITY_THRESHOLD_STRONG:
                union(i, j)
                continue
            if score >= SIMILARITY_THRESHOLD_WEAK:
                shared_entities = entity_sets[i] & entity_sets[j]
                close_in_time = _days_apart(items[i]["published"], items[j]["published"]) <= MAX_DAYS_APART
                if shared_entities and close_in_time:
                    union(i, j)

    clusters: Dict[int, List[dict]] = {}
    for idx, it in enumerate(items):
        root = find(idx)
        clusters.setdefault(root, []).append(it)
    return list(clusters.values())


def pick_representative(cluster: List[dict], credibility_rank) -> dict:
    """Choose the best article to represent a cluster: highest credibility
    tier, then earliest publish time (closest to the original report)."""
    def sort_key(it):
        tier = credibility_rank(it["source_name"])
        return (-tier, it["published"])

    ranked = sorted(cluster, key=sort_key)
    rep = dict(ranked[0])
    rep["also_reported_by"] = sorted({
        it["source_name"] for it in cluster if it["source_name"] != rep["source_name"]
    })
    rep["corroboration_count"] = len(cluster)
    return rep


def deduplicate(items: List[dict], credibility_rank) -> List[dict]:
    """Full de-dup pipeline: exact dedup -> near-duplicate clustering ->
    one representative record per cluster, enriched with corroboration
    count (used later as a soft credibility signal)."""
    exact = exact_dedup(items)
    clusters = cluster_near_duplicates(exact)
    return [pick_representative(c, credibility_rank) for c in clusters]
