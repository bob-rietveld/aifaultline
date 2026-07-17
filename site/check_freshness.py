#!/usr/bin/env python3
"""Dead-man's switch: fail if either database has not been updated recently.

Run daily by .github/workflows/data-freshness.yml (after the two daily
pipelines should have finished). A non-zero exit fails the workflow, which
makes GitHub notify the repo owner — so a silently dead pipeline surfaces
as a red run instead of quietly stale data.
"""
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

MAX_AGE_DAYS = 2  # one missed day is tolerated; two is an alert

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


def main():
    failures = []
    checks = [
        ("signature scrape (data/history.csv)", last_signature_run()),
        ("paper collection (research/data/papers.jsonl)", last_paper_collection()),
    ]
    for name, last in checks:
        if last is None:
            failures.append(f"{name}: no dated records found")
            continue
        age = (TODAY - last).days
        status = "OK" if age <= MAX_AGE_DAYS else "STALE"
        print(f"{status}: {name} last updated {last} ({age} day(s) ago)")
        if age > MAX_AGE_DAYS:
            failures.append(f"{name}: last update {last} is {age} days old (max {MAX_AGE_DAYS})")

    if failures:
        print("\nData freshness check FAILED — the daily pipeline(s) may be dead:", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        sys.exit(1)
    print("\nAll databases fresh.")


if __name__ == "__main__":
    main()
