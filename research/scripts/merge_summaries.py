#!/usr/bin/env python3
"""Merge AI-written paper summaries into the research/data/papers.jsonl store (Convex).

Input files contain JSON: a list of {"key": ..., "summary": ...} objects
(as produced by the summarizer agents). Existing non-null summaries are
never overwritten.

Usage: python3 research/scripts/merge_summaries.py summaries1.json [...]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "research" / "data" / "papers.jsonl"
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)


def main():
    updates = {}
    for arg in sys.argv[1:]:
        for item in json.loads(Path(arg).read_text()):
            if item.get("key") and item.get("summary"):
                updates[item["key"]] = item["summary"].strip()

    recs = datastore.read_jsonl(STORE)
    applied = 0
    for r in recs:
        if r["key"] in updates and not r.get("summary"):
            r["summary"] = updates[r["key"]]
            applied += 1
    datastore.write_jsonl(STORE, recs)
    print(f"Applied {applied} summaries ({len(updates)} provided)")


if __name__ == "__main__":
    main()
