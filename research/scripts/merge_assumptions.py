#!/usr/bin/env python3
"""Merge session-coded paper assumptions into research/data/paper_assumptions.jsonl.

Input files contain JSON: a list of
  {"key", "assumptions": [{"driver", "value", "quote"}, ...]}
or {"key", "none": true} for a paper whose text states none of the drivers,
written by the scheduled session from `assumptions.py --pending`. This script
only validates and appends.

Validation (a file with ANY invalid record is rejected whole):
  - the key exists in the paper store;
  - driver and value are frozen enums (assumptions.py: DRIVERS);
  - each driver at most once per paper;
  - the quote is verbatim (whitespace- and case-insensitive) from the
    paper's abstract, its evidence-table row, or its curated reference's own
    words and excerpts (the same sources merge_datapoints.py accepts);
  (the record holds no words of the session's own: the driver and value
  are enums and the quote is the source's, so no deny-list applies).

Append-only and dated: re-merging a key appends a new record and the latest
one wins. Every record is labeled "ai_generated": true.

Usage:
  python3 research/scripts/merge_assumptions.py <assumptions.json ...>
"""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assumptions as A  # noqa: E402
import merge_datapoints as md  # noqa: E402

datastore = A.datastore


def validate(rec, texts):
    k = rec.get("key")
    if k not in texts:
        return [f"{k!r}: not in the paper store"]
    errs = []
    if rec.get("none"):
        if rec.get("assumptions"):
            errs.append(f"{k}: none and assumptions together")
        return errs
    items = rec.get("assumptions")
    if not isinstance(items, list) or not items:
        return [f"{k}: assumptions must be a non-empty list (or none: true)"]
    src = [md.norm(t) for t in texts[k] if t]
    seen = set()
    for i, a in enumerate(items):
        w = f"{k}[{i}]"
        if not isinstance(a, dict):
            errs.append(f"{w}: must be an object")
            continue
        d, v, q = a.get("driver"), a.get("value"), a.get("quote")
        if d not in A.DRIVERS:
            errs.append(f"{w}: driver {d!r} (allowed: {', '.join(A.DRIVERS)})")
            continue
        if d in seen:
            errs.append(f"{w}: driver {d} twice")
        seen.add(d)
        if v not in A.DRIVERS[d]["values"]:
            errs.append(f"{w}: value {v!r} for {d} (allowed: {', '.join(A.DRIVERS[d]['values'])})")
        nq = md.norm(q)
        if not (8 <= len(nq) <= 600):
            errs.append(f"{w}: quote must be 8-600 chars")
        elif not any(nq in s for s in src):
            errs.append(f"{w}: quote is not verbatim from the abstract, evidence-table row or reference")
        extra = set(a) - {"driver", "value", "quote"}
        if extra:
            errs.append(f"{w}: unknown fields {sorted(extra)}")
    return errs


def main(paths):
    if not paths:
        sys.exit(__doc__)
    recs = []
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        recs += data if isinstance(data, list) else [data]
    texts = md.source_texts(datastore.read_jsonl(A.PAPERS))
    errs = [e for r in recs for e in validate(r, texts)]
    keys = [r.get("key") for r in recs]
    errs += [f"{k}: duplicate in batch" for k in {k for k in keys if keys.count(k) > 1}]
    if errs:
        sys.exit("merge_assumptions: rejected, nothing written:\n  " + "\n  ".join(errs))
    today = date.today().isoformat()
    rows = []
    for r in recs:
        out = {"key": r["key"], "coded": today, "ai_generated": True}
        if r.get("none"):
            out["none"] = True
        else:
            out["assumptions"] = [{f: a[f] for f in ("driver", "value", "quote")} for a in r["assumptions"]]
        rows.append(out)
    datastore.append_jsonl(A.STORE, rows)
    n = sum(len(r.get("assumptions") or []) for r in rows)
    print(f"merge_assumptions: {len(rows)} papers, {n} assumptions appended to {A.STORE.relative_to(A.ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:])
