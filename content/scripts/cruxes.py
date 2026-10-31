#!/usr/bin/env python3
"""Crux notes: why experts disagree on each debate question (added 2026-10-31
at Bob's request; plan in the project's why-they-disagree/plan.md).

One record per debate question in the `content/data/crux_notes.jsonl` store
(append-only, latest per claim wins), written by the scheduled session every
two weeks with the claim notes (`pending.py --type crux_note`) and merged by
`merge_content.py --type crux_note`, which calls validate() here:

  {"claim": "productivity",
   "spread": "one plain sentence on how far apart the numbers or positions are",
   "cruxes": [                                   # 3 to 5, each a different driver
     {"driver": "task_exposure",                 # research/scripts/assumptions.py: DRIVERS
      "question": "How much of the work can AI do?",
      "positions": [                             # 2 or 3, disjoint driver values
        {"values": ["low"], "label": "A small share",
         "view": "plain sentence on what this side expects and why",
         "examples": ["<paper key>", ...]},      # 1 to 3, published, coded with one of `values`
        ...],
      "settle": "plain sentence: the evidence that would move the answer"}],
   "sources": [...]}                             # merge_content.py source items

The page counts, for each position, the published papers on the question
whose coded assumption (assumptions.coded(): the session's quote-checked
values, plus Jev's where trusted) takes one of the position's values, and
says which reader coded them. Text fields are plain (no markup) and pass the
characterization deny-list: a crux is about assumptions and evidence, never
about the people or their motives.
"""
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "research" / "scripts"))
import store as datastore  # noqa: E402
import debate  # noqa: E402

STORE = ROOT / "content" / "data" / "crux_notes.jsonl"
SCREENS = ROOT / "research" / "data" / "paper_screens.jsonl"
DATAPOINTS = ROOT / "research" / "data" / "paper_datapoints.jsonl"
STALE_DAYS = 14
MAX = {"spread": 240, "question": 120, "label": 60, "view": 280, "settle": 280}
MARKUP_RE = re.compile(r"<|\]\(|\*\*|https?://|`")


def claim_keys(claim, published, screens, points):
    """Published paper keys that bear on a debate question: the Claude screen
    lists it, or the paper has a data point for it."""
    out = set()
    for k in published:
        if claim in ((screens.get(k) or {}).get("questions") or []):
            out.add(k)
        elif any(x.get("claim") == claim for x in (points.get(k) or {}).get("points") or []):
            out.add(k)
    return out


def tally(claim_paper_keys, coded, driver):
    """value -> [(key, by)] for one driver among a question's papers."""
    out = {}
    for k in sorted(claim_paper_keys):
        a = (coded.get(k) or {}).get(driver)
        if a:
            out.setdefault(a["value"], []).append((k, a["by"]))
    return out


class Data:
    """Everything validate() and pending() read, loaded once."""

    def __init__(self):
        import assess
        import assumptions
        papers = datastore.read_jsonl(assumptions.PAPERS)
        self.papers = {p["key"]: p for p in papers}
        self.published = assess.published_keys(papers)
        self.screens = debate.latest_scoped(datastore.read_jsonl(SCREENS))
        self.points = {r["key"]: r for r in datastore.read_jsonl(DATAPOINTS) if r.get("key")}
        self.coded = assumptions.coded()
        self.drivers = assumptions.DRIVERS

    def keys_for(self, claim):
        return claim_keys(claim, self.published, self.screens, self.points)


def plain(rec, field, where, errors, required=True):
    import merge_explainers
    v = rec.get(field)
    if v is None and not required:
        return True
    if not (isinstance(v, str) and v.strip()):
        errors.append(f"{where}: {field} must be a non-empty string")
        return False
    ok = True
    if len(v) > MAX[field]:
        errors.append(f"{where}: {field} exceeds {MAX[field]} chars ({len(v)})")
        ok = False
    if MARKUP_RE.search(v):
        errors.append(f"{where}: {field} must be plain text (no markup or links)")
        ok = False
    m = merge_explainers.DENY_RE.search(v)
    if m:
        errors.append(f"{where}: {field} uses characterization/hype term {m.group(0)!r}")
        ok = False
    return ok


