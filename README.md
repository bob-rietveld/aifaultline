# wemustactnow.ai signature tracker

[![Data freshness](https://github.com/bob-rietveld/wemustactnow/actions/workflows/data-freshness.yml/badge.svg)](https://github.com/bob-rietveld/wemustactnow/actions/workflows/data-freshness.yml)
[![Deploy site](https://github.com/bob-rietveld/wemustactnow/actions/workflows/pages.yml/badge.svg)](https://github.com/bob-rietveld/wemustactnow/actions/workflows/pages.yml)

Daily pipeline that scrapes the signatories of [wemustactnow.ai](https://wemustactnow.ai),
classifies each signature's affiliation and country with an AI agent, and
regenerates an aggregate report.

**→ [Live website](https://bob-rietveld.github.io/wemustactnow/)** — dashboard,
searchable signature + research databases, daily digests, and raw data downloads.

**→ [View the latest report](report/README.md)** (tables) · `report/index.html` (charts, self-contained — open in a browser)

**→ [AI & Economy research database](research/README.md)** — daily-updated
collection of academic papers on AI's impact on the economy, productivity,
and policy, seeded from the signatories' universities and authors
([plan](research/PLAN.md), [daily digests](research/digests/)).

**→ [Author network](https://bob-rietveld.github.io/wemustactnow/network/)** —
an interactive map of who works with whom among the signatory researchers,
with an agreement/disagreement overlay: pick a debate question (productivity,
jobs, inequality, regulation, pace) and see each researcher's documented,
evidence-cited position — and where collaborators disagree
([plan & method](network/PLAN.md)).

**→ [Living paper](research/paper/paper.qmd)** — a weekly-updated
meta-overview, *The Impact of AI on Productivity and Economic Growth*, whose
statistics, tables, and figures are regenerated from a coded evidence table
([evidence table](research/paper/evidence_table.csv),
[changelog](research/paper/CHANGELOG.md),
[runbook](research/paper/RUNBOOK.md)). Rendered on the
[live site](https://bob-rietveld.github.io/wemustactnow/paper/).

## How it works

The site has two signature sources, both collected:

1. **Featured signatories** — rendered statically in the page HTML.
2. **Public list** — a published Google Sheets CSV that the page's
   "Show all signatures" widget loads. The CSV URL is re-extracted from the
   page on every run (with a hardcoded fallback), so URL rotation is handled.

### Pipeline (run daily by a scheduled Claude session)

```bash
python3 scripts/scrape.py                # fetch + dedupe into data/signatures.jsonl
python3 scripts/scrape.py --pending      # list entries not yet classified (JSON)
# → an AI agent classifies the pending entries and writes {id, category, country} JSON
python3 scripts/merge_classifications.py <classifications.json ...>
python3 scripts/report.py                # regenerate report/README.md + report/index.html
```

- **No re-collection**: the store (`data/signatures.jsonl`) is append-only,
  keyed on normalized *(name, affiliation)*. Each record keeps `first_seen`;
  signatures that disappear from the site are flagged `active: false`, never
  deleted. Only **new** entries are sent for classification.
- `data/history.csv` records one row per run (date, on-site count, tracked
  count, new, deactivated) and feeds the time-series chart.
- If the direct page fetch fails and `FIRECRAWL_API_KEY` is set, the scraper
  falls back to the Firecrawl API.

### Classification taxonomy

Kept fixed across runs so daily increments stay consistent:

- **category** — `Academia` | `Industry` | `Nonprofit` | `Government` |
  `Independent` | `Student` | `Retired` | `Unknown`
- **country** — common English name of the country where the affiliation is
  primarily based (e.g. `United States`, `United Kingdom`), or `Unknown`.
  For multi-affiliations, the first/primary affiliation wins.

`scripts/merge_classifications.py` validates categories on merge, so invalid
labels can never enter the store.

## Data files

| File | Contents |
|---|---|
| `data/signatures.jsonl` | one JSON record per signature: `id`, `name`, `affiliation`, `source` (featured/public), `first_seen`, `active`, `category`, `country` |
| `data/history.csv` | per-run counts for trend tracking |
| `report/README.md` | aggregate tables (renders on GitHub) |
| `report/index.html` | self-contained chart dashboard |

## Website (GitHub Pages)

`site/build.py` (stdlib only) generates a static site into `_site/`:

- `/` — landing page with headline stats
- `/dashboard/` — the chart dashboard (`report/index.html`)
- `/signatures/` — searchable, filterable signature database browser
- `/research/` — searchable research paper browser (theme / source / signatory filters)
- `/network/` — author co-authorship graph with evidence-backed stance overlays
- `/paper/` — the living paper, rendered by Quarto in CI (not part of `site/build.py`; a
  `quarto render` step in `pages.yml` writes `_site/paper/index.html`)
- `/digests/` — rendered daily research digests
- `/data/` — raw database downloads (`signatures.{jsonl,json,csv}`, `papers.{jsonl,json}`,
  `graph.json`, `works.jsonl`, `stances.jsonl`, `evidence_table.csv`, `history.csv`),
  fetchable directly as a static API

`.github/workflows/pages.yml` rebuilds and deploys the site on every push to
`main` (Pages source must be set to **GitHub Actions** in the repo settings).
Build locally with `python3 site/build.py` and open `_site/index.html`.

## Monitoring

`.github/workflows/data-freshness.yml` is a dead-man's switch for the
pipelines: every day at 09:30 UTC it runs `site/check_freshness.py`, which
fails if `data/history.csv` (signature runs) or `research/data/papers.jsonl`
(paper collection) is more than 2 days old, or if
`research/paper/state.json` (the weekly living-paper run) or
`network/graph.json` (the weekly author-network rebuild) is more than 9 days
old. A failing scheduled run makes GitHub notify the repository owner, so a
silently dead pipeline surfaces as a red run and a red "Data freshness" badge
instead of quietly stale data.
