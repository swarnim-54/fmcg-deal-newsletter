"""
Streamlit demo app for the FMCG Deal Intelligence Newsletter agent.

Run locally:
    streamlit run app.py

The app is a thin UI shell over pipeline/run_pipeline.py -- all the actual
ingestion / dedup / scoring / newsletter logic lives in pipeline/, so it can
be run headless via `python -m pipeline.run_pipeline` (e.g. on a schedule)
independent of the UI.
"""

import json
import os
import sys

import pandas as pd
import streamlit as st

sys.path.insert(0, os.path.dirname(__file__))
from pipeline import ingest, dedupe, credibility, relevance, newsletter

st.set_page_config(page_title="FMCG Deal Intelligence", page_icon="📰", layout="wide")

st.title("📰 FMCG Deal Intelligence Newsletter — Agent Demo")
st.caption(
    "Live pipeline: ingestion → de-duplication → relevance & credibility scoring → "
    "structured newsletter. Built for the Benori take-home assignment."
)

# ---------------------------------------------------------------------------
# Sidebar controls
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Run settings")
    window_days = st.slider("Look-back window (days)", 1, 14, 7)
    top_n = st.slider("Headline deals to feature", 3, 10, 5)
    min_relevance = st.slider("Minimum relevance score", 0.0, 1.0, relevance.RELEVANCE_THRESHOLD, 0.05)
    use_sample_data = st.checkbox(
        "Use bundled sample data (no live network call)",
        value=False,
        help="Useful when demoing without internet access, or if Google News RSS "
             "is rate-limiting. Live mode fetches real, current articles.",
    )
    run_btn = st.button("▶ Run pipeline", type="primary", use_container_width=True)
    st.markdown("---")
    st.markdown(
        "**Pipeline stages**\n"
        "1. Ingest — Google News RSS, 10 FMCG-deal search queries\n"
        "2. De-dup — exact URL + TF-IDF near-duplicate clustering\n"
        "3. Score — rule-based relevance + tiered source credibility\n"
        "4. Newsletter — headline deals + grouped activity + sources"
    )

# ---------------------------------------------------------------------------
# Pipeline execution (cached per parameter set for the session)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False, ttl=1800)
def run_live(window_days, top_n, min_relevance):
    raw = ingest.fetch_all(window_days=window_days)
    deduped = dedupe.deduplicate(raw, credibility.credibility_rank)
    with_cred = [credibility.score_item(it) for it in deduped]
    scored = relevance.filter_and_rank(with_cred, threshold=min_relevance)
    structure = newsletter.build_structure(scored, top_n=top_n)
    md = newsletter.render_markdown(structure)
    return raw, scored, structure, md


def load_sample(top_n, min_relevance):
    base = os.path.join(os.path.dirname(__file__), "data")
    with open(os.path.join(base, "sample_raw_items.json")) as f:
        raw = json.load(f)
    deduped = dedupe.deduplicate(raw, credibility.credibility_rank)
    with_cred = [credibility.score_item(it) for it in deduped]
    scored = relevance.filter_and_rank(with_cred, threshold=min_relevance)
    structure = newsletter.build_structure(scored, top_n=top_n)
    md = newsletter.render_markdown(structure)
    return raw, scored, structure, md


if "results" not in st.session_state:
    st.session_state.results = None

if run_btn:
    with st.spinner("Running pipeline..."):
        try:
            if use_sample_data:
                st.session_state.results = load_sample(top_n, min_relevance)
            else:
                st.session_state.results = run_live(window_days, top_n, min_relevance)
        except Exception as e:
            st.error(f"Pipeline run failed: {e}")
            st.info("Tip: tick 'Use bundled sample data' if live RSS access is blocked in this environment.")

if st.session_state.results is None:
    st.info("Set your parameters in the sidebar and click **Run pipeline** to generate a newsletter.")
    st.stop()

raw, scored, structure, md = st.session_state.results

# ---------------------------------------------------------------------------
# Top-line stats
# ---------------------------------------------------------------------------
c1, c2, c3, c4 = st.columns(4)
c1.metric("Raw items ingested", len(raw))
c2.metric("Unique deals after de-dup", len({s["id"] for s in scored}) if scored else 0)
dup_removed = len(raw) - len({s.get("id") for s in scored}) if raw else 0
c3.metric("Duplicates/near-dupes removed", max(0, len(raw) - structure["stats"]["total_items_after_filtering"]))
c4.metric("Headline deals", structure["stats"]["headline_count"])

