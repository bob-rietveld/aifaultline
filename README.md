# AI & the Economy — a field guide

[![Data freshness](https://github.com/bob-rietveld/wemustactnow/actions/workflows/data-freshness.yml/badge.svg)](https://github.com/bob-rietveld/wemustactnow/actions/workflows/data-freshness.yml)
[![Deploy site](https://github.com/bob-rietveld/wemustactnow/actions/workflows/pages.yml/badge.svg)](https://github.com/bob-rietveld/wemustactnow/actions/workflows/pages.yml)

A neutral, evidence-cited learning resource about the debate on AI's economic
impact, built around the [wemustactnow.ai](https://wemustactnow.ai) open
letter: learn the topic, follow the debate's claims, know the key researchers,
stay current, and find where to go next. The site is neutral on the debate
itself — opinionated only about curation. Everything is produced by daily data
pipelines in this repository and published as a static site.

**→ [Live site](https://bob-rietveld.github.io/wemustactnow/)**

## Where the data lives

Every data store (signatures, papers, news, the network, profiles, editorial
content, digests, reports) lives in the project's Convex backend, not in this
repository: the pipelines read and write it through `scripts/store.py`, and
the site is built from it. Store names keep their old paths (e.g.
`research/data/papers.jsonl`); `python3 scripts/store.py ls` lists them. See
`CLAUDE.md` ("Data stores") and `convex/README.md`.

## Six subsystems

1. **Signature tracker** (`scripts/`, `data/`, `report/`) — scrapes the
   letter's signatories daily, classifies each one's sector and country, and
   regenerates an aggregate report (`report/README.md` and `report/index.html`).
2. **Research database** (`research/`) — collects academic papers on AI ×
   economy/productivity/policy from OpenAlex, arXiv, and NBER, scores them
   against seeds derived from the signatories, and produces a daily digest
   ([plan](research/PLAN.md)). Also home to the **living paper**, a
   weekly-updated meta-overview regenerated from a coded
   [evidence table](research/paper/evidence_table.csv)
   ([source](research/paper/paper.qmd),
   [changelog](research/paper/CHANGELOG.md),
   [runbook](research/paper/RUNBOOK.md)).
3. **Author network** (`network/`) — a co-authorship graph of the signatory
   researchers with an agreement/disagreement overlay on fixed debate claims
   (productivity, jobs, inequality, regulation, pace), rendered as an
   interactive map for laypeople ([plan & method](network/PLAN.md)).
   Researcher profiles live in `network/data/people.jsonl` and feed
   `/people/`.
4. **News feed** (`news/`) — collects US and EU news coverage of AI's impact
   on jobs, the economy, and regulation (Firecrawl search + keyless RSS),
   tags each article with a topic and region, and produces a daily digest
   ([plan](news/PLAN.md), digests).
5. **Editorial layer** (`content/`) — the field-guide content: glossary,
   explainers, persona learning paths, per-claim debate notes, and an
   external resource directory. All AI-written via the pending/merge pattern,
   evidence-cited, and labeled as such on the site ([plan](content/PLAN.md)).
   `content/letter.md` holds the letter's verbatim text plus a labeled
   summary.
6. **Weekly briefing** (`briefing/`) — assembles each ISO week's new papers,
   news, signature delta, and stance updates into one briefing with an
   AI-written narrative lede ([plan](briefing/PLAN.md),
   briefings).

Reports, digests, `research/README.md` and `news/README.md` are generated
documents in the Convex store — edit the generators, not the output.

## How it runs

- **Stdlib-only Python.** Every scraper, builder, and report runs on bare
  `python3` — no pip installs anywhere.
- **Append-only stores.** The JSONL databases are never rewritten or
  re-collected: records are keyed and deduped on ingest, entries that vanish
  upstream are flagged `active: false` (never deleted), and enrichments are
  never overwritten by collectors. Stance revisions append a new dated
  record; the latest wins at export.
- **AI-in-the-loop via pending/merge.** Scripts never call LLM APIs. A
  collector emits pending items as JSON, a scheduled Claude session authors
  the enrichment (classifications, summaries, stances, bios, editorial
  content), and a merge script validates enums and required evidence before
  anything enters a store. Editorial content is AI-written, evidence-cited,
  and labeled as such on the site.

The full pipeline commands (research, news, network, editorial content,
profiles, briefing, and their quotas) are documented in
[CLAUDE.md](CLAUDE.md). The signature pipeline, as an example of the pattern:

```bash
python3 scripts/scrape.py                # fetch + dedupe into data/signatures.jsonl
python3 scripts/scrape.py --pending      # list entries not yet classified (JSON)
# → an AI agent classifies the pending entries and writes {id, category, country} JSON
python3 scripts/merge_classifications.py <classifications.json ...>
python3 scripts/report.py                # regenerate report/README.md + report/index.html
```

The classification taxonomy is fixed so daily increments stay comparable:
**category** is `Academia` | `Industry` | `Nonprofit` | `Government` |
`Independent` | `Student` | `Retired` | `Unknown`, and **country** is the
common English name of the primary affiliation's country (or `Unknown`).
`merge_classifications.py` validates categories on merge.

Paper explainers follow the same pattern:
`research/scripts/collect.py --pending-explainers` →
session writes question/approach/findings explainers →
`research/scripts/merge_explainers.py` → `research/data/paper_explainers.jsonl`
(~5/day, written lazily, prioritized by likelihood of being read).

## Website

`site/build.py` (stdlib only) generates the static site into `_site/`.
Build locally with `python3 site/build.py` and open `_site/index.html`.

| Route | What |
|---|---|
| `/` | field-guide landing page: persona entry points + the debate at a glance |
| `/start/` | persona learning paths and reading lists |
| `/learn/` | explainers and glossary |
| `/debate/` | state-of-the-debate overview, plus five per-claim subpages (`/debate/<claim>/`) |
| `/people/` | researcher profiles, plus per-person pages (`/people/<id>/`) |
| `/research/` | searchable research paper browser (theme / source / signatory filters) |
| `/research/p/<slug>/` | per-paper overview pages: at-a-glance facts, venue-type explanation, citation context, debate-claim link, and (when written) an AI-authored question/approach/findings explainer |
| `/digests/` | rendered daily research digests |
| `/news/` | news feed browser and daily news digests |
| `/network/` | author co-authorship graph with evidence-backed stance overlays |
| `/briefing/` | weekly briefings |
| `/letter/` | the letter's verbatim text with a labeled AI summary |
| `/paper/` | the living paper, rendered by Quarto in CI (a `quarto render` step in `pages.yml`, not `site/build.py`) |
| `/dashboard/` | the signature chart dashboard (`report/index.html`) |
| `/signatures/` | searchable, filterable signature database browser |
| `/resources/` | curated external resource directory |
| `/about/` | what the site is, how it's made, AI-authorship labeling |
| `/data/` | raw database downloads, fetchable directly as a static API |

`.github/workflows/pages.yml` rebuilds and deploys the site on every push to
`main` (Pages source must be set to **GitHub Actions** in the repo settings).

## Data downloads

`/data/` on the live site publishes:

| File | Contents |
|---|---|
| `signatures.jsonl` | signature database, one JSON record per line (canonical) |
| `signatures.json` / `signatures.csv` | same records as a JSON array / CSV |
| `history.csv` | per-run counts: date, on-site, tracked, new, deactivated |
| `papers.jsonl` | research paper database (canonical) |
| `papers.json` | same records as a JSON array |
| `paper_explainers.jsonl` | AI-authored per-paper explainers (question / approach / findings, append-only) |
| `evidence_table.csv` | the living paper's coded study database |
| `articles.jsonl` | news article database |
| `graph.json` | author network: nodes, co-authorships, stances (feeds `/network/`) |
| `works.jsonl` | seed authors' OpenAlex back-catalog (edge evidence) |
| `stances.jsonl` | per-author stances on the debate claims, with evidence (append-only) |
| `people.jsonl` | researcher profiles: role, bio, links — sourced, append-only |
| `glossary.jsonl` | glossary terms (editorial layer, append-only) |
| `explainers.jsonl` | explainer articles with sources (editorial layer, append-only) |
| `paths.jsonl` | persona learning paths and reading lists (editorial layer, append-only) |
| `claim_notes.jsonl` | per-claim state-of-the-debate notes with sources (append-only) |
| `resources.jsonl` | curated external resource directory (append-only) |

## Monitoring

`.github/workflows/data-freshness.yml` is a dead-man's switch for the
pipelines: every day at 09:30 UTC it runs `site/check_freshness.py`, which
checks seven artifacts and fails the workflow (red badge + owner
notification) when any required one goes stale:

It reads each store's last write time from the Convex backend's public
`/api/status`:

| Check | Max age | |
|---|---|---|
| `data/history.csv` (signature scrape) | 2 days | required |
| `research/data/decisions.csv` (daily paper run) | 2 days | required |
| `news/ASSESSMENT.md` (daily news run) | 3 days | required |
| `network/graph.json` (weekly network rebuild) | 9 days | required |
| `research/paper/state.json` (weekly living-paper run, in git) | 9 days | required |
| `content/data/claim_notes.jsonl` (biweekly claim notes) | 16 days | warn-only until the store exists |

The warn-only check hardens into a real failure automatically once its
store exists. A failing scheduled run makes GitHub notify the repository
owner, so a silently dead pipeline surfaces as a red run instead of quietly
stale data.
