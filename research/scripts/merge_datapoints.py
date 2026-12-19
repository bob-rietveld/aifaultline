#!/usr/bin/env python3
"""Merge AI-extracted per-paper data points into research/data/paper_datapoints.jsonl.

Input files contain JSON: a list of
  {"key", "points": [{"claim", "measure", "unit", "value", "low"?, "high"?,
                      "horizon"?, "region"?, "label", "quote",
                      "implied"?, "derivation"?, "subgroup"?}, ...]}
or {"key", "none": true} for a paper that reports no usable number, written by
the scheduled session from `datapoints.py --pending`. This script only
validates and appends.

Validation (a file with ANY invalid record is rejected whole):
  - the key exists in the paper store;
  - claim, measure and unit are frozen enums (extend them, don't bypass them);
  - value, low and high are numbers with low <= value <= high;
  - quote is verbatim (whitespace- and case-insensitive) from the paper's
    abstract, its row in the living paper's evidence table, or, for a paper
    ingested from a curated reference list, that reference's own words and
    its verbatim full-text excerpts (research/scripts/references.py) — no
    source text, no data point;
  - unless implied is true (with a derivation), the value or the low/high
    numbers appear in the quote;
  - subgroup, when one source gives the number for several groups (lower- vs
    higher-skilled workers, the public vs AI experts), is one of SUBGROUPS.

Append-only and dated: re-merging a key appends a new record and the latest
one wins. Every record is labeled "ai_generated": true.

Usage:
  python3 research/scripts/merge_datapoints.py <datapoints.json ...>
"""
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PAPERS = ROOT / "research" / "data" / "papers.jsonl"
STORE = ROOT / "research" / "data" / "paper_datapoints.jsonl"
EVIDENCE = ROOT / "research" / "paper" / "evidence_table.csv"
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import references  # noqa: E402

# network/scripts/build_network.py: CLAIMS
CLAIMS = ["productivity", "jobs", "inequality", "regulation", "pace"]
# what the number measures
MEASURES = {
    "gdp": "GDP or GDP per capita",
    "gwp": "gross world product",
    "tfp": "total factor productivity",
    "labor_productivity": "labour productivity (output per worker or hour)",
    "task_time": "time to complete tasks",
    "task_output": "tasks completed or output per worker in a study setting",
    "task_quality": "quality of task output",
    "firm_output": "firm or sector output, revenue or innovation",
    "employment": "employment, jobs or hours",
    "wages": "wages or earnings",
    "labor_share": "labour share of income",
    "exposure": "share of jobs or tasks exposed to AI",
    "adoption": "share of workers or firms using AI",
    "inequality": "an inequality measure (gaps, Gini, premia)",
    "capability": "when AI matches or outperforms humans (a forecast year)",
    "support": "share of survey respondents backing AI rules or worried they fall short",
    "other": "anything else; say what in the label",
}
# how to read the number
UNITS = {
    "pp_per_year": "extra percentage points of annual growth",
    "pct_level": "cumulative change in a level, in percent",
    "pct_change": "an effect in percent (e.g. -40 = 40% less time)",
    "share_pct": "a share, in percent",
    "sd": "standard deviations",
    "multiple": "a multiple (e.g. 10 = ten times)",
    "year": "a calendar year (e.g. 2047 for a forecast that AI matches humans by 2047)",
}
# optional: whose number it is, when one source reports it for several groups
# (a study's lower- vs higher-skilled workers, a survey's public vs AI experts)
SUBGROUPS = {
    "lower_skilled": "less experienced or lower-performing workers",
    "higher_skilled": "more experienced or higher-performing workers",
    "public": "the general public",
    "ai_experts": "AI researchers or experts",
}
MAX_POINTS = 12


