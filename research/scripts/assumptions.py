#!/usr/bin/env python3
"""Why experts disagree: the assumptions behind each paper's numbers
(added 2026-10-31 at Bob's request; plan in the project's
why-they-disagree/plan.md).

Experts looking at the same developments reach different conclusions mostly
because they set a few assumptions differently: how much of the work AI can
do, how fast firms adopt it, whether it replaces or helps workers, how
capable it gets, over what horizon, and how the effect is estimated. DRIVERS
is that list, frozen like the other taxonomies (extend it, don't bypass it).

Two readers code each paper on the drivers:

  - the scheduled session, from `--pending`, with a verbatim quote for every
    value (merge_assumptions.py checks it against the abstract, the evidence
    table row or the curated reference's excerpts) →
    `research/data/paper_assumptions.jsonl` (append-only, latest per key wins);
  - Jev (convex/jevCoding.ts), on every collected paper from title and
    abstract → `research/data/jev_assumptions.jsonl`, and a check of each
    session quote ("does it document that value?", 0-1) →
    `research/data/jev_assumption_checks.jsonl`. Only Convex writes those.

`coded()` merges them for the site: the session's record always wins; a
Jev-only value counts only for a driver where Jev agrees with the session on
at least AGREE_MIN of at least OVERLAP_MIN papers both coded, and only at
confidence >= JEV_CONFIDENCE (Bob, 2026-10-31: "include Jev").

  python3 research/scripts/assumptions.py --pending [--limit 30]  # papers to code (JSON)
  python3 research/scripts/assumptions.py --agreement             # Jev vs session per driver (JSON)
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "research" / "scripts"))
import store as datastore  # noqa: E402

PAPERS = ROOT / "research" / "data" / "papers.jsonl"
STORE = ROOT / "research" / "data" / "paper_assumptions.jsonl"
JEV_STORE = ROOT / "research" / "data" / "jev_assumptions.jsonl"
JEV_CHECKS = ROOT / "research" / "data" / "jev_assumption_checks.jsonl"
DATAPOINTS = ROOT / "research" / "data" / "paper_datapoints.jsonl"

# driver -> the plain question, and its values with what each means. Frozen:
# convex/jevCoding.ts (ASSUMPTION_DRIVERS) asks Jev the same questions.
DRIVERS = {
    "task_exposure": {
        "question": "How much of the work can AI do?",
        "values": {
            "high": "a large share of tasks or jobs (roughly a quarter or more)",
            "moderate": "a moderate share of tasks or jobs",
            "low": "a small share of tasks or jobs (roughly under a tenth)",
        },
    },
    "adoption_speed": {
        "question": "How fast will firms and workers take AI up?",
        "values": {
            "fast": "within a few years",
            "gradual": "over a decade or more",
            "slow": "slowly, held back by costs, skills or barriers",
        },
    },
    "substitution": {
        "question": "Does AI replace workers or help them?",
        "values": {
            "replaces": "mostly replaces workers' tasks",
            "augments": "mostly helps workers do more or better",
            "both": "both, depending on the task or worker",
        },
    },
    "capability_path": {
        "question": "How capable will AI get, and how soon?",
        "values": {
            "transformative": "reaches human-level or broadly transformative capability within years",
            "steady": "keeps improving at a steady pace",
            "current": "roughly today's capabilities, no big jump assumed",
        },
    },
    "reallocation": {
        "question": "Will new tasks and jobs appear fast enough?",
        "values": {
            "strong": "new tasks and jobs absorb displaced workers, as in past technology waves",
            "weak": "new work lags behind or falls short of what is displaced",
        },
    },
    "bottlenecks": {
        "question": "What holds gains back even if AI is capable?",
        "values": {
            "binding": "bottlenecks (tasks AI can't do, energy, compute, regulation, organisation) limit gains",
            "minor": "bottlenecks matter little for the result",
        },
    },
    "method": {
        "question": "How is the effect estimated?",
        "values": {
            "experiment": "an experiment with workers or firms",
            "observational": "observed data on AI use, adoption or outcomes",
            "task_scaling": "task- or job-level exposure or savings scaled up to the economy",
            "historical": "by analogy with past technologies such as electricity or computers",
            "growth_model": "a macroeconomic or growth model",
            "survey": "a survey of firms, workers, experts or the public",
            "judgment": "an expert's or insider's own judgment",
        },
    },
    "time_horizon": {
        "question": "Over what period?",
        "values": {
            "short": "the next few years (up to about five)",
            "decade": "about ten years",
            "long": "the longer run or a steady state",
        },
    },
    "distribution": {
        "question": "Who captures the gains?",
        "values": {
            "workers": "workers, through wages or easier work",
            "capital": "firms and the owners of capital",
            "depends_policy": "it depends on policy and institutions",
        },
    },
}
NOT_STATED = "not_stated"

AGREE_MIN = 0.75
OVERLAP_MIN = 10
JEV_CONFIDENCE = 0.7
CHECK_MIN = 0.5  # a session value Jev scores below this is listed for recheck


def latest(rows, key="key"):
    out = {}
    for r in rows:
        if r.get(key):
            out[r[key]] = r
    return out


def session_values(rec):
    """driver -> {value, quote} from one session record ({} for none: true)."""
    return {a["driver"]: a for a in (rec or {}).get("assumptions") or []}


def jev_values(rec):
    """driver -> {value, confidence} from one Jev record, not_stated dropped."""
    return {d: a for d, a in ((rec or {}).get("assumptions") or {}).items()
            if a.get("value") not in (None, NOT_STATED)}


def agreement(session, jev):
    """driver -> {overlap, agree, rate, trusted}: on papers the session coded
    for that driver and Jev read, how often Jev picks the same value."""
    out = {}
    for d in DRIVERS:
        n = agree = 0
        for k, rec in session.items():
            s = session_values(rec).get(d)
            j = ((jev.get(k) or {}).get("assumptions") or {}).get(d)
            if s and j:
                n += 1
                agree += j.get("value") == s["value"]
        rate = agree / n if n else 0.0
        out[d] = {"overlap": n, "agree": agree, "rate": round(rate, 2),
                  "trusted": n >= OVERLAP_MIN and rate >= AGREE_MIN}
    return out


def load():
    """(session records, Jev records), each paper key -> latest record."""
    return (latest(datastore.read_jsonl(STORE)), latest(datastore.read_jsonl(JEV_STORE)))


def coded(session=None, jev=None):
    """paper key -> driver -> {value, by: "session"|"jev", quote?, confidence?}:
    the session's quote-checked values, plus Jev's where it is trusted."""
    if session is None or jev is None:
        session, jev = load()
    trust = agreement(session, jev)
    out = {}
    for k, rec in jev.items():
        for d, a in jev_values(rec).items():
            if trust[d]["trusted"] and (a.get("confidence") or 0) >= JEV_CONFIDENCE and a["value"] in DRIVERS[d]["values"]:
                out.setdefault(k, {})[d] = {"value": a["value"], "by": "jev", "confidence": a.get("confidence")}
    for k, rec in session.items():
        vals = session_values(rec)
        if vals or rec.get("none"):
            # the session's record replaces Jev's reading of the whole paper
            out[k] = {d: {"value": a["value"], "by": "session", "quote": a.get("quote")} for d, a in vals.items()}
    return {k: v for k, v in out.items() if v}


def pending(limit):
    import assess
    import merge_datapoints as md
    import references
    papers = datastore.read_jsonl(PAPERS)
    published = assess.published_keys(papers)
    session, jev = load()
    checks = latest(datastore.read_jsonl(JEV_CHECKS), key="ref")
    points = latest(datastore.read_jsonl(DATAPOINTS))
    refs = references.load()
    bench = assess.benchmark_keys()
    texts = md.source_texts(papers)
    by_key = {p["key"]: p for p in papers}
    recheck = []
    for ref, c in checks.items():
        k, d = ref.rsplit("|", 1)
        s = session_values(session.get(k)).get(d)
        if s and s["value"] == c.get("value") and (c.get("documented") or 0) < CHECK_MIN:
            recheck.append({"key": k, "driver": d, "value": s["value"], "quote": s.get("quote"),
                            "documented": c.get("documented")})
    rows = []
    for p in papers:
        k = p["key"]
        if k not in published or k in session:
            continue
        curated = bool(references.all_for_paper(p, refs))
        has_points = bool((points.get(k) or {}).get("points"))
        # every published paper with text is coded (2026-11-03, Bob: "ramp up the
        # coding"); curated, benchmark and charted papers still come first
        if not any(t for t in texts.get(k) or []):
            continue
        rank = (not curated, k not in bench, not has_points, -(p.get("cited_by") or 0))
        rows.append((rank, p))
    rows.sort(key=lambda t: t[0])
    out = []
    for _, p in rows[:limit]:
        k = p["key"]
        out.append({
            "key": k, "title": p.get("title"), "date": p.get("date"), "venue": p.get("venue"),
            "texts": [t[:3000] for t in texts.get(k) or [] if t],
            "points": [x.get("label") for x in (points.get(k) or {}).get("points") or []],
            "jev": {d: a for d, a in ((jev.get(k) or {}).get("assumptions") or {}).items()},
        })
    print(json.dumps({
        "instructions": ("For each paper return {key, assumptions:[{driver, value, quote}]} or "
                         "{key, none:true}. Code a driver only when the paper's own words state or "
                         "plainly rely on it, with a verbatim quote from one of `texts` (8-600 chars). "
                         "Leave a driver out when the text doesn't say: not stated is the common case. "
                         "No outside knowledge, no judgement of the authors. `jev` is Jev's reading of "
                         "the abstract: a hint, never a source. `recheck` lists your earlier values whose "
                         "quote Jev scored weak: re-code those papers with a quote that documents the "
                         "value, or leave the driver out."),
        "drivers": {d: {"question": s["question"], "values": s["values"]} for d, s in DRIVERS.items()},
        "papers": out,
        "recheck": recheck,
    }, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pending", action="store_true")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--agreement", action="store_true")
    a = ap.parse_args()
    if a.pending:
        pending(a.limit)
    elif a.agreement:
        session, jev = load()
        print(json.dumps({"session_papers": len(session), "jev_papers": len(jev),
                          "drivers": agreement(session, jev)}, indent=1))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
