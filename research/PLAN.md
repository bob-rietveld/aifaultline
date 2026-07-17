# Plan: AI & Economy research database + daily digest

Goal: a daily-updated, reviewable repository of academic papers on the impact
of AI on the **economy, productivity, and policy**, seeded from the
universities and researchers behind wemustactnow.ai, with an AI-agent layer
that summarizes and ranks what arrives each day.

## Why seed from the signature store

`data/signatures.jsonl` already identifies **924 academic signatories across
590 institutions**, including many of the field's central researchers
(Acemoglu, Autor, Brynjolfsson, Agrawal, Korinek, Stiglitz, Aghion, Furman…).
`scripts/build_seeds.py` distills this into [`seeds.json`](seeds.json):

- **55 seed institutions** — affiliations with ≥3 academic signatories
- **179 seed authors** — the featured academics

The collector matches these names against every candidate paper's authorship;
a match strongly boosts the paper's relevance score and flags it in the digest
(⭐ "From signatory authors").

## Source & tool research

Evaluated from this environment (all free, no API keys):

| Source | Verdict | Notes |
|---|---|---|
| **OpenAlex** | ✅ primary | Broadest scholarly index (succeeds Microsoft Academic). Works search with title/abstract queries, date filters, authorships incl. institutions, abstracts (inverted index), citation counts. No key needed. *Caveat: the author-entity endpoint currently returns empty/zero-work records (mid-migration), so we match seed authors by name against work authorships instead of by author ID.* |
| **arXiv API** | ✅ primary | Freshest preprints. Queries over `econ.GN`, `q-fin.EC`, `cs.CY` + keyword searches. Atom XML, generous limits. |
| **NBER working papers** | ✅ primary | Where many seed economists publish first. Undocumented but stable JSON listing API; filtered locally by keywords. |
| **Crossref** | ⏸ not used | Reachable, but OpenAlex already ingests Crossref; adds mostly noise. |
| **Semantic Scholar** | ⏸ optional | Rate-limited (429) without an API key from this environment. Worth adding (TLDR summaries, citation graph) if a free key is obtained: https://www.semanticscholar.org/product/api |
| **SSRN / RePEc** | ⏸ future | No clean public API. RePEc has FTP/data dumps; SSRN would need scraping. Revisit if working-paper coverage feels thin. |
| **Google Scholar** | ❌ | No API; scraping is blocked and against ToS. |

## Architecture

```
research/
├── PLAN.md                ← this document
├── README.md              ← database index (auto-generated)
├── seeds.json             ← seed institutions + authors (from signatures)
├── seeds_extra.json       ← curated seed authors (survives seeds.json regen)
├── references/*.json      ← curated reference lists from reviewed papers
├── data/papers.jsonl      ← append-only paper database
├── digests/YYYY-MM-DD.md  ← one digest per day
└── scripts/
    ├── build_seeds.py     ← signatures → seeds.json
    ├── collect.py         ← sources → papers.jsonl (dedupe, score, theme)
    ├── fetch_references.py← references/*.json → papers.jsonl (curated backfill)
    ├── merge_summaries.py ← agent summaries → papers.jsonl
    └── digest.py          ← papers.jsonl → daily digest + README index
```

### Curated reference backfills

When a review paper's bibliography is worth capturing, extract it into
`references/<slug>.json` and run
`python3 research/scripts/fetch_references.py research/references/<slug>.json`.
Each entry is resolved against OpenAlex (DOI → arXiv id → title search with
first-author/year checks); works outside scholarly indexes (consultancy and
bank reports) become `source: "manual"` records. Curated records bypass the
relevance-score gate and carry `curated: <slug>`. The cited works' authors
go into `seeds_extra.json` — merged into the seed-author list by
`collect.py` at load time (kept out of `seeds.json`, which `build_seeds.py`
regenerates from the signature store) — so future papers by those authors
score +5 and surface in the ⭐ digest section. First applied to the
*AI productivity meta-overview* review (2025): 10 references, 25 new seed
authors, plus 4 OpenAlex / 2 arXiv queries covering generative-AI field
experiments, developer-productivity studies, and TFP assessments.

### Database record

One JSON line per paper: `key` (DOI or title hash — dedupe key), `source`,
`title`, `authors` (with institutions), `abstract`, `date`, `venue`, `url`,
`cited_by`, `theme`, `seed_authors`, `seed_institutions`, `score`,
`collected`, `summary` (AI-written, null until summarized).

Append-only like the signature store: re-collection never duplicates
(DOI **and** normalized-title dedupe) and never overwrites enrichments.

### Relevance gate & scoring

A paper must mention ≥1 AI term **and** ≥1 economics term (title+abstract).
Score = keyword hits + **5 × seed-author matches** + 2 × seed-institution
matches + log₂(citations). Papers scoring < 3 are dropped. Each paper is
classified into one of five themes (Productivity & Firms, Labor & Work,
Growth & Macro, Policy & Governance, Inequality & Society) by keyword rules.

## Daily pipeline (scheduled Claude session)

```bash
python3 research/scripts/collect.py              # pull last 4 days (overlap-safe)
python3 research/scripts/collect.py --pending    # top unsummarized papers (JSON)
# → AI agents write 2-3 sentence summaries → [{key, summary}, ...]
python3 research/scripts/merge_summaries.py <summaries.json>
python3 research/scripts/digest.py               # digest + README index
git add research && git commit && git push
```

A scheduled Routine runs this in a fresh session every day at 06:00 UTC,
after the signature-tracker run. The agent layer (summarization) uses the
session's own reasoning — no external LLM API keys required.

## Review checklist (how to judge whether this is working)

1. **Precision** — open a daily digest: are ≥80% of entries genuinely about
   AI × economy/productivity/policy? If not, tighten `AI_TERMS`/`ECON_TERMS`
   or raise the score threshold in `collect.py`.
2. **Recall** — when a known paper drops (e.g. a new NBER paper by a seed
   author), does it appear within ~2 days? If not, add a query to
   `OPENALEX_QUERIES`/`ARXIV_QUERIES`.
3. **Signal ranking** — do seed-author papers surface at the top? (⭐ section)
4. **Digest usefulness** — are the AI summaries adding information beyond
   the title? Adjust the summarizer prompt in the Routine if not.
5. **Database hygiene** — `wc -l research/data/papers.jsonl` should grow by
   roughly 5–30/day; a sudden spike means a source went noisy.

## Possible next steps

- Semantic Scholar key → TLDRs + citation-graph expansion from seed papers
  (papers *citing* seed authors' work are strong candidates).
- Weekly roll-up digest (best-of-week email via Gmail).
- HTML dashboard for the paper database, like `report/index.html`.
- Track policy/gray literature (OECD, IMF, Brookings, CEPR VoxEU) via RSS.
