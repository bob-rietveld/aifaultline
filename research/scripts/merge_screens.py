#!/usr/bin/env python3
"""Merge AI-authored scope screens for papers or news items.

Input files contain JSON: a list of records
  {"key", "questions": [...], "verdict": "in" | "out", "reason"}
authored by the scheduled Claude session from a record's title and abstract
or summary (emitted by `research/scripts/assess.py --pending-screens` or
`news/scripts/assess.py --pending-screens`). The question (Bob, 2026-10-20):
does the record relate to at least one of the five debate questions on
/debate/ (scripts/debate.py: productivity, jobs, inequality, regulation,
pace)? `questions` lists the ones it bears on; the verdict is "in" exactly
when that list is non-empty. This script only validates and appends; the
assess scripts apply the verdict at the publish gate.

Validation is strict: the key must exist in its store, the questions come
from the frozen list, the verdict must match them, and the reason is plain
text, length-capped, and passes the same characterization / hype deny-list
as the explainers. A file with ANY invalid record is rejected whole.

Append-only and dated: re-screening a key appends a new record and the
latest debate-scoped record wins at read time; "added" is preserved,
"updated" is stamped today, and every record carries "scope": "debate" and
"ai_generated": true.

Usage:
  python3 research/scripts/merge_screens.py <screens.json ...>          # papers
  python3 research/scripts/merge_screens.py --news <screens.json ...>   # news
"""
import json
import sys
from datetime import date
from pathlib import Path

from assess import ROOT, SCREENS, SCREEN_VERDICTS, load_papers
import debate  # noqa: E402  (on sys.path via assess)
import store as datastore  # noqa: E402  (on sys.path via assess)
from merge_explainers import DENY_RE, MARKUP_RE

NEWS_STORE = ROOT / "news" / "data" / "screens.jsonl"
NEWS_ARTICLES = ROOT / "news" / "data" / "articles.jsonl"
MAX_REASON = 200


def load_latest(store):
    latest = {}
    for rec in datastore.read_jsonl(store):
        latest[rec.get("key")] = rec
    return latest


def validate(rec, valid_keys, where, errors):
    ok = True
    key = rec.get("key")
    if not (isinstance(key, str) and key.strip()):
        errors.append(f"{where}: key must be a non-empty string")
        return False
    if key not in valid_keys:
        errors.append(f"{where}: key {key!r} not in the store")
        ok = False
    qs = rec.get("questions")
    if not (isinstance(qs, list) and all(q in debate.QUESTIONS for q in qs)
            and len(set(qs)) == len(qs)):
        errors.append(f"{where}: questions must be a list drawn from "
                      f"{', '.join(debate.QUESTIONS)}")
        ok = False
    if rec.get("verdict") not in SCREEN_VERDICTS:
        errors.append(f"{where}: verdict must be one of {', '.join(SCREEN_VERDICTS)}")
        ok = False
    elif isinstance(qs, list) and (rec["verdict"] == "in") != bool(qs):
        errors.append(f"{where}: verdict is 'in' exactly when questions is non-empty")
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
                      "say what the record is about, don't characterize it")
        ok = False
    return ok


def main(argv):
    news = bool(argv) and argv[0] == "--news"
    if news:
        argv = argv[1:]
    if not argv:
        sys.exit("usage: merge_screens.py [--news] <screens.json ...>")
    store = NEWS_STORE if news else SCREENS
    valid_keys = ({a["key"] for a in datastore.read_jsonl(NEWS_ARTICLES)} if news
                  else {p["key"] for p in load_papers()})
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
        for e in errors[:50]:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    existing = load_latest(store)
    today = date.today().isoformat()
    rows = []
    for rec in incoming:
        out = {"key": rec["key"].strip(), "verdict": rec["verdict"],
               "questions": [q for q in debate.QUESTIONS if q in rec["questions"]],
               "reason": rec["reason"].strip(), "scope": debate.SCOPE}
        prior = existing.get(out["key"])
        out["added"] = prior["added"] if prior else today
        out["updated"] = today
        out["ai_generated"] = True
        rows.append(out)
    datastore.append_jsonl(store, rows)
    n_out = sum(1 for r in incoming if r["verdict"] == "out")
    print(f"Appended {len(incoming)} scope screens ({len(incoming) - n_out} in, "
          f"{n_out} out) → {store.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:])
