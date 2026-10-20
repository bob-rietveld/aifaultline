#!/usr/bin/env python3
"""Merge AI-authored relevance screens into research/data/paper_screens.jsonl.

Input files contain JSON: a list of records
  {"key", "verdict": "in" | "out", "reason"}
authored by the scheduled Claude session from a paper's title and abstract
(emitted by `assess.py --pending-screens`). The question is narrow: is this
paper about AI (or automation) AND its economic effects — productivity,
work and jobs, wages and inequality, growth, firms and markets, or the
policy that governs them? "out" covers papers that are not about AI at all,
AI/CS work with no economic outcome, and records that are not papers
(peer-review reports, book front matter, editorials). This script only
validates and appends; `assess.py` applies the verdict at the publish gate.

Validation is strict: the key must exist in papers.jsonl, the verdict is a
frozen enum, and the reason is plain text, length-capped, and passes the
same characterization / hype deny-list as the explainers. A file with ANY
invalid record is rejected whole.

Append-only and dated: re-screening a key appends a new record and the
latest wins at read time; "added" is preserved, "updated" is stamped today,
and every record is labeled "ai_generated": true.

Usage:
  python3 research/scripts/merge_screens.py <screens.json ...>
"""
import json
import sys
from datetime import date
from pathlib import Path

from assess import SCREENS as STORE, SCREEN_VERDICTS, load_papers
from merge_explainers import DENY_RE, MARKUP_RE

MAX_REASON = 200
FIELDS = ["key", "verdict", "reason"]


def load_latest():
    latest = {}
    if STORE.exists():
        with open(STORE, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    latest[rec.get("key")] = rec
    return latest


def validate(rec, valid_keys, where, errors):
    ok = True
    key = rec.get("key")
    if not (isinstance(key, str) and key.strip()):
        errors.append(f"{where}: key must be a non-empty string")
        return False
    if key not in valid_keys:
        errors.append(f"{where}: key {key!r} not in papers.jsonl")
        ok = False
    if rec.get("verdict") not in SCREEN_VERDICTS:
        errors.append(f"{where}: verdict must be one of {', '.join(SCREEN_VERDICTS)}")
        ok = False
    r = rec.get("reason")
    if not (isinstance(r, str) and r.strip()):
        errors.append(f"{where}: reason must be a non-empty string")
        return False
    r = r.strip()
    if len(r) > MAX_REASON:
        errors.append(f"{where}: reason exceeds {MAX_REASON} chars ({len(r)})")
        ok = False
    if MARKUP_RE.search(r):
        errors.append(f"{where}: reason must be plain text — no markdown, HTML, or links")
        ok = False
    m = DENY_RE.search(r)
    if m:
        errors.append(f"{where}: reason contains deny-listed term {m.group(0)!r} — "
                      "say what the paper is about, don't characterize it")
        ok = False
    return ok


def main(argv):
    if not argv:
        sys.exit("usage: merge_screens.py <screens.json ...>")

    valid_keys = {p["key"] for p in load_papers()}
    incoming, errors, seen = [], [], set()
    for arg in argv:
        try:
            records = json.loads(Path(arg).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            sys.exit(f"cannot read {arg}: {e}")
        if not isinstance(records, list):
            sys.exit(f"{arg}: expected a JSON list of records")
        for rec in records:
            if not isinstance(rec, dict):
                errors.append(f"{Path(arg).name}: record is not an object")
                continue
            where = f"{Path(arg).name}: {rec.get('key', '?')}"
            if rec.get("key") in seen:
                errors.append(f"{where}: duplicate key in input")
                continue
            seen.add(rec.get("key"))
            if validate(rec, valid_keys, where, errors):
                incoming.append(rec)

    if errors:
        print(f"Rejected — {len(errors)} problems, nothing appended:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    existing = load_latest()
    today = date.today().isoformat()
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(STORE, "a", encoding="utf-8") as f:
        for rec in incoming:
            out = {k: rec[k].strip() for k in FIELDS}
            prior = existing.get(out["key"])
            out["added"] = prior["added"] if prior else today
            out["updated"] = today
            out["ai_generated"] = True
            f.write(json.dumps(out, ensure_ascii=False) + "\n")
    n_out = sum(1 for r in incoming if r["verdict"] == "out")
    print(f"Appended {len(incoming)} relevance screens ({len(incoming) - n_out} in, "
          f"{n_out} out) → {STORE.name}")


if __name__ == "__main__":
    main(sys.argv[1:])
