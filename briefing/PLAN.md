# Weekly briefing

> **Storage (2026-10-20):** every data path in this plan (`*.jsonl`, `*.csv`, `graph.json`, digests, reports) is now a store *name* in Convex, read and written through `scripts/store.py`; nothing is written to files in the repo. See `CLAUDE.md`, "Data stores".

## Purpose

A weekly, human-paced "stay up to date" layer above the daily digests. The
daily research and news digests are complete but high-volume; the briefing
compresses one ISO week into a single page a layperson can read in a few
minutes: a short narrative lede, three "worth your time" picks, and the
week's raw material (new research, news, signature delta, stance updates).
Rendered at `/briefing/` by the site build from `briefing/briefings/*.md`.

Voice: neutral field guide. The lede summarizes what happened and what the
evidence says — it cites, it does not advocate.

## Commands (weekly Routine step, after the daily pipelines)

```bash
python3 briefing/scripts/build_briefing.py --pending   # assemble sections,
    # print the week's material as JSON for the lede-writing session
# → the Claude session writes lede.json (schema below), then:
python3 briefing/scripts/merge_briefing.py lede.json   # validate + fill lede
```

`build_briefing.py` computes "today" at runtime; pass `--date YYYY-MM-DD`
to rebuild a past week reproducibly. It writes/updates
`briefing/briefings/YYYY-WW.md` with a `<!-- lede: pending -->` marker and
one section per non-empty stream:

- **New research** — papers collected this week
  (`research/data/papers.jsonl`), score-sorted, top 10.
- **In the news** — articles collected this week
  (`news/data/articles.jsonl`), score-sorted, top 10.
- **Signatures** — this week's `data/history.csv` rows: total tracked,
  new, deactivated.
- **Stance updates** — `network/data/stances.jsonl` records classified
  this week, grouped by author.

## Lede schema (merge_briefing.py input)

```
{"week": "2026-W29",
 "lede_md": "...",     # <= 320 words; markdown subset only — paragraphs,
                       # bold/italic, links, lists, blockquotes; no
                       # headings, tables, code fences, or raw HTML
 "picks": [            # at most 3
   {"kind": "paper" | "news",
    "ref": <key in papers.jsonl / articles.jsonl — must exist>,
    "why": "one line, plain language"}]}
```

The merge validates everything above and replaces the pending marker with
the lede plus a "**Worth your time:**" list of linked picks, wrapped in
`<!-- lede:start -->` / `<!-- lede:end -->` markers. Re-merging replaces
the lede block; re-running `build_briefing.py` regenerates the sections
but preserves a merged lede.

## Generated-artifact exception

Briefing files are **generated artifacts**, like `report/` and
`network/graph.json` — `merge_briefing.py` updates them in place. This is
a deliberate, documented exception to the append-only rule, which applies
to the underlying *stores* (papers, articles, signatures, stances); those
are never touched by the briefing scripts. History is preserved anyway:
one file per week, and every fact in a briefing traces back to dated
records in the stores.

## Freshness

`site/check_freshness.py` fails the daily freshness workflow if the newest
`briefing/briefings/*.md` week is more than 9 days old (weekly cadence,
one slipped week tolerated). The check skips with a warning while the
directory does not exist yet.
