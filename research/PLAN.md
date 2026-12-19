# Plan: AI & Economy research database + daily digest

> **Storage (2026-10-20):** every data path in this plan (`*.jsonl`, `*.csv`, `graph.json`, digests, reports) is now a store *name* in Convex, read and written through `scripts/store.py`; nothing is written to files in the repo. See `CLAUDE.md`, "Data stores".

Goal: a daily-updated, reviewable repository of academic papers on the impact
of AI on the **economy, productivity, and policy**, seeded from the
universities and researchers behind wemustactnow.ai, with an AI-agent layer
that summarizes and ranks what arrives each day.

## Why seed from the signature store

`data/signatures.jsonl` already identifies **924 academic signatories across
590 institutions**, including many of the field's central researchers
(Acemoglu, Autor, Brynjolfsson, Agrawal, Korinek, Stiglitz, Aghion, Furman…).
`scripts/build_seeds.py` distills this into `seeds.json` (a store document):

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
| **AI labs' economic research** | ✅ added | OpenAI, Google DeepMind, Microsoft Research (RSS), METR (RSS, full text), Epoch AI (Atom) and Anthropic (no feed: sitemap pages whose slug points at economics). `collect_labs` keeps only items naming an economic outcome (`LAB_ECON_RE`) and skips customer stories, product news and corporate announcements (`CORPORATE_RE`); records have source `lab`. They are judged by the same decision models, with a lab outlet tier (0.5: unreviewed, and the lab has a commercial interest in the findings), so policy blueprints and promotional posts are held and data-backed reports are published. Backfill: `collect.py --days 1100 --sources labs`. |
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
│   (curated reference lists: the research/data/references.jsonl store, references.py)
├── data/papers.jsonl      ← append-only paper database
├── digests/YYYY-MM-DD.md  ← one digest per day
└── scripts/
    ├── build_seeds.py     ← signatures → seeds.json
    ├── collect.py         ← sources → papers.jsonl (dedupe, score, theme)
    ├── references.py      ← curated reference lists in Convex (ls / add)
    ├── fetch_references.py← a reference list → papers.jsonl (curated backfill)
    ├── merge_summaries.py ← agent summaries → papers.jsonl
    └── digest.py          ← papers.jsonl → daily digest + README index