tab_newsletter, tab_data, tab_pipeline = st.tabs(["📰 Newsletter", "📊 Underlying data", "⚙️ Pipeline explanation"])

# ---------------------------------------------------------------------------
# Newsletter tab
# ---------------------------------------------------------------------------
with tab_newsletter:
    st.markdown(md)
    st.download_button("⬇ Download newsletter (Markdown)", md, file_name="fmcg_newsletter.md")

# ---------------------------------------------------------------------------
# Data tab
# ---------------------------------------------------------------------------
with tab_data:
    st.subheader("Scored, de-duplicated deal table")
    if scored:
        df = pd.DataFrame(scored)
        show_cols = [c for c in [
            "title", "source_name", "published", "relevance_score",
            "credibility_score", "credibility_label", "deal_type",
            "deal_size_detected", "corroboration_count", "also_reported_by",
            "is_press_release", "url",
        ] if c in df.columns]
        st.dataframe(df[show_cols], use_container_width=True, height=420)
        st.download_button("⬇ Download CSV", df.to_csv(index=False), file_name="fmcg_deals_scored.csv")
        st.download_button("⬇ Download JSON", json.dumps(scored, indent=2), file_name="fmcg_deals_scored.json")
    else:
        st.warning("No items passed the relevance threshold. Try lowering it in the sidebar.")

    with st.expander("Raw ingested items (pre-cleaning)"):
        st.dataframe(pd.DataFrame(raw), use_container_width=True, height=300)

# ---------------------------------------------------------------------------
# Pipeline explanation tab
# ---------------------------------------------------------------------------
with tab_pipeline:
    st.markdown("""
### Ingestion
Google News RSS is queried with 10 FMCG-deal-specific search strings (e.g. *"FMCG acquisition"*,
*"private equity FMCG investment"*), each restricted to the selected look-back window. No API key
required, which keeps the demo runnable out of the box; a paid source (NewsAPI, GNews, Bing News,
EventRegistry) can be swapped in via the same `RawItem` interface in `pipeline/ingest.py`.

### De-duplication
- **Exact**: same URL (ignoring tracking params) or same (normalized title, publisher) pair.
- **Near-duplicate**: TF-IDF vectorization of normalized title + summary, cosine similarity
  ≥ 0.55 links two articles; connected components of that similarity graph become one "deal
  cluster." This catches the same deal covered by multiple outlets with different headlines,
  and wire copy (Reuters/AP) syndicated near-verbatim across many sites.
- One representative article is kept per cluster (highest source credibility, tie-broken by
  earliest publish time); the rest are recorded as `also_reported_by` for corroboration.

### Relevance scoring
`relevance_score = 0.55 × sector_score + 0.45 × deal_score`
- `sector_score`: keyword/company-name match against an FMCG lexicon (~90 curated global + India
  FMCG companies, plus category terms like "packaged food", "personal care").
- `deal_score`: presence of deal-type keywords (acquire, merger, stake, invests in, divest,
  spin-off, JV...) with a bonus if a disclosed deal size is regex-detected (e.g. "$2 billion",
  "Rs 500 crore"). Items below the relevance threshold are dropped before reaching the newsletter.

### Credibility scoring
A transparent 4-tier publisher list (wire/major financial press → trade press → general press →
unrecognized), **not** a trained model — the logic needs to be explainable to a business reviewer.
Independent corroboration (a deal reported by multiple outlets) gives a small score boost. Items
whose URL pattern looks like a company's own press release are labeled (not penalized) so readers
know it's the company's framing, not independent reporting.

### Newsletter assembly
Deals are ranked by relevance (deals with a disclosed size are prioritized) into a **Headline
Deals** section, with the remainder grouped by deal type (Acquisitions / Investments & Funding /
Divestitures & Spin-offs / Mergers & JVs) so a business user can skim by category. Blurbs are
extractive by default (truncated, cleaned source summaries — zero hallucination risk); an optional
LLM polish pass (`--llm-polish`, needs `ANTHROPIC_API_KEY`) rewrites blurbs into tighter prose
without introducing new facts.

### Key assumptions & limitations
- Google News RSS is a secondary aggregator; underlying publisher is used for credibility, not
  Google itself.
- Relevance and credibility are rule-based for auditability, not ML-trained — they will miss
  deals phrased very unusually and may mis-tier publishers not in the curated list (defaults to
  "Medium").
- De-dup similarity threshold (0.55) is a tunable trade-off: lower merges more aggressively (risk
  of merging two distinct same-week deals from the same buyer), higher keeps more near-duplicates
  as separate stories.
""")
