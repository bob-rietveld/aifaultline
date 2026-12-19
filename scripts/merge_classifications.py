#!/usr/bin/env python3
"""Merge classification results into the data/signatures.jsonl store (Convex).

Input: one or more JSON files, each a list of objects:
  {"id": "<record id>", "category": "<category>", "country": "<country>"}

Allowed categories are validated so the store stays consistent across daily
runs. Country should be the common English name of the country where the
affiliation is primarily based (e.g. "United States"), or "Unknown".

Usage: python3 scripts/merge_classifications.py file1.json [file2.json ...]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)
STORE = os.path.join(ROOT, "data", "signatures.jsonl")

CATEGORIES = {
    "Academia",
    "Industry",
    "Nonprofit",
    "Government",
    "Independent",
    "Student",
    "Retired",
    "Unknown",
}


def main():
    files = sys.argv[1:]
    if not files:
        sys.exit(__doc__)

    updates = {}
    errors = []
    for path in files:
        with open(path) as f:
            for item in json.load(f):
                cat = (item.get("category") or "").strip()
                country = (item.get("country") or "").strip() or "Unknown"
                if cat not in CATEGORIES:
                    errors.append(f"{path}: id={item.get('id')} invalid category {cat!r}")
                    continue
                updates[item["id"]] = (cat, country)

    records = datastore.read_jsonl(STORE)
    applied = 0
    for rec in records:
        if rec["id"] in updates:
            rec["category"], rec["country"] = updates[rec["id"]]
            applied += 1

    datastore.write_jsonl(STORE, records)

    still_pending = sum(1 for r in records if not r.get("category"))
    print(f"applied={applied} of {len(updates)} updates; still_pending={still_pending}")
    for e in errors:
        print("WARN:", e, file=sys.stderr)


if __name__ == "__main__":
    main()
