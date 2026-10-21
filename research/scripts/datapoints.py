#!/usr/bin/env python3
"""Per-paper data points for the debate charts (added 2026-10-20, Bob).

Each published paper can carry the numbers it reports — a forecast of excess
annual growth, a task-level time saving, an employment effect — as typed data
points in the `research/data/paper_datapoints.jsonl` store, so a chart per
debate question can plot them (e.g. forecasts of AI's effect on growth by
publication date, like Tom Cunningham's "Forecasts of AI & Economic Growth").
The points are extracted by the scheduled session (pending/merge pattern) and
validated by merge_datapoints.py: every number must come with a quote from the
paper's own abstract (or its evidence-table row).

Clairic (Cloudflare Workers AI, convex/clairic.ts) does a first pass on every
paper with an abstract and writes its numbers to the
`research/data/clairic_datapoints.jsonl` store, one row per number, traced to
the call in `research/data/clairic_runs.jsonl`. Its accepted points from a
paper's latest run count here after re-checking them with
merge_datapoints.validate(); a session-coded record for the same paper always
wins.

  python3 research/scripts/datapoints.py --pending [--limit 10]  # papers to extract (JSON)
  python3 research/scripts/datapoints.py --gaps     # published papers with numbers, missing from the living paper's table
  python3 research/scripts/datapoints.py --claim pace  # the current points for one claim (JSON)

Priority for --pending: the core benchmark forecasts, papers in the living
paper's evidence table, then papers Jev codes as addressing a claim
(research/data/paper_stances.jsonl), with numbers in the abstract first;
papers Clairic already has accepted points for come last.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "research" / "scripts"))
import store as datastore  # noqa: E402
import assess  # noqa: E402

PAPERS = ROOT / "research" / "data" / "papers.jsonl"
STORE = ROOT / "research" / "data" / "paper_datapoints.jsonl"
CLAIRIC_POINTS = ROOT / "research" / "data" / "clairic_datapoints.jsonl"
CLAIRIC_RUNS = ROOT / "research" / "data" / "clairic_runs.jsonl"
POINT_FIELDS = ("claim", "measure", "unit", "value", "low", "high", "horizon", "region", "label", "quote")
PAPER_STANCES = ROOT / "research" / "data" / "paper_stances.jsonl"
EVIDENCE = ROOT / "research" / "paper" / "evidence_table.csv"

NUMBER = re.compile(r"\d+(\.\d+)?\s*(%|percent|pp|percentage point|per cent|x\b|×|-fold|fold|sd|standard deviation)",
                    re.I)


def latest(records, key="key"):
    out = {}
    for r in records:
        out[r.get(key)] = r
    return out


def clairic_records(papers):
    """paper key -> {key, points, source: "clairic", run_id}: the accepted points
    of each paper's latest Clairic run that pass merge_datapoints.validate()."""
    import merge_datapoints as md
    last_run = {}
    for r in datastore.read_jsonl(CLAIRIC_RUNS):
        last_run[r["key"]] = r["run_id"]
    out = {}
    for x in datastore.read_jsonl(CLAIRIC_POINTS):
        if x.get("accepted") and last_run.get(x["key"]) == x["run_id"]:
            rec = out.setdefault(x["key"], {"key": x["key"], "points": [], "source": "clairic",
                                            "run_id": x["run_id"], "extracted": x.get("extracted")})
            rec["points"].append({f: x[f] for f in POINT_FIELDS if x.get(f) is not None})
    # convex/clairic.ts (fieldset v2) also rejects zeros and one number given
    # for several fields; apply that to older runs too
    for rec in out.values():
        vals = [x["value"] for x in rec["points"]]
        rec["points"] = [x for x in rec["points"] if x["value"] != 0 and vals.count(x["value"]) == 1]
    out = {k: r for k, r in out.items() if r["points"]}
    texts = md.source_texts(papers)
    for k in list(out):
        if md.validate({"key": k, "points": out[k]["points"]}, texts):
            del out[k]
    return out


def all_records(papers):
    """paper key -> its data-point record: the session's latest, else Clairic's."""
    recs = clairic_records(papers)
    recs.update({k: {**r, "source": "session"} for k, r in latest(datastore.read_jsonl(STORE)).items()})
    return recs


def evidence_rows():
    with EVIDENCE.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def evidence_by_paper(papers):
    """paper key -> evidence-table row, matched by paper_key, DOI or title."""
    by_doi = {("doi:" + p["doi"].lower()): p["key"] for p in papers if p.get("doi")}
    by_title = {norm_title(p.get("title")): p["key"] for p in papers}
    keys = {p["key"] for p in papers}
    out = {}
    for r in evidence_rows():
        k = r.get("paper_key") if r.get("paper_key") in keys else None
        k = k or by_doi.get("doi:" + r["doi"].lower()) if r.get("doi") else k
        k = k or by_title.get(norm_title(r.get("title")))
        if k:
            out[k] = r
    return out


