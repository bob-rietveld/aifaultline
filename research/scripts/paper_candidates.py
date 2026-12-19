#!/usr/bin/env python3
"""List new living-paper candidates, and safely append coded studies.

Modes:
  python3 research/scripts/paper_candidates.py
      Print (JSON) the papers.jsonl records collected since the last paper
      update that have not been screened yet and pass a coarse keyword
      prefilter for the paper's inclusion criteria. The weekly agent session
      screens these.

  python3 research/scripts/paper_candidates.py --append rows.json
      Append screening decisions to research/paper/screening.jsonl and coded
      studies to research/paper/evidence_table.csv. rows.json is a JSON list;
      every entry needs {key, decision: include|exclude, reason}; entries with
      decision=include additionally need the coding fields (see REQUIRED_CODING).
      The script fills in bookkeeping fields and refuses duplicates — the
      agent never edits the CSV by hand.

Options: --since YYYY-MM-DD (override state.last_run_collected_date),
--limit N (cap candidate list, default 200).

Stdlib only.
"""
import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PAPER_DIR = ROOT / "research" / "paper"
STORE = ROOT / "research" / "data" / "papers.jsonl"
CSV_PATH = PAPER_DIR / "evidence_table.csv"
SCREEN_PATH = PAPER_DIR / "screening.jsonl"
STATE_PATH = PAPER_DIR / "state.json"
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (the paper store lives in Convex)

# Coarse prefilter for the paper's inclusion criteria (Section III.A): the
# study must plausibly estimate/project an effect on productivity, output,
# TFP, GDP, or growth. Deliberately narrower than the collector's gate.
OUTCOME_TERMS = [
    "productiv", "total factor", "tfp", "gdp", "output", "economic growth",
    "growth rate", "growth account", "value added", "aggregate growth",
    "gross domestic",
]

STRANDS = {"micro-experimental", "micro-observational", "macro-projection",
           "macro-observational", "theory-foundational", "review"}

REQUIRED_CODING = ["study_id", "authors_short", "year", "title", "strand",
                   "design", "setting", "outcome", "effect_summary"]


def norm_title(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def load_jsonl(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def screened_sets():
    keys, titles = set(), set()
    for s in load_jsonl(SCREEN_PATH):
        keys.add(s.get("key"))
        titles.add(norm_title(s.get("title")))
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("paper_key"):
                keys.add(r["paper_key"])
            titles.add(norm_title(r["title"]))
    titles.discard("")
    return keys, titles


def cmd_list(args):
    state = json.loads(STATE_PATH.read_text())
    since = args.since or state["last_run_collected_date"]
    keys, titles = screened_sets()
    out = []
    for p in datastore.read_jsonl(STORE):
        if (p.get("collected") or "") <= since:
            continue
        if p["key"] in keys or norm_title(p.get("title")) in titles:
            continue
        text = ((p.get("title") or "") + " " + (p.get("abstract") or "")).lower()
        if not any(t in text for t in OUTCOME_TERMS):
            continue
        out.append({
            "key": p["key"],
            "title": p.get("title"),
            "authors": [a.get("name") for a in (p.get("authors") or [])][:10],
            "date": p.get("date"),
            "collected": p.get("collected"),
            "venue": p.get("venue"),
            "url": p.get("url"),
            "doi": p.get("doi"),
            "theme": p.get("theme"),
            "score": p.get("score"),
            "cited_by": p.get("cited_by"),
            "abstract": (p.get("abstract") or "")[:1600],
        })
    out.sort(key=lambda r: -(r["score"] or 0))
    print(json.dumps({"since": since, "n_candidates": len(out),
                      "candidates": out[:args.limit]},
                     ensure_ascii=False, indent=1))


def cmd_append(args):
    entries = json.loads(Path(args.append).read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        sys.exit("rows.json must be a JSON list")
    store = {p["key"]: p for p in datastore.read_jsonl(STORE)}
    keys, titles = screened_sets()
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        existing_ids = {r["study_id"] for r in reader}

    today = date.today().isoformat()
    new_rows, new_screens = [], []
    for e in entries:
        key, decision = e.get("key"), e.get("decision")
        if decision not in ("include", "exclude"):
            sys.exit(f"bad decision for {key}: {decision!r}")
        if not e.get("reason"):
            sys.exit(f"missing reason for {key}")
        if key in keys:
            sys.exit(f"duplicate: {key} is already screened")
        rec = store.get(key, {})
        title = e.get("title") or rec.get("title") or ""
        if norm_title(title) in titles:
            sys.exit(f"duplicate: title already screened/coded: {title!r}")
        new_screens.append({
            "key": key, "source_kind": rec.get("source") or "manual",
            "title": title, "decision": decision, "reason": e["reason"],
            "screened": "weekly-loop", "date": today,
        })
        if decision != "include":
            continue
        missing = [k for k in REQUIRED_CODING if not e.get(k)]
        if missing:
            sys.exit(f"include entry {key} missing coding fields: {missing}")
        if e["strand"] not in STRANDS:
            sys.exit(f"bad strand for {key}: {e['strand']!r}")
        if e["study_id"] in existing_ids:
            sys.exit(f"duplicate study_id: {e['study_id']}")
        row = {f: "" for f in fields}
        row.update({k: e[k] for k in REQUIRED_CODING})
        for opt in ("effect_pct", "macro_pp_low", "macro_pp_high", "venue",
                    "publication_status", "url", "doi", "provenance_note"):
            if e.get(opt) not in (None, ""):
                row[opt] = e[opt]
        row.setdefault("venue", "")
        row["venue"] = row["venue"] or rec.get("venue") or ""
        row["url"] = row["url"] or rec.get("url") or ""
        row["doi"] = row["doi"] or rec.get("doi") or ""
        row["cited_by"] = rec.get("cited_by") or ""
        row["source"] = "retrieved"
        row["provenance_note"] = row["provenance_note"] or (
            f"screened and coded by the weekly living-paper session on {today}")
        row["paper_key"] = key if key in store else ""
        row["date_added"] = today
        row["last_checked"] = today
        new_rows.append(row)
        existing_ids.add(e["study_id"])
        keys.add(key)
        titles.add(norm_title(title))

    with open(SCREEN_PATH, "a", encoding="utf-8") as f:
        for s in new_screens:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    if new_rows:
        with open(CSV_PATH, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writerows(new_rows)
    print(f"appended {len(new_screens)} screening decision(s), "
          f"{len(new_rows)} coded stud(y/ies)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--append", metavar="rows.json",
                    help="append screening decisions + coded rows")
    ap.add_argument("--since", help="override state.last_run_collected_date")
    ap.add_argument("--limit", type=int, default=200)
    args = ap.parse_args()
    if args.append:
        cmd_append(args)
    else:
        cmd_list(args)


if __name__ == "__main__":
    main()
