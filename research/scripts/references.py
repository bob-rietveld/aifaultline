#!/usr/bin/env python3
"""The curated reference lists, kept in Convex (Bob, 2026-10-21: "no json").

One row per reference in the `research/data/references.jsonl` store, keyed
by `ref_id` (`<list>:<normalised title>`), append-only: re-adding a reference
appends a new row and the latest row per ref_id wins. A row is the reference
entry the lists used to hold in research/references/*.json:

  list, benchmark ("core" or null), title, first_author, authors, year, date,
  venue_hint, url, doi, arxiv, abstract (the source's own words, for works no
  scholarly index carries)

plus, for the growth-forecast set (Tom Cunningham, "Forecasts of AI &
Economic Growth"):

  forecaster   "economist" | "ai_insider" (Cunningham's grouping; the chart
               groups by it)
  chart_name   the name the growth chart prints, when the byline misleads
  excerpts     [{quote, url}]: verbatim sentences from the full text or the
               source page, for numbers the abstract does not state; a data
               point's quote may come from these (merge_datapoints.py)

Ingest a list into the paper store with fetch_references.py <list>.

Usage:
  python3 research/scripts/references.py ls [list]
  python3 research/scripts/references.py add <list> <refs.json>   # scratch input
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "research" / "data" / "references.jsonl"
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402

FORECASTERS = {"economist", "ai_insider"}
FIELDS = {"title", "first_author", "authors", "year", "date", "venue_hint", "url", "doi", "arxiv",
          "abstract", "forecaster", "chart_name", "excerpts", "benchmark"}


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def ref_id(lst, title):
    return f"{lst}:{norm_title(title)}"


def load(lst=None):
    """Latest row per ref_id, in first-seen order, optionally for one list."""
    out = {}
    for r in datastore.read_jsonl(STORE):
        out[r["ref_id"]] = r
    return [r for r in out.values() if lst is None or r.get("list") == lst]


def lists():
    return sorted({r["list"] for r in load()})


def for_paper(p, refs=None):
    """The reference row a paper record was ingested from (by DOI, else title)."""
    refs = load() if refs is None else refs
    doi = (p.get("doi") or "").lower()
    t = norm_title(p.get("title"))
    for r in refs:
        if (doi and (r.get("doi") or "").lower() == doi) or norm_title(r.get("title")) == t:
            return r
    return None


def validate(r):
    errs = []
    if not isinstance(r.get("title"), str) or len(r["title"]) < 3:
        errs.append("title is required")
    extra = set(r) - FIELDS
    if extra:
        errs.append(f"unknown fields {sorted(extra)}")
    if r.get("forecaster") is not None and r["forecaster"] not in FORECASTERS:
        errs.append(f"forecaster {r['forecaster']!r} (one of {sorted(FORECASTERS)})")
    for x in r.get("excerpts") or []:
        if not isinstance(x, dict) or not isinstance(x.get("quote"), str) or len(x["quote"]) < 8 \
                or not str(x.get("url", "")).startswith("http"):
            errs.append("each excerpt needs a quote and a source url")
    return [f"{(r.get('title') or '?')[:50]}: {e}" for e in errs]


def add(lst, rows, benchmark=None):
    """Append reference rows to a list; returns how many were new or changed."""
    have = {r["ref_id"]: r for r in load()}
    errs = [e for r in rows for e in validate(r)]
    if errs:
        raise SystemExit("rejected:\n  " + "\n  ".join(errs))
    out = []
    for r in rows:
        row = {"ref_id": ref_id(lst, r["title"]), "list": lst,
               "benchmark": r.get("benchmark", benchmark), **{k: v for k, v in r.items() if k != "benchmark"}}
        old = have.get(row["ref_id"])
        if old and {k: v for k, v in old.items() if k != "added"} == row:
            continue
        row["added"] = date.today().isoformat()
        out.append(row)
    if out:
        datastore.append_jsonl(STORE, out)
    return len(out)


def main():
    a = sys.argv[1:]
    if a[:1] == ["ls"]:
        for r in load(a[1] if len(a) > 1 else None):
            print(f"{r['list']:24} {r.get('benchmark') or '-':5} {r.get('forecaster') or '-':10} "
                  f"{r.get('year') or '':5} {r['title'][:70]}")
    elif a[:1] == ["add"] and len(a) == 3:
        spec = json.loads(Path(a[2]).read_text(encoding="utf-8"))
        rows = spec if isinstance(spec, list) else spec["references"]
        n = add(a[1], rows, None if isinstance(spec, list) else spec.get("benchmark"))
        print(f"{n} reference rows added to {a[1]} ({len(load(a[1]))} in the list)")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
