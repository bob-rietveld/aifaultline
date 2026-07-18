#!/usr/bin/env python3
"""Merge AI-authored paper explainers into research/data/paper_explainers.jsonl.

Input files contain JSON: a list of records
  {"key", "question", "approach", "findings", "limitations", "method_type"}
authored by the scheduled Claude session from a paper's abstract (emitted by
`collect.py --pending-explainers`). This script only validates and appends.

Validation is strict by design: the key must exist in papers.jsonl AND that
paper must have a non-empty abstract (explainers are abstract-grounded — no
source text, no explainer), method_type is a frozen enum, the four text
fields are plain text (no markdown/HTML/links) with length caps, and a
neutrality deny-list rejects characterization and hype language — a backstop
for the field-guide voice, not a substitute for it. A file with ANY invalid
record is rejected whole (nothing is appended) so a batch is either all in
or all out.

The store is append-only and dated; re-merging a key appends a new record
and the latest one wins at read time. The original "added" date is preserved
across revisions; "updated" is stamped with today's date and every record is
labeled "ai_generated": true.

Usage:
  python3 research/scripts/merge_explainers.py <explainers.json ...>
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PAPERS = ROOT / "research" / "data" / "papers.jsonl"
STORE = ROOT / "research" / "data" / "paper_explainers.jsonl"

METHOD_TYPES = ["theory", "experiment", "observational", "macro-projection",
                "survey", "review", "policy-analysis", "dataset-or-tool",
                "commentary", "other"]

MAX_CHARS = {"question": 240, "approach": 400, "findings": 400,
             "limitations": 400}

# Characterization / hype deny-list (case-insensitive, word-boundary) — the
# same rule as bios and stances: neutral description, never judgment or spin.
# Extend the list, don't bypass it.
DENY_TERMS = [
    # characterization (shared with network/scripts/merge_bios.py)
    "controversial", "brilliant", "notorious", "infamous", "famously",
    "famous", "legendary", "genius", "visionary", "renowned", "celebrated",
    "acclaimed", "influential", "eminent", "preeminent", "pioneering",
    "trailblazing", "groundbreaking", "world-class", "world-leading",
    "outspoken", "provocative", "polarizing", "discredited", "maverick",
    "guru", "luminary", "alarmist", "doomer", "optimist", "pessimist",
    "hype", "overrated", "underrated",
    # hype / overclaiming about the study itself
    "breakthrough", "game-changing", "revolutionary", "landmark", "seminal",
    "stunning", "remarkable", "definitively", "proves", "proven",
    "conclusively", "unprecedented",
]
DENY_RE = re.compile(
    r"\b(" + "|".join(re.escape(t) for t in DENY_TERMS) + r")\b",
    re.IGNORECASE)

# plain text only: the overview page supplies all links and formatting
MARKUP_RE = re.compile(r"<|\]\(|\*\*|https?://")


def papers_with_abstracts():
    keys = set()
    if PAPERS.exists():
        with open(PAPERS, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    if (r.get("abstract") or "").strip():
                        keys.add(r["key"])
    return keys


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
                      "non-empty abstract (explainers are abstract-grounded)")
        ok = False
    for field, cap in MAX_CHARS.items():
        v = rec.get(field)
        if not (isinstance(v, str) and v.strip()):
            errors.append(f"{where}: {field} must be a non-empty string")
            ok = False
            continue
        v = v.strip()
        if len(v) > cap:
            errors.append(f"{where}: {field} exceeds {cap} chars ({len(v)})")
            ok = False
        if MARKUP_RE.search(v):
            errors.append(f"{where}: {field} must be plain text — no "
                          "markdown, HTML, or links")
            ok = False
        m = DENY_RE.search(v)
        if m:
            errors.append(f"{where}: {field} contains deny-listed term "
                          f"{m.group(0)!r} — describe, don't characterize")
            ok = False
    q = rec.get("question")
    if isinstance(q, str) and q.strip() and not q.strip().endswith("?"):
        errors.append(f"{where}: question must end with '?'")
        ok = False
    if rec.get("method_type") not in METHOD_TYPES:
        errors.append(f"{where}: invalid method_type {rec.get('method_type')!r} "
                      f"(allowed: {', '.join(METHOD_TYPES)})")
        ok = False
    return ok


def main(argv):
    if not argv:
        sys.exit("usage: merge_explainers.py <explainers.json ...>")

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
                   for k in ("key", "question", "approach", "findings",
                             "limitations", "method_type")}
            prior = existing.get(out["key"])
            out["added"] = prior["added"] if prior else today
            out["updated"] = today
            out["ai_generated"] = True
            f.write(json.dumps(out, ensure_ascii=False) + "\n")
    revised = sum(1 for r in incoming
                  if existing.get(r["key"], {}).get("added") not in (None, today))
    print(f"Appended {len(incoming)} paper explainers "
          f"({revised} revisions of existing keys) → {STORE.name}")


if __name__ == "__main__":
    main(sys.argv[1:])
