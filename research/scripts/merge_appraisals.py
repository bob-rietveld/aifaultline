#!/usr/bin/env python3
"""Merge AI-authored paper appraisals into research/data/paper_appraisals.jsonl.

Input files contain JSON: a list of records
  {"key", "design", "identification", "sample", "transparency",
   "generalizability", "relevance", "decision_relevance", "red_flags",
   "rationale"}
authored by the scheduled Claude session from a paper's abstract (emitted by
`assess.py --pending-appraisals`). This script only validates and appends;
`assess.py` turns the appraisal into the validity / usefulness scores.

Validation is strict, like merge_explainers.py: the key must exist in
papers.jsonl with a non-empty abstract (appraisals are abstract-grounded),
design / ratings / red flags are frozen enums, and the rationale is plain
text, length-capped, and passes the same characterization / hype deny-list.
A file with ANY invalid record is rejected whole.

Append-only and dated: re-appraising a key appends a new record and the
latest wins at read time; "added" is preserved, "updated" is stamped today,
and every record is labeled "ai_generated": true.

Usage:
  python3 research/scripts/merge_appraisals.py <appraisals.json ...>
"""
import json
import sys
from datetime import date
from pathlib import Path

from assess import APPRAISALS as STORE, DESIGNS
from merge_explainers import DENY_RE, MARKUP_RE, papers_with_abstracts

RATINGS = ["high", "medium", "low", "unclear"]
RATED_FIELDS = ["identification", "sample", "transparency", "generalizability",
                "relevance", "decision_relevance"]
RED_FLAGS = ["convenience-sample", "small-sample", "self-reported-outcomes",
             "no-comparison-group", "short-horizon", "single-site",
             "selection-into-treatment", "author-affiliated-product",
             "outcome-not-economic", "claims-exceed-design"]
MAX_RATIONALE = 400
FIELDS = ["key", "design", *RATED_FIELDS, "red_flags", "rationale"]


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
        errors.append(f"{where}: key {key!r} not in papers.jsonl with a "
                      "non-empty abstract (appraisals are abstract-grounded)")
        ok = False
    if rec.get("design") not in DESIGNS:
        errors.append(f"{where}: invalid design {rec.get('design')!r} "
                      f"(allowed: {', '.join(DESIGNS)})")
        ok = False
    for field in RATED_FIELDS:
        if rec.get(field) not in RATINGS:
            errors.append(f"{where}: {field} must be one of {', '.join(RATINGS)}")
            ok = False
    flags = rec.get("red_flags")
    if not isinstance(flags, list) or any(f not in RED_FLAGS for f in flags):
        errors.append(f"{where}: red_flags must be a list drawn from "
                      f"{', '.join(RED_FLAGS)}")
        ok = False
    elif len(set(flags)) != len(flags):
        errors.append(f"{where}: red_flags has duplicates")
        ok = False
    r = rec.get("rationale")
    if not (isinstance(r, str) and r.strip()):
        errors.append(f"{where}: rationale must be a non-empty string")
        return False
    r = r.strip()
    if len(r) > MAX_RATIONALE:
        errors.append(f"{where}: rationale exceeds {MAX_RATIONALE} chars ({len(r)})")
        ok = False
    if MARKUP_RE.search(r):
        errors.append(f"{where}: rationale must be plain text — no markdown, "
                      "HTML, or links")
        ok = False
    m = DENY_RE.search(r)
    if m:
        errors.append(f"{where}: rationale contains deny-listed term "
                      f"{m.group(0)!r} — describe the design, don't characterize")
        ok = False
    return ok


def main(argv):
    if not argv:
        sys.exit("usage: merge_appraisals.py <appraisals.json ...>")

    valid_keys = papers_with_abstracts()
    incoming, errors = [], []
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
            if validate(rec, valid_keys, where, errors):
                incoming.append(rec)

    if errors:
        print(f"Rejected — {len(errors)} problems, nothing appended:",
              file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    existing = load_latest()
    today = date.today().isoformat()
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(STORE, "a", encoding="utf-8") as f:
        for rec in incoming:
            out = {k: rec[k].strip() if isinstance(rec[k], str) else rec[k]
                   for k in FIELDS}
            prior = existing.get(out["key"])
            out["added"] = prior["added"] if prior else today
            out["updated"] = today
            out["ai_generated"] = True
            f.write(json.dumps(out, ensure_ascii=False) + "\n")
    revised = sum(1 for r in incoming
                  if existing.get(r["key"], {}).get("added") not in (None, today))
    print(f"Appended {len(incoming)} paper appraisals "
          f"({revised} revisions of existing keys) → {STORE.name}")


if __name__ == "__main__":
    main(sys.argv[1:])