def validate(rec, data, where, errors):
    claim = rec.get("claim")
    if claim not in debate.QUESTIONS:
        errors.append(f"{where}: claim must be one of {', '.join(debate.QUESTIONS)}")
        return False
    ok = plain(rec, "spread", where, errors)
    cruxes = rec.get("cruxes")
    if not (isinstance(cruxes, list) and 3 <= len(cruxes) <= 5):
        errors.append(f"{where}: cruxes must be a list of 3 to 5")
        return False
    keys = data.keys_for(claim)
    seen = set()
    for i, c in enumerate(cruxes):
        w = f"{where}: cruxes[{i}]"
        if not isinstance(c, dict):
            errors.append(f"{w}: must be an object")
            ok = False
            continue
        d = c.get("driver")
        if d not in data.drivers:
            errors.append(f"{w}: driver {d!r} (allowed: {', '.join(data.drivers)})")
            ok = False
            continue
        if d in seen:
            errors.append(f"{w}: driver {d} used twice")
            ok = False
        seen.add(d)
        ok &= plain(c, "question", w, errors)
        ok &= plain(c, "settle", w, errors)
        positions = c.get("positions")
        if not (isinstance(positions, list) and 2 <= len(positions) <= 3):
            errors.append(f"{w}: positions must be a list of 2 or 3")
            ok = False
            continue
        used = set()
        for j, pos in enumerate(positions):
            pw = f"{w}.positions[{j}]"
            if not isinstance(pos, dict):
                errors.append(f"{pw}: must be an object")
                ok = False
                continue
            ok &= plain(pos, "label", pw, errors)
            ok &= plain(pos, "view", pw, errors)
            vals = pos.get("values")
            if not (isinstance(vals, list) and vals and all(v in data.drivers[d]["values"] for v in vals)):
                errors.append(f"{pw}: values must be a non-empty list of {d} values "
                              f"({', '.join(data.drivers[d]['values'])})")
                ok = False
                continue
            if used & set(vals):
                errors.append(f"{pw}: values overlap another position")
                ok = False
            used |= set(vals)
            ex = pos.get("examples")
            if not (isinstance(ex, list) and 1 <= len(ex) <= 3):
                errors.append(f"{pw}: examples must list 1 to 3 paper keys")
                ok = False
                continue
            for k in ex:
                a = (data.coded.get(k) or {}).get(d)
                if k not in keys:
                    errors.append(f"{pw}: example {k!r} is not a published paper on {claim}")
                    ok = False
                elif not a or a["value"] not in vals:
                    errors.append(f"{pw}: example {k!r} is not coded {d} = {'/'.join(vals)}")
                    ok = False
    import merge_content
    ok &= merge_content.check_sources(rec, "sources", set(data.papers), where, errors)
    return ok


def pending(limit):
    """Questions whose crux note is missing or older than STALE_DAYS, each
    with the coded papers per driver to choose cruxes and examples from."""
    import assumptions
    data = Data()
    notes = {r["claim"]: r for r in datastore.read_jsonl(STORE) if r.get("claim")}
    today = date.today()
    out = []
    for claim, question in debate.QUESTIONS.items():
        rec = notes.get(claim)
        if rec and (today - date.fromisoformat(rec["updated"])).days <= STALE_DAYS:
            continue
        keys = data.keys_for(claim)
        drivers = {}
        for d in assumptions.DRIVERS:
            t = tally(keys, data.coded, d)
            if t:
                drivers[d] = {v: [{"key": k, "by": by, "title": data.papers[k].get("title"),
                                   "quote": (data.coded[k][d].get("quote") or None)}
                                  for k, by in rows] for v, rows in t.items()}
        out.append({"claim": claim, "question": question, "papers": len(keys),
                    "reason": "missing" if not rec else f"stale (updated {rec['updated']})",
                    "drivers": drivers})
    return {"instructions": ("Per question, pick the 3-5 drivers that most separate the published "
                             "papers' numbers and positions; give each 2-3 positions as disjoint sets of "
                             "driver values, a plain view per side, 1-3 example papers coded with those "
                             "values, and what evidence would settle it. Plain text, no names of motives, "
                             "no ranking words. Then merge_content.py --type crux_note."),
            "drivers": {d: {"question": s["question"], "values": s["values"]}
                        for d, s in assumptions.DRIVERS.items()},
            "questions": out[:limit]}
