#!/usr/bin/env python3
"""Build research/seeds.json from the signature store.

Extracts seed institutions (affiliations with >= MIN_UNI_COUNT academic
signatories) and seed authors (featured academics) from
data/signatures.jsonl. The collector matches these names against paper
authorships to boost relevance — no external API calls needed here.

Re-run after the signature list grows (e.g. weekly).
"""
import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SIGNATURES = ROOT / "data" / "signatures.jsonl"
SEEDS = ROOT / "research" / "seeds.json"

MIN_UNI_COUNT = 3  # affiliations with >= this many academic signatories become seed institutions


def norm_affiliation(aff):
    """First/primary affiliation, lightly normalized."""
    return re.split(r"\s+(?:and|&)\s+|,|;", aff)[0].strip()


def main():
    unis = {}
    authors = []
    seen_names = set()
    with open(SIGNATURES) as f:
        for line in f:
            r = json.loads(line)
            if r.get("category") != "Academia" or not r.get("active"):
                continue
            uni = norm_affiliation(r["affiliation"])
            unis[uni] = unis.get(uni, 0) + 1
            if r.get("source") == "featured" and r["name"] not in seen_names:
                seen_names.add(r["name"])
                authors.append({"name": r["name"], "affiliation": r["affiliation"]})

    institutions = [
        {"name": u, "signatories": c}
        for u, c in sorted(unis.items(), key=lambda kv: -kv[1])
        if c >= MIN_UNI_COUNT
    ]

    seeds = {
        "generated": time.strftime("%Y-%m-%d"),
        "institutions": institutions,
        "authors": authors,
    }
    SEEDS.write_text(json.dumps(seeds, indent=1, ensure_ascii=False) + "\n")
    print(f"Wrote {SEEDS}: {len(institutions)} institutions, {len(authors)} authors")


if __name__ == "__main__":
    main()
