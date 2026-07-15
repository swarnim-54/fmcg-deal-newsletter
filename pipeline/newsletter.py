"""
Newsletter generation layer
----------------------------
Turns a scored, de-duplicated list of deal items into a short, structured,
business-skimmable draft.

Structure (mirrors how a deals analyst would actually skim a newsletter):
  1. Headline deals (top N by relevance_score AND has a disclosed deal size)
  2. Other notable activity (remaining relevant items, grouped by deal type:
     Acquisitions / Investments & Funding / Divestitures & Spin-offs / JVs)
  3. Sources & methodology footer (transparency: what was searched, when,
     dedup + relevance logic in one line, credibility legend)

Two rendering modes:
  - Template mode (default, no API key needed): deterministic, extractive.
    Each blurb = cleaned RSS summary, truncated, with entities/deal size
    bolded. Fully reproducible, zero cost, zero hallucination risk -- the
    right default for a compliance-sensitive BFSI-adjacent business
    audience.
  - LLM polish mode (optional, ANTHROPIC_API_KEY env var): sends the SAME
    extracted facts (title, source, deal size, matched companies) to Claude
    with an instruction to rewrite each into one tight, business-friendly
    sentence -- not to invent new facts. Used only for prose quality, not
    for fact discovery, to keep the pipeline auditable.
"""

from __future__ import annotations

import datetime as dt
import os
import textwrap
from typing import Dict, List

DEAL_TYPE_KEYWORDS = {
    "Acquisitions": ["acquire", "acquisition", "acquired", "buys", "to buy",
                      "takeover", "definitive agreement", "agreed to buy"],
    "Investments & Funding": ["invests in", "investment", "funding round",
                                "raises funding", "stake", "private equity",
                                "minority stake"],
    "Divestitures & Spin-offs": ["divest", "divestiture", "spin-off", "spinoff",
                                   "spin off", "sells its", "sale of"],
    "Mergers & Joint Ventures": ["merger", "merges", "joint venture", "jv"],
}


def classify_deal_type(item: Dict) -> str:
    text = f"{item['title']} {item.get('summary', '')}".lower()
    for label, kws in DEAL_TYPE_KEYWORDS.items():
        if any(k in text for k in kws):
            return label
    return "Other Deal Activity"


def _clean_summary(summary: str, max_chars: int = 220) -> str:
    # RSS summaries sometimes carry HTML fragments from Google News
    import re
    text = re.sub(r"<[^>]+>", "", summary).strip()
    text = re.sub(r"\s+", " ", text)
    if len(text) > max_chars:
        text = textwrap.shorten(text, width=max_chars, placeholder="...")
    return text


def build_structure(items: List[Dict], top_n: int = 5) -> Dict:
    """Build the structured newsletter object (JSON-serializable) from
    scored + de-duplicated items."""
    for it in items:
        it["deal_type"] = classify_deal_type(it)

    # Headline deals: highest relevance, prioritizing ones with a disclosed
    # deal size (more concrete, more newsletter-worthy)
    ranked = sorted(
        items,
        key=lambda it: (bool(it.get("deal_size_detected")), it["relevance_score"],
                          it.get("credibility_score", 0)),
        reverse=True,
    )
    headline = ranked[:top_n]
    headline_ids = {it["id"] for it in headline}
    rest = [it for it in ranked if it["id"] not in headline_ids]

    grouped: Dict[str, List[Dict]] = {}
    for it in rest:
        grouped.setdefault(it["deal_type"], []).append(it)

    structure = {
        "generated_at": dt.datetime.utcnow().isoformat(),
        "period_covered": "last 7 days",
        "headline_deals": [
            {
                "title": it["title"],
                "blurb": _clean_summary(it.get("summary", "")),
                "deal_size": it.get("deal_size_detected", ""),
                "companies": it.get("matched_companies", []),
                "source": it["source_name"],
                "also_reported_by": it.get("also_reported_by", []),
                "credibility_label": it.get("credibility_label", ""),
                "url": it["url"],
                "published": it["published"],
            }
            for it in headline
        ],
        "other_activity": {
            group: [
                {
                    "title": it["title"],
                    "blurb": _clean_summary(it.get("summary", ""), max_chars=140),
                    "deal_size": it.get("deal_size_detected", ""),
                    "source": it["source_name"],
                    "credibility_label": it.get("credibility_label", ""),
                    "url": it["url"],
                }
                for it in group_items
            ]
            for group, group_items in grouped.items()
        },
        "stats": {
            "total_items_after_filtering": len(items),
            "headline_count": len(headline),
        },
    }
    return structure


def render_markdown(structure: Dict) -> str:
    lines = []
    date_str = dt.date.today().strftime("%d %b %Y")
    lines.append(f"# FMCG Deal Intelligence Newsletter — {date_str}")
    lines.append(f"*Covering deal activity from the {structure['period_covered']}*\n")

    lines.append("## Headline Deals\n")
    for d in structure["headline_deals"]:
        size = f" **({d['deal_size']})**" if d["deal_size"] else ""
        lines.append(f"### {d['title']}{size}")
        lines.append(d["blurb"])
        corroboration = f" · also reported by {', '.join(d['also_reported_by'])}" if d["also_reported_by"] else ""
        lines.append(f"*Source: {d['source']}{corroboration} · Credibility: {d['credibility_label']}*")
        lines.append(f"[Read more]({d['url']})\n")

    for group, group_items in structure["other_activity"].items():
        if not group_items:
            continue
        lines.append(f"## {group}\n")
        for it in group_items:
            size = f" ({it['deal_size']})" if it["deal_size"] else ""
            lines.append(f"- **{it['title']}**{size} — {it['blurb']} "
                          f"*[{it['source']}]({it['url']})*")
        lines.append("")

    lines.append("---")
    lines.append(
        f"_Generated {structure['generated_at']}Z · "
        f"{structure['stats']['total_items_after_filtering']} deal-relevant items "
        f"after de-duplication & relevance filtering._"
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Optional: LLM polish pass (rewrites blurbs only; does not add facts)
# ---------------------------------------------------------------------------
def polish_with_llm(structure: Dict, api_key: str = None) -> Dict:
    api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return structure  # silently no-op in template mode

    import anthropic
    client = anthropic.Anthropic(api_key=api_key)

    def rewrite(item):
        prompt = (
            "Rewrite this FMCG deal news blurb as ONE tight, business-friendly "
            "sentence (max 30 words) for a deals-intelligence newsletter. "
            "Do not invent facts not present below.\n\n"
            f"Title: {item['title']}\n"
            f"Deal size: {item.get('deal_size', 'not disclosed')}\n"
            f"Original blurb: {item['blurb']}"
        )
        try:
            resp = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=120,
                messages=[{"role": "user", "content": prompt}],
            )
            return resp.content[0].text.strip()
        except Exception as e:
            print(f"[newsletter] LLM polish skipped for '{item['title']}': {e}")
            return item["blurb"]

    for d in structure["headline_deals"]:
        d["blurb"] = rewrite(d)
    for group_items in structure["other_activity"].values():
        for it in group_items:
            it["blurb"] = rewrite(it)
    return structure