def norm(s):
    s = (s or "").replace("−", "-").replace("–", "-").replace("—", "-")
    s = re.sub(r"[‘’“”\"']", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def number_forms(x):
    x = abs(float(x))
    forms = {f"{x:g}", f"{x:.1f}", f"{x:.2f}"}
    if x == int(x):
        forms.add(str(int(x)))
    if x < 1:
        forms |= {f.lstrip("0") for f in list(forms) if f.startswith("0.")}
    return forms


def source_texts(papers):
    """paper key -> list of texts its quotes may come from."""
    texts = {p["key"]: [p.get("abstract") or ""] for p in papers}
    by_doi = {"doi:" + p["doi"].lower(): p["key"] for p in papers if p.get("doi")}
    by_title = {re.sub(r"[^a-z0-9]+", " ", (p.get("title") or "").lower()).strip(): p["key"] for p in papers}
    with EVIDENCE.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            k = r.get("paper_key") if r.get("paper_key") in texts else None
            if not k and r.get("doi"):
                k = by_doi.get("doi:" + r["doi"].lower())
            k = k or by_title.get(re.sub(r"[^a-z0-9]+", " ", (r.get("title") or "").lower()).strip())
            if k:
                texts[k].append(r.get("effect_summary") or "")
    refs = references.load()
    for p in papers:
        ref = references.for_paper(p, refs)
        if ref:
            texts[p["key"]] += [r.get("abstract") or "" for r in references.all_for_paper(p, refs)] + [
                x["quote"] for x in references.excerpts(p, refs)]
    return texts


def validate(rec, texts):
    errs = []
    k = rec.get("key")
    if k not in texts:
        return [f"{k}: not in the paper store"]
    if rec.get("none"):
        if rec.get("points"):
            errs.append(f"{k}: none=true with points")
        return errs
    pts = rec.get("points")
    if not isinstance(pts, list) or not pts or len(pts) > MAX_POINTS:
        return [f"{k}: points must be a list of 1-{MAX_POINTS}"]
    sources = [norm(t) for t in texts[k] if t]
    for i, p in enumerate(pts):
        w = f"{k}[{i}]"
        if p.get("claim") not in CLAIMS:
            errs.append(f"{w}: claim {p.get('claim')!r}")
        if p.get("measure") not in MEASURES:
            errs.append(f"{w}: measure {p.get('measure')!r}")
        if p.get("unit") not in UNITS:
            errs.append(f"{w}: unit {p.get('unit')!r}")
        nums = {}
        for f in ("value", "low", "high"):
            if p.get(f) is not None:
                if isinstance(p[f], bool) or not isinstance(p[f], (int, float)):
                    errs.append(f"{w}: {f} must be a number")
                else:
                    nums[f] = float(p[f])
        if "value" not in nums:
            errs.append(f"{w}: value is required")
            continue
        if not nums.get("low", nums["value"]) <= nums["value"] <= nums.get("high", nums["value"]):
            errs.append(f"{w}: need low <= value <= high")
        if not isinstance(p.get("label"), str) or not 3 <= len(p["label"]) <= 160:
            errs.append(f"{w}: label (3-160 chars) is required")
        q = norm(p.get("quote"))
        if len(q) < 8 or len(q) > 600:
            errs.append(f"{w}: quote must be 8-600 chars")
        elif not any(q in s for s in sources):
            errs.append(f"{w}: quote is not verbatim from the abstract or evidence-table row")
        if p.get("implied"):
            if not isinstance(p.get("derivation"), str) or len(p["derivation"]) < 8:
                errs.append(f"{w}: implied=true needs a derivation")
        elif q and not any(f in q for n in nums.values() for f in number_forms(n)):
            errs.append(f"{w}: no reported number appears in the quote (set implied with a derivation)")
        if p.get("subgroup") is not None and p["subgroup"] not in SUBGROUPS:
            errs.append(f"{w}: subgroup {p['subgroup']!r} (one of {sorted(SUBGROUPS)})")
        for f in ("horizon", "region"):
            if p.get(f) is not None and (not isinstance(p[f], str) or len(p[f]) > 60):
                errs.append(f"{w}: {f} must be a short string")
        extra = set(p) - {"claim", "measure", "unit", "value", "low", "high", "horizon", "region",
                          "label", "quote", "implied", "derivation", "subgroup"}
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
    texts = source_texts(datastore.read_jsonl(PAPERS))
    errs = [e for r in recs for e in validate(r, texts)]
    keys = [r.get("key") for r in recs]
    errs += [f"{k}: duplicate in batch" for k in {k for k in keys if keys.count(k) > 1}]
    if errs:
        sys.exit("merge_datapoints: rejected, nothing written:\n  " + "\n  ".join(errs))
    today = date.today().isoformat()
    rows = []
    for r in recs:
        out = {"key": r["key"], "extracted": today, "ai_generated": True}
        if r.get("none"):
            out["none"] = True
        else:
            out["points"] = [{f: p[f] for f in ("claim", "measure", "unit", "value", "low", "high", "horizon",
                                                 "region", "label", "quote", "implied", "derivation", "subgroup")
                              if p.get(f) is not None} for p in r["points"]]
        rows.append(out)
    datastore.append_jsonl(STORE, rows)
    n = sum(len(r.get("points") or []) for r in rows)
    print(f"merge_datapoints: {len(rows)} papers, {n} data points appended to {STORE.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:])
