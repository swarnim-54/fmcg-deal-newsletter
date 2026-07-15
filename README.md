# FMCG Deal Intelligence Newsletter — Agent Demo

An agent pipeline that aggregates public news on FMCG (fast-moving consumer goods) M&A and
investment activity, cleans it, scores it for relevance and source credibility, and outputs a
short, structured, business-skimmable newsletter — plus a Streamlit demo app to run it live.

Built for the Benori take-home assignment.

**Demo app:** *[add your deployed Streamlit Cloud link here]*
**GitHub repo:** *[add your repo link here]*

![Architecture diagram](assets/architecture.svg)

---

## What it does

```
ingestion → cleaning / de-duplication → relevance & credibility scoring → newsletter
```

1. **Ingest** — pulls current FMCG deal news from Google News RSS (10 targeted search
   queries, no API key required) for a configurable look-back window (default 7 days).
2. **Clean / de-duplicate** — removes exact duplicates and near-duplicates (the same deal
   covered by multiple outlets with different headlines) using TF-IDF similarity + shared
   named-entity matching.
3. **Score**
   - *Relevance* — rule-based match against an FMCG sector/company lexicon and a deal-type
     keyword set (acquisition, merger, stake, investment, divestiture, spin-off, JV), with a
     bonus when a disclosed deal size is detected.
   - *Credibility* — a transparent 4-tier publisher list (wire/major financial press → trade
     press → general press → unrecognized), boosted slightly by independent multi-source
     corroboration.
4. **Newsletter** — ranks and groups surviving deals into a **Headline Deals** section plus
   deal-type sections (Acquisitions / Investments & Funding / Divestitures & Spin-offs /
   Mergers & JVs), each with a short blurb, source, credibility label, and link.