```

### Curated reference backfills

When a review paper's bibliography is worth capturing, extract it into
a scratch JSON, add it with `python3 research/scripts/references.py add <list> <file>`, and run
`python3 research/scripts/fetch_references.py <list>`.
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

## Living paper (weekly, builds on the daily database)

`research/paper/` maintains a continually updated meta-overview — *The
Impact of AI on Productivity and Economic Growth* — on top of the daily
collection:

```
research/paper/
├── paper.qmd            source of record (Quarto; rendered to /paper/ by CI)
├── references.bib       bibliography (Quarto citeproc)
├── evidence_table.csv   coded study database — single source of truth
├── data/                landscape CSVs (884-paper collection aggregates)
├── figures/             SVGs generated from the CSVs
├── screening.jsonl      append-only screening log (include/exclude + reason)
├── state.json           loop state (watched by site/check_freshness.py, max 9 days)
├── CHANGELOG.md         one dated entry per version
└── RUNBOOK.md           the weekly session's step-by-step instructions
```

A scheduled Routine runs weekly (Mondays 08:00 UTC, fresh session): it
screens the week's new `papers.jsonl` arrivals against the paper's inclusion
criteria (`research/scripts/paper_candidates.py`), codes qualifying studies
into `evidence_table.csv` (`--append`), regenerates every statistic, table,
and figure from the table (`research/scripts/paper_stats.py --write`), makes
conservative prose edits, re-checks provenance for 3 rows (publication
status, citations via OpenAlex), and commits. See `research/paper/RUNBOOK.md`
for the full protocol.

## Decision models: validity & usefulness

`research/scripts/assess.py` scores every paper in the store on two
transparent, criteria-based scales (0–100) and turns them into one curation
decision. Each criterion keeps its rating, weight, and a plain-language
reason (`assess.py --key <key>` prints the full breakdown). The
assessments are an internal curation aid and are deliberately **not**
published on the site.
Criteria that can't be judged are n/a and their weight is renormalized away,
so missing metadata never counts against a paper.

| Validity (weight) | Rule layer | Appraisal layer |
|---|---|---|
| Study design / identification (40) | design inferred from the abstract (or the evidence table / explainer), rated on a Maryland-SMS-style ladder: RCT 1.0 · quasi-experiment 0.85 · meta-analysis 0.8 · experiment 0.75 · observational 0.55 · theory 0.45 · projection 0.4 · survey 0.35 · qualitative 0.3 · commentary 0.2 | design + identification rating (averaged with the ladder) |
| Outlet (20) | journal 1.0 · research institution / official body 0.85 · conference 0.75 · working paper 0.7 · preprint / book / AI lab research 0.5 · industry report 0.35 · unknown 0.3 | — |
| Sample & data (15) | stated N, admin/census data, convenience samples | rating |
| Transparency (10) | preregistration / replication material, else open access | rating |
| Scrutiny (10) | OpenAlex citations per year, log-scaled (n/a for arXiv/NBER) | — |
| Generalizability (5) | n/a | rating |

Red flags (convenience sample, single site, outcome not economic, …) cost 5
points each.

| Usefulness (weight) | Rule layer | Appraisal layer |
|---|---|---|
| Economic focus (30) | distinct economic-outcome terms (wages, employment, GDP, firms…) | relevance rating |
| Debate linkage (20) | theme maps to a debate claim, full credit with ≥3 economic terms | — |
| Quantified findings (20) | numeric estimate on economic outcomes in the abstract | decision-relevance rating |
| Recency (10) | publication year | — |
| Signatory connection (10) | seed author 1.0 · seed institution 0.6 | — |
| Used in this guide (10) | cited by claim notes, explainers, stances, evidence table | — |

Tiers: ≥70 high, 45–69 moderate, <45 low. Decision matrix (validity ×
usefulness): high×high **core**; high×moderate, moderate×high,
moderate×moderate **supporting**; low×(high|moderate) **caution**;
(high|moderate)×low **background**; low×low **low-priority**; no abstract and
no appraisal → **needs-review**.

The rule layer runs on everything, every build. The AI layer follows the
pending/merge pattern: `assess.py --pending-appraisals` emits ~5 papers a
day (guide-cited first, then those nearest a validity tier boundary),
the session rates them from the abstract only, and `merge_appraisals.py`
validates the enums, the plain-text rationale (≤400 chars), and the shared
characterization/hype deny-list before appending to
`data/paper_appraisals.jsonl` (append-only, latest per key wins).
`assess.py` with no flags regenerates `research/ASSESSMENT.md`.

**Publish gate.** The decision drives search → evaluate → publish: only
core, supporting, caution and background papers that the relevance screen
put "in" (plus benchmarks, curated backfills and guide-cited papers) appear
on the site and in the daily digest. Low-priority, needs-review, off-topic
and not-yet-screened papers are held — kept in the store, re-evaluated each
run, released if a later appraisal or screen lifts them. The site never
shows the scores. Every paper's in/out call is written to
`data/decisions.csv` on each run (derived, no scores).

**Relevance screen (added 2026-10-20, Bob).** The keyword rules let through
CS papers (KV-cache attacks, RL masks) and non-AI papers (plastic waste,
retirement saving) that mention economic terms: background alone was 115 of
313 published papers, mostly off topic. So every paper also gets one AI
in/out screen — is it about AI or automation *and* its economic effects?
`assess.py --pending-screens` emits unscreened papers (live ones first, ~40
a day), the session judges title + abstract, and `merge_screens.py`
validates the verdict enum (`in`/`out`) and a plain-text reason (≤200
chars, deny-list) before appending to `data/paper_screens.jsonl`
(append-only, latest per key wins). "out" makes the decision **off-topic**
(held, except benchmarks); "in" is required before any paper publishes,
so a skipped screen delays a new paper rather than leaking it. First pass 2026-10-20: 313 live papers screened, 119 out.

**Jev, the second screen (added 2026-10-20, Bob: "both must say in").**
`convex/jev.ts` indexes every collected paper (the sync's `screenPapers`
table) with the Jevex component, appends each new or changed verdict to the
`data/jev_screens.jsonl` store in Convex and to the private `decisions`
table; `assess.py` reads it as `ctx["jev"]`. A paper publishes only when the
Claude screen and Jev both say "in" (exemptions as above).

**Scope = the five debate questions (2026-10-20 evening, Bob: "if a paper or
news article isn't related to any of these questions, then it should be out
of scope").** Both screens now ask which of the questions on /debate/
(`scripts/debate.py`: productivity, jobs, inequality, regulation, pace) a
record bears on. The Claude screen lists them (`questions`, verdict "in"
exactly when non-empty, `merge_screens.py` validates); Jev scores each one
(in = any >= 0.5). Records carry `scope: "debate"`, and the gates read only
the latest debate-scoped record per key, so a newer evaluation always wins
and pre-debate screens no longer count. News items get the same two screens
(`news/data/screens.jsonl`, `news/data/jev_screens.jsonl`).
First full pass (all 471 papers, 202 news): Claude in 224 papers / 151 news,
Jev in 350 / 170. Agreement 71% (papers) and 82% (news); at its best
threshold (0.8) Jev still agreed on only 84% of papers. Its errors are
one-sided: papers that use AI as a tool (agriculture, accounting, teaching),
CS method papers and general AI-governance papers that mention productivity
or regulation. So Jev alone is not enough; both must say in. Published after
the pass: 168 papers (was 171), 139 news items (was 194).

**Core benchmark & calibration.** Reference lists in the references store marked
`"benchmark": "core"` (currently `ai_growth_forecasts.json`, the owner's
core set of 16 macro AI-growth forecasts, 2023-2025) are always decided
**core**; the model's own decision is kept as `model_decision` and
`assess.py --calibrate` prints the model-vs-benchmark table (also in
`ASSESSMENT.md`). Calibration added an institutional-outlet tier (central
banks, IMF/OECD/BIS, NBER, Brookings, Penn Wharton: 0.85) and an "anchored
projection" design strength (0.65) for task-based / growth-accounting /
integrated-assessment forecasts built on existing estimates. Without the
override the model reaches core for 3 of 16: the blog posts and interview in
the set are weak on validity by design, and three records have no abstract.

These are curation aids, not verdicts on authors or findings. Weights,
ladders, tier cuts and the matrix are frozen like the other taxonomies;
change them deliberately in one commit and note it here.

## Possible next steps

- Semantic Scholar key → TLDRs + citation-graph expansion from seed papers
  (papers *citing* seed authors' work are strong candidates).
- Weekly roll-up digest (best-of-week email via Gmail).
- HTML dashboard for the paper database, like `report/index.html`.
- Track policy/gray literature (OECD, IMF, Brookings, CEPR VoxEU) via RSS.
