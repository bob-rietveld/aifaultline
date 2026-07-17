# Changelog — living paper

One entry per version, newest first. Versions are bumped by the weekly update
session only when the paper's content changes (new studies, corrected figures,
provenance changes); no-op weeks do not bump the version.

## v1.1 — 2026-07-17 (bootstrap as a living paper)

- Converted the paper into a living document maintained in this repository:
  source of record is `paper.qmd` (rendered to HTML by CI), backed by
  `evidence_table.csv` as the single source of truth for every statistic,
  table, and figure.
- `evidence_table.csv` regenerated from the original review session's coding
  database (`original/coded.json`, 106 screened arXiv records → 61 included)
  plus the 8 landmark supplementary works of Section III.B — reproducing the
  original 69-study corpus exactly (strands: 17 micro-experimental,
  17 micro-observational, 14 macro-projection, 1 macro-observational,
  19 theory/foundational, 1 review).
- `screening.jsonl` seeded with all 106 original screening decisions
  (61 include / 45 exclude, with reasons), so the weekly loop never re-screens
  papers the original review already assessed.
- The 14 quantified micro effects reproduce the paper's reported distribution
  (median 30, mean 31, IQR 13–39, range 2.4–87).
- Added Section III.D "The broader literature landscape" with supplementary
  data on an 884-paper collection (`data/*.csv`: theme composition, pre/post-
  ChatGPT shift, most-cited works, notable authors, curated-list coverage).
- Added Section III.E "Living-paper protocol" describing the weekly update
  loop (see RUNBOOK.md).
- Figures regenerated as SVG from the evidence table and landscape data by
  `research/scripts/paper_stats.py` (previously static PNGs).
- References converted to a bibliography (`references.bib`) with resolved
  citations.
- Originals archived under `original/` (2025 HTML source incl. the Cunningham
  forecast-landscape revision, PDF export, coding database, raw retrieval).
- Provenance: all 8 landmark entries verified against OpenAlex records or the
  publishers' report pages (source column now `verified:2026-07-17` for all).
  Every headline figure matched its source. Material findings:
  - Dell'Acqua et al. (2023) has since been published in *Organization
    Science* (2026), doi:10.1287/orsc.2025.21838 (was: HBS WP 24-013).
  - Cui et al. (2024) has since been published in *Management Science*
    (2026), doi:10.1287/mnsc.2025.00535 (was: NBER/SSRN WP).
  - Brynjolfsson, Li & Raymond: published QJE version reports +15% (the
    figure used here); the 2023 NBER WP version reported +14%.
  - Citation counts recorded from OpenAlex (e.g. Noy & Zhang 1,430; BLR
    593 on the QJE record; Dell'Acqua 714 on the SSRN record).
  - Goldman Sachs (~7% global GDP / +1.5pp/yr) and McKinsey (0.1–0.6pp/yr)
    verified against the publishers' own report pages; neither is indexed in
    OpenAlex.
  - Section III.B rewritten to reflect the resolved caveat.

## v1.0 — 2025 (original)

- Original automated meta-overview ("This version: 2025"), prepared in a
  single research session: 263 retrieved records → 106 screened → 61 included
  + 8 landmark supplements = 69 coded studies. Published as PDF/HTML only; no
  maintained source. A later revision of the original added the Cunningham
  (2025) forecast-landscape material (bimodal Figure 2, fifth reconciliation
  wedge in Section VI).