def jev_claims(stances, key):
    """Claims Jev codes this paper as addressing (anything but not_addressed)."""
    rec = stances.get(key) or {}
    return {c: s["stance"] for c, s in (rec.get("stances") or {}).items()
            if s.get("stance") != "not_addressed"}


def pending(limit):
    papers = datastore.read_jsonl(PAPERS)
    published = assess.published_keys(papers)
    done = latest(datastore.read_jsonl(STORE))
    stances = latest(datastore.read_jsonl(PAPER_STANCES))
    ev = evidence_by_paper(papers)
    bench = assess.benchmark_keys()
    clairic = clairic_records(papers)
    rows = []
    for p in papers:
        k = p["key"]
        if k not in published or k in done:
            continue
        text = p.get("abstract") or ""
        row = ev.get(k)
        claims = jev_claims(stances, k)
        if not text and not row:
            continue
        if not (k in bench or row or claims):
            continue
        has_numbers = bool(NUMBER.search(text) or (row and NUMBER.search(row.get("effect_summary") or "")))
        rank = (k in clairic, k not in bench, row is None, not has_numbers, -len(claims), -(p.get("cited_by") or 0))
        rows.append((rank, p, row, claims))
    rows.sort(key=lambda t: t[0])
    out = []
    for _, p, row, claims in rows[:limit]:
        out.append({
            "key": p["key"], "title": p.get("title"), "date": p.get("date"), "venue": p.get("venue"),
            "abstract": (p.get("abstract") or "")[:3000] or None,
            "evidence_table": ({"study_id": row["study_id"], "effect_summary": row["effect_summary"],
                                "setting": row["setting"], "outcome": row["outcome"]} if row else None),
            "jev_claims": claims,
            "clairic_points": (clairic.get(k) or {}).get("points"),
        })
    sys.path.insert(0, str(ROOT / "research" / "scripts"))
    import merge_datapoints as md
    print(json.dumps({
        "instructions": ("For each paper return {key, points:[...]} or {key, none:true}. One point per "
                         "reported number: claim, measure, unit, value (central), optional low/high, "
                         "horizon, region, label, and a verbatim quote from the abstract (or the "
                         "evidence_table effect_summary) that contains the number. Set implied:true "
                         "only when you converted the number (e.g. 0.7% over 10 years -> 0.07 pp/yr) "
                         "and say how in `derivation`. Set `subgroup` when the text gives the "
                         "number for one group of several (e.g. novice vs experienced workers, "
                         "the public vs AI experts). Report only numbers the text states; "
                         "no outside knowledge. `clairic_points` are Clairic's automatic reading: "
                         "your record replaces them, so keep the correct ones."),
        "claims": md.CLAIMS, "measures": md.MEASURES, "units": md.UNITS, "subgroups": md.SUBGROUPS,
        "papers": out,
    }, ensure_ascii=False, indent=1))


def gaps():
    """Published papers with productivity or pace data points that are not in
    the living paper's table (candidate rows for its next update)."""
    papers = datastore.read_jsonl(PAPERS)
    published = assess.published_keys(papers)
    ev = evidence_by_paper(papers)
    stances = latest(datastore.read_jsonl(PAPER_STANCES))
    points = all_records(papers)
    out = []
    for p in papers:
        k = p["key"]
        if k not in published or k in ev:
            continue
        pts = [x for x in (points.get(k) or {}).get("points") or [] if x["claim"] in ("productivity", "pace")]
        st = jev_claims(stances, k).get("productivity")
        if pts:
            out.append({"key": k, "title": p.get("title"), "date": p.get("date"), "venue": p.get("venue"),
                        "jev_productivity": st, "points": len(pts)})
    out.sort(key=lambda r: (-r["points"], r["date"] or ""))
    print(json.dumps(out, ensure_ascii=False, indent=1))


def claim_points(claim):
    plist = datastore.read_jsonl(PAPERS)
    papers = {p["key"]: p for p in plist}
    out = []
    for k, rec in all_records(plist).items():
        for x in rec.get("points") or []:
            if x["claim"] == claim:
                p = papers.get(k) or {}
                out.append({"key": k, "title": p.get("title"), "date": p.get("date"),
                            "venue": p.get("venue"), "source": p.get("source"),
                            "extracted_by": rec["source"], "run_id": rec.get("run_id"), **x})
    out.sort(key=lambda r: r.get("date") or "")
    print(json.dumps(out, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pending", action="store_true")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--gaps", action="store_true")
    ap.add_argument("--claim")
    a = ap.parse_args()
    if a.pending:
        pending(a.limit)
    elif a.gaps:
        gaps()
    elif a.claim:
        claim_points(a.claim)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
