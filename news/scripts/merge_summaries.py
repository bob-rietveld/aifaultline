#!/usr/bin/env python3
"""Merge AI-written article summaries into news/data/articles.jsonl.

Input files contain JSON: a list of objects
    {"key": ..., "summary": ..., "topic"?: ..., "region"?: ...}
as produced by the summarizer agents. Existing non-null summaries are never
overwritten. `topic` and `region` are optional corrections to the collector's
keyword guess and are validated against the frozen enums — invalid values
reject the whole run so taxonomy drift can't creep into the store.

Usage: python3 news/scripts/merge_summaries.py summaries1.json [...]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "news" / "data" / "articles.jsonl"
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)

TOPICS = {
    "Jobs & Labor", "Policy & Regulation", "Economy & Growth",
    "Business & Industry", "Inequality & Society", "Other",
}
REGIONS = {"us", "eu", "global"}


def main():
    updates, errors = {}, []
    for arg in sys.argv[1:]:
        for item in json.loads(Path(arg).read_text()):
            key, summary = item.get("key"), item.get("summary")
            if not (key and summary):
                continue
            topic, region = item.get("topic"), item.get("region")
            if topic is not None and topic not in TOPICS:
                errors.append(f"{key}: invalid topic {topic!r}")
            if region is not None and region not in REGIONS:
                errors.append(f"{key}: invalid region {region!r}")
            updates[key] = (summary.strip(), topic, region)
    if errors:
        print("Rejected — invalid enum values:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    recs = datastore.read_jsonl(STORE)
    applied = corrections = 0
    for r in recs:
        if r["key"] not in updates:
            continue
        summary, topic, region = updates[r["key"]]
        if not r.get("summary"):
            r["summary"] = summary
            applied += 1
        if topic and topic != r["topic"]:
            r["topic"] = topic
            corrections += 1
        if region and region != r["region"]:
            r["region"] = region
            corrections += 1
    datastore.write_jsonl(STORE, recs)
    print(f"Applied {applied} summaries ({len(updates)} provided, "
          f"{corrections} corrections)")


if __name__ == "__main__":
    main()
