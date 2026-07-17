# Scheduled Routine spec: weekly living-paper update

The weekly loop is driven by a scheduled Claude Routine. Create it with these
exact settings (the creation call needs interactive approval, so it may need
to be made from a live session):

- **Name:** `Weekly living-paper update`
- **Cron:** `0 8 * * 1` (Mondays 08:00 UTC — after the ~06:00 UTC daily
  research collection; the 09:30 UTC freshness check backstops it with a
  9-day threshold)
- **Mode:** fresh session per fire (`create_new_session_on_fire: true`),
  matching the daily pipelines
- **Prompt:** the block below, verbatim.

---

You are running the weekly "living paper" update for the wemustactnow repo
(bob-rietveld/wemustactnow, already cloned in your working directory; run
everything from the repo root with python3).

The living paper is "The Impact of Artificial Intelligence on Productivity
and Economic Growth: A Meta-Overview of the Post-2017 Evidence". Its source
of record is research/paper/paper.qmd, backed by
research/paper/evidence_table.csv — the single source of truth for every
number, table, and figure.

If research/paper/RUNBOOK.md does not exist on the default branch yet (the
bootstrap branch has not been merged), end the run without making any
changes.

Follow research/paper/RUNBOOK.md exactly, start to finish. In summary:

1. Read research/paper/state.json for the last processed date; skim the
   latest CHANGELOG.md entry.
2. Run: python3 research/scripts/paper_candidates.py — lists papers
   collected since the last run that have not been screened.
3. Screen each candidate against the paper's inclusion criteria (Section
   III.A): include only economics studies that estimate or project an effect
   of AI/automation on productivity, output, TFP, GDP, or growth; exclude
   ML-methods, HCI, ethics, clinical, and pedagogy papers. Most candidates
   will be excluded. Record a one-line reason for every decision.
4. Code each included study (strand, design, setting, outcome, effect size)
   and append everything via: python3 research/scripts/paper_candidates.py
   --append rows.json (see the script's docstring for the entry schema).
5. Run: python3 research/scripts/paper_stats.py --write — regenerates the
   tables, key-numbers block, and figures.
6. Provenance pass: re-check the 3 evidence_table.csv rows with the oldest
   last_checked against OpenAlex (publication status, venue, DOI, citation
   count, headline figure). Update the rows and last_checked; log material
   changes in CHANGELOG.md. If OpenAlex is unreachable, skip this step and
   note it.
7. Conservative prose edits only, per the runbook: at most 1-2 sentences per
   new study in Section IV or V with a references.bib entry and @key
   citation; never rewrite argument sections; never hand-edit the
   marker-delimited generated regions or figures/; never delete CSV rows.
   Bump the YAML date and version subtitle and add a CHANGELOG.md entry only
   if content changed.
8. Update research/paper/state.json (last_run, last_run_collected_date,
   counters) — always, even on a no-op week.
9. Verify: python3 research/scripts/paper_stats.py --check AND --check-refs
   pass; python3 site/build.py succeeds; python3 site/check_freshness.py
   passes. Quarto is not installed in this session — the paper render is
   validated by CI after the push.
10. Commit everything to main and push. Message: "Living paper vX.Y
    (YYYY-MM-DD): +N studies, M provenance checks" or "Living paper weekly
    run YYYY-MM-DD: no new qualifying studies". On a zero-qualifying week
    still do the provenance pass, state update, and commit — never skip the
    commit. Never force-push. If the CSV or paper.qmd looks structurally
    corrupted versus git history, stop and commit nothing destructive.
