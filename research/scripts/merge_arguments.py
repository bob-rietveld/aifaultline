#!/usr/bin/env python3
"""Merge session-coded paper arguments into research/data/paper_arguments.jsonl.

Input files contain JSON: a list of
  {"key", "question", "arguments": [{"argument", "quote"}, ...]}
or {"key", "question", "none": true} for a paper that makes none of the
question's arguments, written by the session from `arguments.py --pending`.
This script only validates and appends.

Validation (a file with ANY invalid record is rejected whole):
  - the key exists in the paper store;
  - question and argument are frozen enums (arguments.py: ARGUMENTS);
  - each argument at most once per paper;
  - the quote is verbatim (whitespace- and case-insensitive) from the
    paper's abstract, its evidence-table row, or its curated reference's own
    words (the same sources merge_datapoints.py accepts).

Append-only and dated: re-merging a paper appends a new record and the latest
one per (key, question) wins. Every record is labeled "ai_generated": true.

Usage:
  python3 research/scripts/merge_arguments.py <arguments.json ...>
"""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arguments as A  # noqa: E402
import merge_datapoints as md  # noqa: E402

datastore = A.datastore


def validate(rec, texts):
    k, q = rec.get("key"), rec.get("question")
    if k not in texts:
        return [f"{k!r}: not in the paper store"]
    if q not in A.ARGUMENTS:
        return [f"{k}: question {q!r} (allowed: {', '.join(A.ARGUMENTS)})"]
    extra = set(rec) - {"key", "question", "arguments", "none"}
    errs = [f"{k}: unknown fields {sorted(extra)}"] if extra else []
    if rec.get("none"):
        if rec.get("arguments"):
            errs.append(f"{k}: none and arguments together")
        return errs
    items = rec.get("arguments")
    if not isinstance(items, list) or not items:
        return errs + [f"{k}: arguments must be a non-empty list (or none: true)"]
    allowed = A.ARGUMENTS[q]["arguments"]
    src = [md.norm(t) for t in texts[k] if t]
    seen = set()
    for i, a in enumerate(items):
        w = f"{k}[{i}]"
        if not isinstance(a, dict):
            errs.append(f"{w}: must be an object")
            continue
        arg, quote = a.get("argument"), a.get("quote")
        if arg not in allowed:
            errs.append(f"{w}: argument {arg!r} (allowed for {q}: {', '.join(allowed)})")
            continue
        if arg in seen:
            errs.append(f"{w}: argument {arg} twice")
        seen.add(arg)
        nq = md.norm(quote)
        if not (8 <= len(nq) <= 600):
            errs.append(f"{w}: quote must be 8-600 chars")
        elif not any(nq in s for s in src):
            errs.append(f"{w}: quote is not verbatim from the abstract, evidence-table row or reference")
        more = set(a) - {"argument", "quote"}
        if more:
            errs.append(f"{w}: unknown fields {sorted(more)}")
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
    ids = [(r.get("key"), r.get("question")) for r in recs]
    errs += [f"{k} ({q}): duplicate in batch" for k, q in {i for i in ids if ids.count(i) > 1}]
    if errs:
        sys.exit("merge_arguments: rejected, nothing written:\n  " + "\n  ".join(errs))
    today = date.today().isoformat()
    rows = []
    for r in recs:
        out = {"key": r["key"], "question": r["question"], "coded": today, "ai_generated": True}
        if r.get("none"):
            out["none"] = True
        else:
            out["arguments"] = [{"argument": a["argument"], "quote": a["quote"]} for a in r["arguments"]]
        rows.append(out)
    datastore.append_jsonl(A.STORE, rows)
    n = sum(len(r.get("arguments") or []) for r in rows)
    print(f"merge_arguments: {len(rows)} papers, {n} arguments appended to {A.STORE.relative_to(A.ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:])
