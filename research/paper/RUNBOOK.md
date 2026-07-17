# Runbook: weekly living-paper update

Followed start-to-finish by the weekly scheduled agent session (Mondays
08:00 UTC, fresh session per run). The daily research pipeline has already
collected new papers into `research/data/papers.jsonl` by then.

Ground rules before anything else:

- `evidence_table.csv` is the single source of truth. Every number, table,
  and figure in `paper.qmd` is generated from it by
  `research/scripts/paper_stats.py --write`. **Never** hand-edit the
  marker-delimited regions (`<!-- stats/table1/table2/landscape:begin/end -->`)
  or anything in `figures/`.
- **Never** delete or rewrite existing rows of `evidence_table.csv` by hand;
  append via `paper_candidates.py --append`. Provenance re-checks (step 6) are
  the only in-place edits, limited to `cited_by`, `venue`,
  `publication_status`, `doi`, `url`, `source`, `provenance_note`,
  `last_checked`.
- **Never** force-push. If the CSV or `paper.qmd` looks structurally wrong
  versus `git log`/HEAD (missing markers, truncated CSV, merge scars): stop,
  commit nothing destructive, and leave a clear note in the commit message
  and CHANGELOG.

## 1. Orient

Read `research/paper/state.json` (note `last_run_collected_date`) and the
latest entry of `research/paper/CHANGELOG.md`.

## 2. List candidates

```bash
python3 research/scripts/paper_candidates.py
```

Emits new, unscreened, prefiltered papers collected since the last run.
Expect roughly 20–150 candidates from a week of collection; typically 0–3
will qualify.

## 3. Screen

Apply the paper's inclusion criteria (Section III.A) to each candidate from
title + abstract; open the paper's URL only when the abstract is ambiguous:

> Include only economics studies that **estimate or project an effect of AI
> or automation on productivity, output, TFP, GDP, or growth.** Exclude pure
> machine-learning/methods, HCI, ethics, clinical, and pedagogy papers, and
> labor-market studies with no productivity/output outcome.

Most candidates will be excluded. Every decision — include and exclude —
gets a one-line reason.

## 4. Code and append

For each included study, produce a coding entry (strand, design, setting,
outcome, effect_summary; `effect_pct` only when the study reports a single
primary percentage productivity effect; `macro_pp_low`/`macro_pp_high` only
for annual-pp aggregate projections). Write all decisions to a JSON list and
append:

```bash
python3 research/scripts/paper_candidates.py --append rows.json
```

The script validates fields, fills bookkeeping columns, and refuses
duplicates. See its docstring for the entry schema.

## 5. Regenerate

```bash
python3 research/scripts/paper_stats.py --write
```

## 6. Provenance pass (3 rows per week)

Pick the 3 `evidence_table.csv` rows with the oldest `last_checked`,
prioritizing (a) any row whose `source` is not yet `verified:*`, then (b)
preprints/working papers. For each, query OpenAlex (works search by DOI or
title, keyless, same User-Agent convention as `collect.py`):

- update `cited_by`;
- detect journal publication (venue/status change — e.g. an arXiv preprint
  or NBER WP now in a journal): update `venue`, `publication_status`, `doi`,
  `url`;
- re-confirm the headline effect against the abstract where it appears;
- set `last_checked`; material changes get a CHANGELOG line and, if a
  headline figure changed, a correction in the table via `effect_summary`.

If OpenAlex is unreachable, skip this step, note it in the CHANGELOG, and
continue.

## 7. Prose edits (conservative)

- At most 1–2 sentences per newly included study, added where it belongs in
  Section IV (micro) or V (macro), with a `references.bib` entry and `@key`
  citation.
- Do not rewrite the argument sections (II, VI–IX) unless a new study
  directly contradicts a specific claim; then change the minimum and log it.
- If the corpus stats shifted (e.g. micro median moved), update the
  approximate numbers spoken in prose (abstract, Sections I/IV) to stay
  consistent with the generated stats block.
- Bump the `date` in the YAML front matter and the version in the subtitle
  (`v1.2`, `v1.3`, …) and `state.json`; add a CHANGELOG entry: date, studies
  added with one-liners, stats deltas ("micro median unchanged at 30%; n
  14→15"), provenance checks performed.

## 8. Verify

```bash
python3 research/scripts/paper_stats.py --check       # no drift
python3 research/scripts/paper_stats.py --check-refs  # citations resolve
python3 site/build.py                                 # site still builds
python3 site/check_freshness.py                       # freshness green
```

Quarto is not installed in agent sessions; the paper page render is
validated by CI after the push (a failed render = red "Deploy site to GitHub
Pages" workflow, which notifies the owner).

## 9. Update state

Set `last_run` (today) and `last_run_collected_date` (max `collected` value
among candidates processed, or today if none) and bump the counters in
`research/paper/state.json`.

## 10. Commit and push (to main)

```
Living paper v1.2 (2026-07-24): +2 studies, 3 provenance checks
```

or, when nothing qualified:

```
Living paper weekly run 2026-07-24: no new qualifying studies
```

Push to main; the Pages workflow rebuilds and deploys the site including the
Quarto-rendered paper page.

## Zero-new-papers week

Still run steps 6, 8, 9, 10 — the provenance pass and `state.json` always
change, which keeps the freshness dead-man's switch green and the run
auditable. Do **not** bump the paper version or edit prose on a no-op week.