Everything is deterministic and rule-based by default (no LLM call, no hallucination risk) so
every score can be explained in one sentence to a business reviewer. An optional LLM polish
pass can rewrite blurbs into tighter prose without adding new facts (see [LLM polish](#optional-llm-polish)).

## Quickstart

```bash
git clone <this-repo>
cd fmcg-newsletter-agent
pip install -r requirements.txt

# Run the full pipeline headlessly (writes CSV/JSON/Markdown to data/)
python -m pipeline.run_pipeline --window-days 7 --top-n 5

# Or launch the interactive demo
streamlit run app.py
```

No API keys are required for the default (template) mode. If Google News RSS is unreachable in
your environment (offline demo, network restrictions), tick **"Use bundled sample data"** in the
app sidebar — this runs the identical pipeline over `data/sample_raw_items.json`, a snapshot of
real recent FMCG deals (PepsiCo–Poppi, Celsius–Alani Nu, Clorox–GOJO, Ferrero–WK Kellogg,
Mars–Kellanova, Suntory–Daiichi Sankyo Healthcare, Unilever's ice cream spin-off, etc.), seeded
with intentional near-duplicates and irrelevant/low-credibility items so you can see de-dup and
filtering actually working.

## Repository structure

```
app.py                          Streamlit demo app (thin UI over pipeline/)
pipeline/
  ingest.py                     Stage 1 — RSS ingestion, pluggable source interface
  dedupe.py                     Stage 2 — exact + near-duplicate clustering
  relevance.py                  Stage 3a — FMCG/deal relevance scoring
  credibility.py                Stage 3b — source credibility tiering
  newsletter.py                 Stage 4 — newsletter structuring + rendering
  run_pipeline.py                CLI orchestrator (runs all 4 stages end-to-end)
data/
  sample_raw_items.json         Offline demo dataset (real deals, seeded near-dupes/noise)
  sample_deals_scored.csv       Output of the pipeline over the sample dataset
  sample_deals_scored.json
  sample_newsletter.md
  sample_newsletter_structure.json
sample_output/
  newsletter.docx               Newsletter exported to Word (business-facing deliverable)
assets/
  architecture.svg              Architecture diagram (source of the image above)
requirements.txt
```

## Pipeline logic, explained briefly

### De-duplication
Same-deal articles from different outlets often share very little vocabulary — *"PepsiCo
Completes $1.95B Poppi Acquisition"* vs *"PepsiCo Seals Deal for Poppi"* — so a single cosine-
similarity threshold either misses these or, set low enough to catch them, starts merging
unrelated stories that share generic dealmaking language ("Explores Bolt-On Acquisitions").

The fix used here is two-tier:
- **High TF-IDF cosine similarity (≥0.35)** on normalized title + summary is sufficient on its
  own.
- **Lower similarity (≥0.12)** only counts as a match if the two headlines also share a specific
  named entity (a company/brand token, extracted by filtering capitalized words against a
  generic-headline-vocabulary stoplist) **and** were published within 5 days of each other.

Matched articles form a cluster (connected components via union-find); the highest-credibility
article is kept as the representative, and the rest are recorded as `also_reported_by` — which
doubles as a soft credibility signal (independently corroborated deals are more trustworthy).

### Relevance filtering
```
relevance_score = 0.55 × sector_score + 0.45 × deal_score
```
- `sector_score`: match against ~35 FMCG category terms (packaged food, personal care, home
  care, tobacco, etc.) and ~90 curated global + India FMCG company names, so a brand mention
  (e.g. "Britannia", "Alani Nu") counts even if the word "FMCG" never appears.
- `deal_score`: presence of deal-type keywords (acquire, merger, stake, invests in, divest,
  spin-off, joint venture...), boosted if a deal size is detected via regex (`$X billion`,
  `Rs X crore`, etc.).

Items below `RELEVANCE_THRESHOLD` (default 0.35, adjustable in the app sidebar) are dropped
before reaching the newsletter — this is what filters out generic company news (earnings,
product launches) and off-topic items.

### Credibility scoring
A tiered publisher whitelist (wire/major financial press = 1.0, trade/business press = 0.75,
general press = 0.5, unrecognized = 0.25), not a trained model — deliberately, so the reasoning
is explainable to a business reviewer in one line. Independent corroboration adds a small boost.
Items that look like a company's own press release (PR Newswire, Business Wire, `/newsroom/`
URL patterns) are labeled `is_press_release` rather than penalized — the terms are usually
accurate, but a reader should know it's the company's own framing, not independent reporting.

## Assumptions & limitations (transparent by design)

- **Google News RSS is a secondary aggregator.** Credibility is scored against the *underlying*
  publisher it attributes each story to, not Google itself; if that attribution is wrong or
  missing, the item defaults to a "Medium" tier rather than being dropped.
- **Rule-based, not ML-trained.** Relevance/credibility logic will miss deals phrased very
  unusually, and will default any publisher not in the curated list to "Medium" credibility —
  this is a conscious trade-off for auditability over recall/precision optimization.
- **De-dup similarity thresholds are tunable.** Lower thresholds catch more true duplicates but
  risk merging two distinct deals from the same buyer in the same week; the values shipped here
  were calibrated against the bundled sample dataset and should be re-validated against a larger
  live sample before production use.
- **RSS look-back window ≠ deal announcement date.** "Last 7 days" reflects when an article was
  indexed, not necessarily when a deal was struck — older deals can resurface via follow-up
  coverage (e.g. integration updates), which is intentional (it's still current, relevant
  intelligence) but worth knowing when interpreting "recent."
- **No paywall/full-text scraping.** The pipeline works from RSS titles + summaries only, so
  blurbs are necessarily brief; deeper analysis would need full-article fetching (and its own
  copyright handling).

## Optional: LLM polish

By default, newsletter blurbs are **extractive** — truncated, cleaned versions of the original
RSS summary. This is deliberate: for a compliance-sensitive, business-facing artefact, zero
hallucination risk beats prettier prose. If you want tighter, more newsletter-style sentences,
set `ANTHROPIC_API_KEY` and run with `--llm-polish`:

```bash
export ANTHROPIC_API_KEY=sk-...
python -m pipeline.run_pipeline --llm-polish
```

The LLM is prompted to *rewrite*, not *research* — it receives only the facts already extracted
by the pipeline (title, deal size, matched companies, original blurb) and is instructed not to
introduce new facts, keeping the pipeline auditable even with the polish pass enabled.

## Extending the ingestion source

`pipeline/ingest.py` returns a flat list of `RawItem` dicts with a fixed shape
(`id, title, url, source_name, published, summary, query`). Swapping Google News RSS for a paid
source (NewsAPI, GNews, Bing News, EventRegistry, a licensed news API) is a matter of writing one
function that returns items in that shape — `fetch_newsapi()` is included as a working example.
Everything downstream (dedup, scoring, newsletter) is source-agnostic.

## Deploying the demo

```bash
# Streamlit Community Cloud (free)
# 1. Push this repo to GitHub
# 2. Go to share.streamlit.io → New app → point at this repo, app.py
# 3. (Optional) add ANTHROPIC_API_KEY as a secret if you want LLM polish available in the UI
```

## Regenerating the sample outputs

```bash
python -m pipeline.run_pipeline --window-days 7 --top-n 5   # live run
# or, to regenerate the offline sample_output/ artefacts from data/sample_raw_items.json,
# see the "Use bundled sample data" toggle in app.py
```
