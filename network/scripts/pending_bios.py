#!/usr/bin/env python3
"""Emit graph authors that still need a profile bio (JSON, for the AI loop).

Part of the pending/merge pattern (see CLAUDE.md): this script never calls an
LLM. It ranks the nodes of network/graph.json and prints the top authors that
do not yet have a record in network/data/people.jsonl, so the scheduled
Claude session can write documented-facts-only bios and feed them back
through merge_bios.py.

Ranking: authors with coded stances first, then signatories, then by number
of works — i.e. the people most visible on the /network/ and /people/ pages
get profiles first.

Usage: python3 network/scripts/pending_bios.py [--limit N]
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
GRAPH = ROOT / "network" / "graph.json"
PEOPLE = ROOT / "network" / "data" / "people.jsonl"


def existing_author_ids():
    """author_ids already profiled (latest record per author wins)."""
    if not PEOPLE.exists():
        return set()
    latest = {}
    with open(PEOPLE, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rec = json.loads(line)
                latest[rec["author_id"]] = rec
    return set(latest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=10,
                    help="max authors to emit (default 10)")
    args = ap.parse_args()

    graph = json.loads(GRAPH.read_text(encoding="utf-8"))
    have = existing_author_ids()

    candidates = [n for n in graph["nodes"] if n["id"] not in have]
    candidates.sort(key=lambda n: (
        -int(bool(n.get("stances"))),   # stance-coded authors first
        -int(bool(n.get("sig"))),       # then signatories
        -(n.get("works") or 0),         # then by catalog size
        n["id"],
    ))

    out = [{
        "author_id": n["id"],
        "name": n["name"],
        "inst": n.get("inst"),
        "sig": bool(n.get("sig")),
        "works": n.get("works") or 0,
        "cites": n.get("cites") or 0,
        "stances_present": bool(n.get("stances")),
    } for n in candidates[:args.limit]]

    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
