#!/usr/bin/env python3
"""Dead-man's switch: fail if any data store has not been updated recently.

The stores live in Convex (scripts/store.py); their last write times come
from the backend's public /api/status (CONVEX_SITE_URL, default production).

Run daily by .github/workflows/data-freshness.yml (after the two daily
pipelines should have finished). A non-zero exit fails the workflow, which
makes GitHub notify the repo owner — so a silently dead pipeline surfaces
as a red run instead of quietly stale data.
"""
import json
import os
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

MAX_AGE_DAYS = 2       # daily pipelines: one missed day is tolerated
PAPER_MAX_AGE_DAYS = 9  # living paper: reported only (no scheduled run updates it)
NETWORK_MAX_AGE_DAYS = 9  # network graph is rebuilt weekly
NEWS_MAX_AGE_DAYS = 3  # daily, but lenient while the news pipeline beds in
CLAIM_NOTES_MAX_AGE_DAYS = 16  # claim notes are refreshed roughly biweekly
TODAY_MAX_AGE_DAYS = 2  # the daily edition (/today/), written by the Render build after each run
ESSENTIALS_MAX_AGE_DAYS = 30  # Essentials sets are refreshed every two weeks
CRUX_NOTES_MAX_AGE_DAYS = 30  # "Why they disagree" notes, refreshed with the claim notes
INDICATORS_MAX_AGE_DAYS = 9  # /indicators/: the daily run rescores them (evidence.jsonl)
CONVEX_MAX_AGE_DAYS = 2  # the Convex mirror syncs on every push to main

ROOT = Path(__file__).resolve().parent.parent
TODAY = datetime.now(timezone.utc).date()
# the production backend's public URL (no secret needed: /api/status reports
# only when each store was last written, never its contents)
DEFAULT_CONVEX_SITE_URL = "https://scintillating-mole-733.eu-west-1.convex.site"


def parse(d):
    return date.fromisoformat(d.strip())


def convex_base():
    return (os.environ.get("CONVEX_SITE_URL", "").strip().rstrip("/")
            or DEFAULT_CONVEX_SITE_URL)


def store_times():
    """{store name: last write date}: the stores live in Convex (scripts/store.py)."""
    base = convex_base()
    try:
        with urllib.request.urlopen(base + "/api/status", timeout=30) as r:
            stores = json.loads(r.read()).get("stores") or {}
    except Exception as e:  # unreachable backend is a failure, not a skip
        sys.exit(f"Data freshness check FAILED: {base}/api/status unreachable ({e})")
    return {name: parse(when[:10]) for name, when in stores.items()}


def last_paper_update():
    # the weekly living-paper session rewrites state.json on every run,
    # including no-op weeks (the living paper is a manuscript kept in git)
    p = ROOT / "research" / "paper" / "state.json"
    if not p.exists():
        return None
    state = json.loads(p.read_text())
    return parse(state["last_run"])


# the public tables the sync fills (convex/schema.ts); Ask and the MCP server read only these
MIRROR_TABLES = ["papers", "articles", "people", "claims", "indicators", "pageDocs"]


def check_convex():
    """--convex: the Convex mirror (search, API, MCP) must have synced recently."""
    base = convex_base()
    try:
        with urllib.request.urlopen(base + "/api/status", timeout=30) as r:
            status = json.loads(r.read())
            last, mirror = status.get("last_sync"), status.get("mirror") or {}
    except Exception as e:  # unreachable backend is a failure, not a skip
        sys.exit(f"Convex mirror check FAILED: {base}/api/status unreachable ({e})")
    if not last:
        sys.exit("Convex mirror check FAILED: no completed sync recorded")
    age = (TODAY - parse(last[:10])).days
    print(f"{'OK' if age <= CONVEX_MAX_AGE_DAYS else 'STALE'}: Convex mirror last synced {last} ({age} day(s) ago)")
    if age > CONVEX_MAX_AGE_DAYS:
        sys.exit(f"Convex mirror check FAILED: last sync {age} days old (max {CONVEX_MAX_AGE_DAYS})")
    # every public table Ask and the MCP server read must be filled by recent syncs
    # (2026-11-09: indicators and the page index were once missing from the mirror)
    failures = []
    for table in MIRROR_TABLES:
        m = mirror.get(table)
        if not m or not m.get("sent"):
            failures.append(f"{table}: no records in recent syncs")
            continue
        t_age = (TODAY - parse(m["synced"][:10])).days
        print(f"{'OK' if t_age <= CONVEX_MAX_AGE_DAYS else 'STALE'}: {table} {m['sent']} records, synced {m['synced']}")
        if t_age > CONVEX_MAX_AGE_DAYS:
            failures.append(f"{table}: last synced {t_age} days ago (max {CONVEX_MAX_AGE_DAYS})")
    if failures:
        sys.exit("Convex mirror check FAILED: " + "; ".join(failures))


