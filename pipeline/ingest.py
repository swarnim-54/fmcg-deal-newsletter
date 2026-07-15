"""
Ingestion layer
----------------
Pulls raw, unfiltered news items from public, no-auth sources so the pipeline
works out of the box (no API keys required for the demo). The interface is
deliberately pluggable: each source is a function that returns a list of
RawItem dicts with the same shape, so swapping in a paid source (NewsAPI,
GNews, Google Custom Search, Bing News, EventRegistry, etc.) later is a
one-function change, not a rewrite.

Default source: Google News RSS. It is free, requires no key, indexes
thousands of publishers, and supports query search + recency filtering
(`when:7d`), which is why it's the default for a "real-time" demo. It is a
secondary aggregator (redirects through news.google.com), which the
credibility layer accounts for by resolving/keeping the original publisher
name that Google News attaches to each item.

Optional source: NewsAPI.org (commented pattern included) if the user has a
key and wants a second, independent feed to widen recall.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import urllib.parse
from dataclasses import dataclass, asdict, field
from typing import List, Optional

import feedparser
import requests

# Search queries that define the "FMCG deals" beat. Kept as a list (not one
# giant query) so each query stays precise and results can be traced back to
# the query that surfaced them (useful for debugging relevance later).
DEFAULT_QUERIES = [
    "FMCG acquisition",
    "consumer goods acquisition deal",
    "FMCG merger",
    "food and beverage company acquires",
    "consumer packaged goods acquisition",
    "private equity FMCG investment",
    "FMCG brand acquired",
    "personal care company acquisition",
    "snacks company acquired",
    "beverage company acquisition deal",
]

GOOGLE_NEWS_RSS = "https://news.google.com/rss/search"
REQUEST_HEADERS = {
    # Google News RSS will sometimes return a thin/empty response to
    # requests with no User-Agent (treated as a bot). A standard browser UA
    # avoids that. Fetching via requests (not feedparser's built-in urllib
    # opener) also lets us set an explicit timeout and inspect HTTP status,
    # instead of feedparser silently swallowing network errors into a
    # "bozo" flag with no further detail.
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"),
}
REQUEST_TIMEOUT_SECONDS = 15


@dataclass
class RawItem:
    id: str                     # stable hash id, used downstream for de-dup + traceability
    title: str
    url: str
    source_name: str            # publisher, e.g. "Reuters"
    published: str               # ISO 8601
    summary: str
    query: str                   # which search query surfaced this item
    fetched_at: str = field(default_factory=lambda: dt.datetime.utcnow().isoformat())


def _make_id(title: str, url: str) -> str:
    return hashlib.sha1(f"{title}|{url}".encode("utf-8")).hexdigest()[:16]


def _parse_published(entry) -> str:
    if getattr(entry, "published_parsed", None):
        return dt.datetime(*entry.published_parsed[:6]).isoformat()
    return dt.datetime.utcnow().isoformat()


def fetch_google_news(query: str, window_days: int = 7, lang: str = "en-US",
                       country: str = "US") -> List[RawItem]:
    """Fetch items for a single query from Google News RSS, restricted to the
    last `window_days` days for real-time relevance."""
    q = f"{query} when:{window_days}d"
    params = {
        "q": q,
        "hl": lang,
        "gl": country.split("-")[0] if "-" in country else country,
        "ceid": f"{country}:{lang.split('-')[0]}",
    }
    url = f"{GOOGLE_NEWS_RSS}?{urllib.parse.urlencode(params)}"

    resp = requests.get(url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT_SECONDS)
    resp.raise_for_status()  # raises loudly on 4xx/5xx instead of silently returning nothing
    feed = feedparser.parse(resp.content)

    items = []
    for entry in feed.entries:
        title = getattr(entry, "title", "").strip()
        link = getattr(entry, "link", "").strip()
        if not title or not link:
            continue
        # Google News RSS titles are usually "Headline - Publisher"
        source_name = ""
        if hasattr(entry, "source") and getattr(entry.source, "title", None):
            source_name = entry.source.title
        elif " - " in title:
            source_name = title.rsplit(" - ", 1)[-1]

        summary = getattr(entry, "summary", "") or ""
        items.append(
            RawItem(
                id=_make_id(title, link),
                title=title,
                url=link,
                source_name=source_name or "Unknown",
                published=_parse_published(entry),
                summary=summary,
                query=query,
            )
        )
    return items


def fetch_all(queries: Optional[List[str]] = None, window_days: int = 7) -> List[dict]:
    """Run ingestion across all queries and return a flat list of dicts
    (JSON-serializable), ready for the cleaning stage."""
    queries = queries or DEFAULT_QUERIES
    all_items: List[RawItem] = []
    for q in queries:
        try:
            all_items.extend(fetch_google_news(q, window_days=window_days))
        except Exception as e:  # network hiccups shouldn't kill the whole run
            print(f"[ingest] query '{q}' failed: {e}")
    return [asdict(i) for i in all_items]


# ---------------------------------------------------------------------------
# Optional secondary source: NewsAPI.org. Disabled by default (needs a key).
# Included to show how a second, independently-sourced feed plugs into the
# exact same RawItem shape -- de-dup downstream will merge overlapping
# coverage of the same deal from both sources.
# ---------------------------------------------------------------------------
def fetch_newsapi(query: str, api_key: Optional[str] = None, window_days: int = 7) -> List[dict]:
    api_key = api_key or os.environ.get("NEWSAPI_KEY")
    if not api_key:
        return []
    from_date = (dt.datetime.utcnow() - dt.timedelta(days=window_days)).date().isoformat()
    resp = requests.get(
        "https://newsapi.org/v2/everything",
        params={
            "q": query,
            "from": from_date,
            "language": "en",
            "sortBy": "publishedAt",
            "apiKey": api_key,
        },
        timeout=15,
    )
    resp.raise_for_status()
    out = []
    for a in resp.json().get("articles", []):
        title = a.get("title") or ""
        url = a.get("url") or ""
        if not title or not url:
            continue
        out.append(asdict(RawItem(
            id=_make_id(title, url),
            title=title,
            url=url,
            source_name=(a.get("source") or {}).get("name", "Unknown"),
            published=a.get("publishedAt") or dt.datetime.utcnow().isoformat(),
            summary=a.get("description") or "",
            query=query,
        )))
    return out


if __name__ == "__main__":
    import json
    data = fetch_all(window_days=7)
    print(json.dumps(data[:5], indent=2))
    print(f"Fetched {len(data)} raw items")
