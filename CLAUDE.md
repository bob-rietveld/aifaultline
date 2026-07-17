# CLAUDE.md

Guidance for Claude Code sessions working in this repository.

## What this project is

A set of daily data pipelines around [wemustactnow.ai](https://wemustactnow.ai)
(an open letter on AI's economic impact), published as a static site at
https://bob-rietveld.github.io/wemustactnow/. Three subsystems:

1. **Signature tracker** (`scripts/`, `data/`, `report/`) — scrapes the
   letter's signatories daily, classifies each one's sector and country with
   an AI agent, and regenerates an aggregate report/dashboard.
2. **Research database** (`research/`) — collects academic papers on AI ×
   economy/productivity/policy from OpenAlex, arXiv, and NBER, scores them
   against seed authors/institutions derived from the signatories, and
   produces a daily digest. See `research/PLAN.md`.
3. **Author network** (`network/`) — planned: a co-authorship graph of the
   signatory researchers with an agreement/disagreement overlay on fixed
   debate claims (productivity, jobs, inequality, regulation, pace), rendered
   as an interactive map for laypeople. See `network/PLAN.md`.

Everything is rebuilt into `_site/` by `site/build.py` and deployed by
GitHub Actions Pages on every push to `main`.

## Hard conventions (do not break)

- **Stdlib-only Python.** No pip installs anywhere — scrapers, builders, and
  reports all run on bare `python3`. Vendored data (e.g.
  `scripts/assets/world_paths.json`) is fine; dependencies are not.
- **Append-only stores.** `data/signatures.jsonl`,
  `research/data/papers.jsonl` (and future `network/data/*.jsonl`) are never
  rewritten or re-collected: records are keyed and deduped on ingest, entries
  that vanish upstream are flagged (`active: false`), never deleted, and
  enrichments (classifications, summaries) are never overwritten by
  collectors.
- **Fixed taxonomies.** Sector categories, research themes, and (future)
  stance claims/values are frozen so daily increments stay comparable.
  Merge scripts (`merge_classifications.py`, `merge_summaries.py`) validate
  enums on the way in — extend them, don't bypass them.
- **Self-contained HTML.** `report/index.html` and every site page embed all
  CSS/JS/data inline — no CDNs, no external fonts. Follow the existing CSS
  custom-property palette (incl. dark-mode variables) for new pages.
- **AI-in-the-loop via `--pending` / merge.** Scripts never call LLM APIs.
  Instead a script emits pending items as JSON, the scheduled Claude session
  does the classification/summarization itself, and a merge script validates
  and writes the results. Preserve this pattern for new enrichment tasks.

## Daily pipelines (run by scheduled Claude Routines)

Signatures:

```bash
python3 scripts/scrape.py                 # fetch + dedupe → data/signatures.jsonl
python3 scripts/scrape.py --pending       # unclassified entries (JSON)
# → classify {id, category, country}, then:
python3 scripts/merge_classifications.py <classifications.json ...>
python3 scripts/report.py                 # → report/README.md + report/index.html
```

Research:

```bash
python3 research/scripts/collect.py            # sources → papers.jsonl
python3 research/scripts/collect.py --pending  # top unsummarized papers (JSON)
# → write 2-3 sentence summaries, then:
python3 research/scripts/merge_summaries.py <summaries.json>
python3 research/scripts/digest.py             # digest + research/README.md
```

Site (CI does this on push; locally for preview):

```bash
python3 site/build.py     # → _site/ ; open _site/index.html
```

Commit and push data updates after each run — the container is ephemeral and
Pages deploys from `main`.

## Monitoring

`.github/workflows/data-freshness.yml` runs `site/check_freshness.py` daily
and fails (red badge + owner notification) if `data/history.csv` or
`research/data/papers.jsonl` is > 2 days stale. If you add a new pipeline
with a data artifact, add its freshness check there.

## File map

| Path | What |
|---|---|
| `data/signatures.jsonl` | signature store (id, name, affiliation, source, first_seen, active, category, country) |
| `data/history.csv` | one row per scrape run; feeds the trend chart |
| `report/` | generated aggregate report (`README.md` tables, `index.html` dashboard) |
| `research/seeds.json` | seed institutions + authors distilled from signatures (`build_seeds.py`) |
| `research/data/papers.jsonl` | paper store (key, source, title, authors+institutions, abstract, theme, score, summary, …) |
| `research/digests/` | one markdown digest per day |
| `network/PLAN.md` | author-network graph & visualization plan (implementation pending) |
| `site/build.py` | static site generator → `_site/` |
| `.github/workflows/` | `pages.yml` (deploy), `data-freshness.yml` (dead-man's switch) |

## Practical notes

- The signature CSV URL rotates; `scrape.py` re-extracts it from the page
  each run with a hardcoded fallback. `FIRECRAWL_API_KEY` (optional) enables
  a fetch fallback.
- OpenAlex needs no API key but its author-entity endpoint is mid-migration
  (returns empty records); match seed authors by name against work
  authorships instead (see `research/PLAN.md`).
- Classification/stance outputs must pass the merge scripts' validation —
  invalid enum values are rejected by design.
- Reports and digests are generated files; edit the generators, not the
  output.
