#!/usr/bin/env python3
"""Merge AI-classified author stances into network/data/stances.jsonl.

Input files contain JSON: a list of stance objects
  {"author_id", "claim", "stance", "confidence", "rationale", "evidence"}
where evidence is a non-empty list of items, each either
  {"paper_key": "<key in works.jsonl or papers.jsonl>"} or
  {"quote": "...", "url": "https://..."}.

Validation is strict by design (fixed taxonomy — see network/PLAN.md):
unknown claims, stance values, confidences, or evidence-free non-unknown
stances are rejected. The store is append-only and dated; re-classifying
an (author, claim) appends a new record and the latest one wins at export,
so stances can be revised as authors publish, with history kept.

Usage: python3 network/scripts/merge_stances.py stances1.json [...]
"""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "network" / "data" / "stances.jsonl"

sys.path.insert(0, str(ROOT / "network" / "scripts"))
from build_network import CLAIMS, STANCE_VALUES  # noqa: E402

CONFIDENCES = ["high", "medium", "low"]


def known_paper_keys():
    keys = set()
    for path in [ROOT / "network" / "data" / "works.jsonl",
                 ROOT / "research" / "data" / "papers.jsonl"]:
        if path.exists():
            with open(path, encoding="utf-8") as f:
                for line in f:
                    keys.add(json.loads(line)["key"])
    return keys


def valid_author_ids():
    path = ROOT / "network" / "data" / "authors.jsonl"
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return {json.loads(line)["id"] for line in f if line.strip()}


def validate(rec, paper_keys, author_ids, errors):
    where = f"{rec.get('author_id', '?')}/{rec.get('claim', '?')}"
    if rec.get("claim") not in CLAIMS:
        errors.append(f"{where}: unknown claim")
        return None
    if rec.get("stance") not in STANCE_VALUES:
        errors.append(f"{where}: invalid stance {rec.get('stance')!r}")
        return None
    if rec.get("confidence") not in CONFIDENCES:
        errors.append(f"{where}: invalid confidence {rec.get('confidence')!r}")
        return None
    if author_ids is not None and rec.get("author_id") not in author_ids:
        errors.append(f"{where}: author_id not in authors.jsonl")
        return None
    if not (rec.get("rationale") or "").strip():
        errors.append(f"{where}: empty rationale")
        return None

    evidence = rec.get("evidence") or []
    if rec["stance"] != "unknown":
        if not evidence:
            errors.append(f"{where}: non-unknown stance requires evidence")
            return None
        for ev in evidence:
            if "paper_key" in ev:
                if ev["paper_key"] not in paper_keys:
                    errors.append(f"{where}: unknown paper_key {ev['paper_key']!r}")
                    return None
            elif "quote" in ev:
                if not (ev.get("url") or "").startswith("http"):
                    errors.append(f"{where}: quote evidence needs a url")
                    return None
            else:
                errors.append(f"{where}: evidence item needs paper_key or quote+url")
                return None
    return {
        "author_id": rec["author_id"],
        "claim": rec["claim"],
        "stance": rec["stance"],
        "confidence": rec["confidence"],
        "rationale": rec["rationale"].strip(),
        "evidence": evidence,
        "classified": date.today().isoformat(),
    }


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: merge_stances.py stances1.json [...]")
    paper_keys = known_paper_keys()
    author_ids = valid_author_ids()

    incoming, errors = [], []
    for arg in sys.argv[1:]:
        for rec in json.loads(Path(arg).read_text()):
            v = validate(rec, paper_keys, author_ids, errors)
            if v:
                incoming.append(v)

    if errors:
        print(f"Rejected {len(errors)} records:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)

    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(STORE, "a", encoding="utf-8") as f:
        for rec in incoming:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"Appended {len(incoming)} stance records "
          f"({len(errors)} rejected) → {STORE.name}")
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
