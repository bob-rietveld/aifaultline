#!/usr/bin/env python3
"""Dead-man's switch: fail if either database has not been updated recently.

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
PAPER_MAX_AGE_DAYS = 9  # weekly living-paper run: tolerates one slipped Monday
NETWORK_MAX_AGE_DAYS = 9  # network graph is rebuilt weekly
NEWS_MAX_AGE_DAYS = 3  # daily, but lenient while the news pipeline beds in
CLAIM_NOTES_MAX_AGE_DAYS = 16  # claim notes are refreshed roughly biweekly
CONVEX_MAX_AGE_DAYS = 2  # the Convex mirror syncs on every push to main

ROOT = Path(__file__).resolve().parent.parent
TODAY = datetime.now(timezone.utc).date()


def parse(d):
    return date.fromisoformat(d.strip())


def last_signature_run():
    # history.csv gains one row per scraper run; the last row's date is the
    # most recent time the signature pipeline actually ran.
    rows = (ROOT / "data" / "history.csv").read_text().strip().splitlines()
    return parse(rows[-1].split(",")[0])


def last_paper_collection():
    newest = None
    with open(ROOT / "research" / "data" / "papers.jsonl", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line).get("collected")
            if d and (newest is None or d > newest):
                newest = d
    return parse(newest) if newest else None


def last_news_collection():
    p = ROOT / "news" / "data" / "articles.jsonl"
    if not p.exists():
        return None
    newest = None
    with open(p, encoding="utf-8") as f:
        for line in f:
            d = json.loads(line).get("collected")
            if d and (newest is None or d > newest):
                newest = d
    return parse(newest) if newest else None


def last_network_build():
    p = ROOT / "network" / "graph.json"
    if not p.exists():
        return None
    return parse(json.loads(p.read_text())["generated"])

def last_paper_update():
    # the weekly living-paper session rewrites state.json on every run,
    # including no-op weeks
    p = ROOT / "research" / "paper" / "state.json"
    if not p.exists():
        return None
    state = json.loads(p.read_text())
    return parse(state["last_run"])


def last_claim_notes_update():
    # content/data/claim_notes.jsonl is an append-only store of dated claim
    # notes; the newest "updated" date is the last time the content pipeline
    # actually refreshed them.
    p = ROOT / "content" / "data" / "claim_notes.jsonl"
    if not p.exists():
        return None
    newest = None
    with open(p, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            d = rec.get("updated") or rec.get("added")
            if d and (newest is None or d > newest):
                newest = d
    return parse(newest) if newest else None


def check_convex():
    """--convex: the Convex mirror (search, API, MCP) must have synced recently.
    Skips with a notice until CONVEX_SITE_URL is configured."""
    base = os.environ.get("CONVEX_SITE_URL", "").strip().rstrip("/")
    if not base:
        print("SKIP: Convex mirror not configured (CONVEX_SITE_URL unset)")
        return
    try:
        with urllib.request.urlopen(base + "/api/status", timeout=30) as r:
            last = json.loads(r.read()).get("last_sync")
    except Exception as e:  # unreachable backend is a failure, not a skip
        sys.exit(f"Convex mirror check FAILED: {base}/api/status unreachable ({e})")
    if not last:
        sys.exit("Convex mirror check FAILED: no completed sync recorded")
    age = (TODAY - parse(last[:10])).days
    print(f"{'OK' if age <= CONVEX_MAX_AGE_DAYS else 'STALE'}: Convex mirror last synced {last} ({age} day(s) ago)")
    if age > CONVEX_MAX_AGE_DAYS:
        sys.exit(f"Convex mirror check FAILED: last sync {age} days old (max {CONVEX_MAX_AGE_DAYS})")


def main():
    if "--convex" in sys.argv[1:]:
        return check_convex()
    failures = []
    # (name, last-update date, max age, required): required checks fail when
    # the store has no dated records; optional ones only warn while the
    # store does not exist yet. The optional claim-notes check hardens into
    # a real dead-man's switch automatically once its store exists.
    checks = [
        ("signature scrape (data/history.csv)", last_signature_run(), MAX_AGE_DAYS, True),
        ("paper collection (research/data/papers.jsonl)", last_paper_collection(), MAX_AGE_DAYS, True),
        ("news collection (news/data/articles.jsonl)", last_news_collection(), NEWS_MAX_AGE_DAYS, True),
        ("network graph (network/graph.json)", last_network_build(), NETWORK_MAX_AGE_DAYS, True),
        ("living paper (research/paper/state.json)", last_paper_update(), PAPER_MAX_AGE_DAYS, True),
        ("claim notes (content/data/claim_notes.jsonl)", last_claim_notes_update(), CLAIM_NOTES_MAX_AGE_DAYS, False),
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

    if failures:
        print("\nData freshness check FAILED — the daily pipeline(s) may be dead:", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        sys.exit(1)
    print("\nAll databases fresh.")


if __name__ == "__main__":
    main()