def main():
    if "--convex" in sys.argv[1:]:
        return check_convex()
    failures = []
    # (name, last-update date, max age, required): required checks fail when
    # the store has no dated records; optional ones only warn while the
    # store does not exist yet. The optional claim-notes check hardens into
    # a real dead-man's switch automatically once its store exists.
    # each pipeline rewrites one of these stores on every run, even when it
    # found nothing new, so its last write time is when the pipeline last ran
    t = store_times()
    checks = [
        ("signature scrape (data/history.csv)", t.get("data/history.csv"), MAX_AGE_DAYS, True),
        ("paper pipeline (research/data/decisions.csv)", t.get("research/data/decisions.csv"), MAX_AGE_DAYS, True),
        ("news pipeline (news/ASSESSMENT.md)", t.get("news/ASSESSMENT.md"), NEWS_MAX_AGE_DAYS, True),
        ("network graph (network/graph.json)", t.get("network/graph.json"), NETWORK_MAX_AGE_DAYS, True),
        ("claim notes (content/data/claim_notes.jsonl)", t.get("content/data/claim_notes.jsonl"), CLAIM_NOTES_MAX_AGE_DAYS, False),
        ("essentials (content/data/essentials.jsonl)", t.get("content/data/essentials.jsonl"), ESSENTIALS_MAX_AGE_DAYS, False),
        ("crux notes (content/data/crux_notes.jsonl)", t.get("content/data/crux_notes.jsonl"), CRUX_NOTES_MAX_AGE_DAYS, False),
        ("daily edition (content/data/daily_editions.jsonl)", t.get("content/data/daily_editions.jsonl"), TODAY_MAX_AGE_DAYS, False),
        ("summary of the day (content/data/daily_summaries.jsonl)", t.get("content/data/daily_summaries.jsonl"), TODAY_MAX_AGE_DAYS + 1, False),
        ("AI economic indicators (indicators/data/evidence.jsonl)", t.get("indicators/data/evidence.jsonl"), INDICATORS_MAX_AGE_DAYS, False),
    ]
    for name, last, max_age, required in checks:
        if last is None:
            if required:
                failures.append(f"{name}: no dated records found")
            else:
                print(f"SKIP: {name} not present yet (warn only — "
                      f"hardens once the store exists)")
            continue
        age = (TODAY - last).days
        status = "OK" if age <= max_age else "STALE"
        print(f"{status}: {name} last updated {last} ({age} day(s) ago)")
        if age > max_age:
            failures.append(f"{name}: last update {last} is {age} days old (max {max_age})")

    # the living paper is a hand-run manuscript in git: no scheduled session
    # updates it, so its age is reported but never fails the check
    last = last_paper_update()
    if last is not None:
        age = (TODAY - last).days
        status = "OK" if age <= PAPER_MAX_AGE_DAYS else "NOTE"
        print(f"{status}: living paper (research/paper/state.json) last updated "
              f"{last} ({age} day(s) ago; not scheduled, reported only)")

    if failures:
        print("\nData freshness check FAILED — the daily pipeline(s) may be dead:", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        sys.exit(1)
    print("\nAll databases fresh.")


if __name__ == "__main__":
    main()
