#!/usr/bin/env python3
"""Decision models: how valid is each collected paper, and how useful is it?

Two transparent, criteria-based scores per paper (0-100), combined by a
fixed decision matrix into one curation decision:

  validity   — how much weight the paper's design and outlet can bear
               identification (design) · outlet · sample & data ·
               transparency · scrutiny (age-adjusted citations) ·
               generalizability (appraisal only)
  usefulness — how much the paper helps a reader of this guide
               topical fit · debate linkage · quantified findings ·
               recency · signatory connection · already used in the guide

  decision   — core · supporting · caution · background · low-priority ·
               needs-review (no abstract: nothing to assess) ·
               off-topic (the AI relevance screen said "out")

Every criterion records its rating (0-1), its weight, and a plain-language
reason, so a reader can see exactly why a paper landed where it did.
Criteria that do not apply (no sample in a theory paper, no citation count
for arXiv) are marked n/a and the remaining weights are renormalized —
missing data never counts against a paper.

Inputs, most authoritative first:
  0. research/data/paper_screens.jsonl and jev_screens.jsonl — the scope
     screens: does the paper bear on at least one of the five debate
     questions (scripts/debate.py)? One written by the scheduled session
     (merge_screens.py), one by Jev in Convex (convex/jev.ts); only their
     latest debate-scoped verdict counts. Both "in" are required before a
     paper is published (benchmarks, curated and guide-cited papers
     excepted); either "out" makes the decision off-topic.
  1. research/data/paper_appraisals.jsonl — AI-in-the-loop appraisals
     (written by the scheduled session from the abstract, validated by
     merge_appraisals.py). They override the rule-based design inference
     and rate criteria that metadata cannot (sample, generalizability,
     decision relevance).
  2. research/paper/evidence_table.csv — hand-coded study designs.
  3. research/data/paper_explainers.jsonl — method_type.
  4. Keyword rules over title + abstract + venue metadata.

The model is a curation aid, not a verdict on the authors: it rates what a
study's design can support, from what the store records. Weights, tiers and
enums are frozen (like the other taxonomies) so assessments stay comparable
day to day — change them deliberately, in one commit, with a note in
research/PLAN.md.

Usage:
  python3 research/scripts/assess.py                 # → research/ASSESSMENT.md
  python3 research/scripts/assess.py --key <key>     # one paper's breakdown (JSON)
  python3 research/scripts/assess.py --pending-appraisals [--limit N]
                                                     # papers to appraise (JSON)
  python3 research/scripts/assess.py --pending-screens [--limit N]
                                                     # papers to screen in/out (JSON)
"""
import argparse
import csv
import io
import json
import math
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PAPERS = ROOT / "research" / "data" / "papers.jsonl"
APPRAISALS = ROOT / "research" / "data" / "paper_appraisals.jsonl"
SCREENS = ROOT / "research" / "data" / "paper_screens.jsonl"
# Jev's verdicts (convex/jev.ts appends them to this store in Convex; never a file)
JEV_SCREENS = ROOT / "research" / "data" / "jev_screens.jsonl"
DECISIONS_CSV = ROOT / "research" / "data" / "decisions.csv"
EXPLAINERS = ROOT / "research" / "data" / "paper_explainers.jsonl"
EVIDENCE_TABLE = ROOT / "research" / "paper" / "evidence_table.csv"
REPORT = ROOT / "research" / "ASSESSMENT.md"
REFERENCES = ROOT / "research" / "references"
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)
import debate  # noqa: E402  (scripts/debate.py: the five debate questions)

# ------------------------------------------------------------ frozen enums --

# Study designs, strongest causal identification first. Shared with
# merge_appraisals.py (DESIGNS) — extend there and here together.
DESIGNS = ["rct", "quasi-experimental", "experiment", "meta-analysis",
           "observational", "simulation-or-projection", "survey",
           "qualitative", "theory", "review", "dataset-or-tool",
           "commentary", "unknown"]

DESIGN_LABELS = {
    "rct": "Randomized controlled trial",
    "quasi-experimental": "Quasi-experiment (DiD, IV, RDD, natural experiment)",
    "experiment": "Experiment (randomization not stated)",
    "meta-analysis": "Meta-analysis / systematic review",
    "observational": "Observational study (panel or large-sample data)",
    "simulation-or-projection": "Simulation, projection or exposure model",
    "survey": "Survey / cross-sectional",
    "qualitative": "Qualitative / case study",
    "theory": "Theory / formal model",
    "review": "Narrative review",
    "dataset-or-tool": "Dataset, index or tool",
    "commentary": "Commentary / policy discussion",
    "unknown": "Design not identifiable",
}

# Identification strength for causal claims about AI's economic effects,
# loosely following the Maryland Scientific Methods Scale used in economic
# policy evaluation (5 = randomized … 1 = correlation / no comparison).
DESIGN_STRENGTH = {
    "rct": 1.0, "quasi-experimental": 0.85, "experiment": 0.75,
    "meta-analysis": 0.8, "observational": 0.55,
    "simulation-or-projection": 0.4, "survey": 0.35, "qualitative": 0.3,
    "theory": 0.45, "review": 0.4, "dataset-or-tool": 0.45,
    "commentary": 0.2, "unknown": 0.2,
}
NON_EMPIRICAL = {"theory", "review", "commentary", "simulation-or-projection",
                 "dataset-or-tool"}

OUTLET_STRENGTH = {
    "journal": (1.0, "academic journal (typically peer-reviewed)"),
    "conference": (0.75, "conference proceedings (usually reviewed)"),
    "working-paper": (0.7, "working paper (pre-review; NBER-style series are screened)"),
    "preprint": (0.5, "preprint (not yet peer-reviewed)"),
    "book": (0.5, "book / book series (editorial review)"),
    "industry-report": (0.35, "industry or consultancy report (outside peer review)"),
    "registry": (0.3, "trial registration (a plan, not results)"),
    "unknown": (0.3, "venue not recorded"),
}

# Research institutions and official bodies: their working papers and
# reports are not journal peer-reviewed but go through institutional review
# (calibrated against the benchmark set in research/references/).
INSTITUTIONAL_RE = re.compile(
    r"\b(imf|oecd|bis\b|ecb|european central bank|federal reserve|central bank|"
    r"banque de france|bank of england|world bank|nber|brookings|"
    r"penn wharton|budget model|cbo|congressional budget)\b", re.I)
INSTITUTIONAL_STRENGTH = (0.85, "research institution or official body "
                          "(institutional review, not journal peer review)")

# AI labs' own research teams (OpenAI, Anthropic, METR, Epoch AI…): often
# rich proprietary data, but unreviewed, and the lab has a stake in the
# answer — weighted like a preprint, above a consultancy report.
LAB_STRENGTH = (0.5, "AI lab's own research (not peer reviewed; the lab has a "
                "commercial interest in the findings)")

# A projection whose inputs are anchored in measured estimates (task-level
# gains, exposure, adoption) or an explicit calibrated model carries more
# weight than a free-standing scenario.
ANCHORED_RE = re.compile(
    r"task-based|existing (empirical )?estimates|empirical literature|"
    r"calibrat|growth accounting|integrated assessment|"
    r"(based on|using) (studies|estimates|evidence)|"
    r"total factor productivity|\btfp\b", re.I)
ANCHORED_PROJECTION = 0.65

RATING = {"high": 1.0, "medium": 0.6, "low": 0.25}   # "unclear" → n/a

VALIDITY_WEIGHTS = {"identification": 40, "outlet": 20, "sample": 15,
                    "transparency": 10, "scrutiny": 10, "generalizability": 5}
USEFULNESS_WEIGHTS = {"topical": 30, "debate": 20, "quantified": 20,
                      "recency": 10, "connection": 10, "used": 10}

TIER_CUTS = [(70, "high"), (45, "moderate"), (0, "low")]
DECISIONS = {
    ("high", "high"): "core", ("high", "moderate"): "supporting",
    ("high", "low"): "background",
    ("moderate", "high"): "supporting", ("moderate", "moderate"): "supporting",
    ("moderate", "low"): "background",
    ("low", "high"): "caution", ("low", "moderate"): "caution",
    ("low", "low"): "low-priority",
}
DECISION_LABELS = {
    "core": ("Core evidence", "Strong design and directly useful for the debate — lead with it."),
    "supporting": ("Supporting evidence", "Sound enough and relevant — use alongside core studies."),
    "caution": ("Use with caution", "Relevant to the debate, but the design carries limited weight — cite with its caveats."),
    "background": ("Background", "Solid but only loosely tied to the debate — context, not evidence for a claim."),
    "low-priority": ("Low priority", "Weak fit and limited design weight — kept in the collection, not surfaced."),
    "needs-review": ("Needs review", "No abstract in the store — the model has too little to assess."),
    "off-topic": ("Off topic", "The scope screens judged it unrelated to the five debate questions — held."),
}
DECISION_ORDER = ["core", "supporting", "caution", "background",
                  "low-priority", "needs-review", "off-topic"]

# The publish gate (search → evaluate → publish): only these decisions reach
# the site and the daily digest. Held papers stay in the append-only store
# and are re-evaluated on every run, so a later appraisal can release them.
# Since 2026-10-20 (Bob) a paper also needs the AI relevance screen's "in"
# before it publishes — the keyword rules alone let too many CS and non-AI
# papers through. Benchmarks, curated backfills and papers the guide already
# cites always publish.
PUBLISH_DECISIONS = {"core", "supporting", "caution", "background"}
SCREEN_VERDICTS = ["in", "out"]

THEME_CLAIM = {"Productivity & Firms": "productivity", "Labor & Work": "jobs",
               "Inequality & Society": "inequality",
               "Policy & Governance": "regulation", "Growth & Macro": "pace"}

# ------------------------------------------------------------- rule layer --

DESIGN_RULES = [  # first match wins
    ("meta-analysis", r"meta-analy|systematic (literature )?review|scoping review"),
    ("rct", r"randomi[sz]ed|randomly (assigned|allocated|exposed|given|selected)|"
            r"random assignment|"
            r"controlled trial|\brcts?\b|field experiment|a/b test"),
    ("quasi-experimental", r"difference-in-difference|diff-in-diff|\bdid\b|"
                           r"regression discontinuity|instrumental variable|"
                           r"natural experiment|event[- ]study|synthetic control|"
                           r"staggered (adoption|roll-?out)|exogenous (variation|shock)|"
                           r"quasi-experiment"),
    ("experiment", r"\bexperiment(s|al)?\b|lab study|laboratory study"),
    ("review", r"literature review|we review|this review|review of (the )?"
               r"(literature|evidence|research)|survey of the literature"),
    ("simulation-or-projection", r"simulat|projection|scenario|calibrat|"
                                 r"we (predict|project|forecast)|"
                                 r"(will|would|should|likely to) (boost|raise|increase|add)|"
                                 r"gains .{0,40}likely to be|over the next (decade|ten years)|"
                                 r"by 20[3-9]\d|(medium|long)[- ]term productivity gains|"
                                 r"general equilibrium|forecast|exposure (index|score|measure)|"
                                 r"exposure to (ai|generative|large language)|"
                                 r"could (raise|boost|increase|add|have)|"
                                 r"(tasks|jobs|occupations|workers) (could be |may be )?"
                                 r"(affected|impacted|exposed)|potential (implications|impacts?)"),
    ("observational", r"panel data|fixed effects|administrative data|firm-level|"
                      r"empirical (study|analysis)|bibliometric|scientometric|"
                      r"(\d[\d,]*) (job )?(vacancies|postings|publications|"
                      r"repositories|pull requests|apps|patents)|"
                      r"establishment-level|matched employer|longitudinal|microdata|"
                      r"job postings?|we (estimate|regress)|regression|"
                      r"(\d[\d,]*) (firms|workers|companies|establishments)"),
    ("survey", r"\bsurvey(ed)?\b|questionnaire|respondents|likert"),
    ("qualitative", r"case stud|interview|qualitative|focus group|ethnograph"),
    ("theory", r"theoretical|we (develop|build|propose) a (simple |formal |dynamic |"
               r"general |task-based )?(model|framework)|in (a|our) model|"
               r"\bwe (show|prove) that\b|equilibrium|\bwe argue\b|o-ring|"
               r"optimal (contract|policy|tax)|comparative statics"),
    ("dataset-or-tool", r"(we|this (paper|work|study)) (introduces?|presents?|"
                        r"releases?|constructs?|proposes?|builds?) (an?|the) "
                        r"([\w-]+ ){0,3}(dataset|benchmark|index|database|tool|"
                        r"system|architecture|pipeline|algorithm)"),
]
DESIGN_RES = [(d, re.compile(p, re.I)) for d, p in DESIGN_RULES]

EXPLAINER_DESIGN = {"experiment": "experiment", "observational": "observational",
                    "macro-projection": "simulation-or-projection",
                    "survey": "survey", "review": "review", "theory": "theory",
                    "dataset-or-tool": "dataset-or-tool",
                    "policy-analysis": "commentary", "commentary": "commentary"}

TRANSPARENCY_RE = re.compile(
    r"pre-?regist|registered report|replication (package|files|data)|"
    r"(data|code) (are|is) (publicly )?available|open[- ]source (code|data)|"
    r"we (release|make available|publish) (our |the )?(code|data)", re.I)
CONVENIENCE_RE = re.compile(r"convenience sampl|purposive sampl|snowball sampl|"
                            r"\bpilot study\b", re.I)
LARGE_DATA_RE = re.compile(r"administrative (data|records)|census|nationally "
                           r"representative|universe of|population-wide|"
                           r"millions? of|matched employer", re.I)
N_RE = re.compile(r"(?:\bn\s*=\s*|\b)(\d{1,3}(?:,\d{3})+|\d+)\s*"
                  r"(?:k\b|thousand\b|million\b)?\s*(?:[a-z-]+\s){0,2}?"
                  r"(participants|respondents|workers|employees|firms|companies|"
                  r"subjects|professionals|developers|individuals|households|"
                  r"students|users|agents|consultants|establishments|"
                  r"observations|job postings|postings|patents|occupations|"
                  r"countries|teachers|physicians|lawyers|freelancers)", re.I)
N_SCALE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(million|thousand|k)\s+"
                        r"(?:[a-z-]+\s){0,2}?(participants|respondents|workers|"
                        r"employees|firms|users|individuals|households|"
                        r"observations|job postings|postings|patents)", re.I)
ECON_OUTCOME_RE = re.compile(
    r"\b(labou?r markets?|employment|unemployment|wages?|earnings|income|gdp|"
    r"economic growth|growth|macroeconom\w*|(total factor |labou?r )?productivity|"
    r"inequality|workers?|occupations?|jobs?|firms?|hiring|layoffs?|displacement|"
    r"welfare|tax(es|ation)?|investment|prices?|inflation|economy|economic|"
    r"skill premium|demand for (labou?r|skills?)|output|profits?|tfp|"
    r"growth rates?)\b", re.I)
QUANT_RE = re.compile(r"\d+(?:\.\d+)?\s*(%|percent|percentage points?|pp\b|"
                      r"standard deviations?|\bsd\b|basis points)|"
                      r"elasticit|\$\s?\d|\d+(?:\.\d+)?\s*(times|x)\s|"
                      r"(rose|fell|increased|decreased|declined|grew|reduced)"
                      r" by \d", re.I)

_PREPRINT_HINTS = ("ssrn", "preprint", "research square", "zenodo", "osf",
                   "rxiv", "arxiv")


def venue_type(source, venue):
    """Outlet type; mirrors site/build.py:venue_type (keep in step)."""
    v = (venue or "").lower()
    if source == "nber":
        return "working-paper"
    if source == "arxiv":
        return "preprint"
    if source in ("manual", "lab"):
        return "industry-report"
    if not v:
        return "unknown"
    if any(h in v for h in _PREPRINT_HINTS):
        return "preprint"
    if "working paper" in v or "discussion paper" in v:
        return "working-paper"
    if "proceedings" in v or "conference" in v:
        return "conference"
    if "book series" in v or "lecture notes" in v:
        return "book"
    if "registered" in v or "trial" in v or "registry" in v:
        return "registry"
    return "journal"


def paper_year(date_str):
    m = re.search(r"\d{4}", str(date_str or ""))
    return int(m.group()) if m else None


def infer_design(text):
    for design, rx in DESIGN_RES:
        m = rx.search(text)
        if m:
            return design, m.group(0)
    return None, None


def sample_size(text):
    """Largest stated sample size in the abstract, or None."""
    best = None
    for m in N_SCALE_RE.finditer(text):
        mult = 1e6 if m.group(2).lower() == "million" else 1e3
        best = max(best or 0, int(float(m.group(1)) * mult))
    for m in N_RE.finditer(text):
        n = int(m.group(1).replace(",", ""))
        if 1900 <= n <= 2100 and "," not in m.group(1):
            continue  # a year, not a sample
        best = max(best or 0, n)
    return best


# ------------------------------------------------------------ data access --

def _jsonl(path):
    return datastore.read_jsonl(path)


def load_papers():
    return list(_jsonl(PAPERS))


def project_cited_keys():
    """Keys cited elsewhere in the guide (same sources as collect.py)."""
    keys = set()
    for path, field in [(ROOT / "content" / "data" / "claim_notes.jsonl", "sources"),
                        (ROOT / "content" / "data" / "explainers.jsonl", "sources"),
                        (ROOT / "network" / "data" / "stances.jsonl", "evidence")]:
        for r in _jsonl(path):
            for s in r.get(field) or []:
                if isinstance(s, dict) and s.get("paper_key"):
                    keys.add(s["paper_key"])
    for row in evidence_rows():
        if (row.get("paper_key") or "").strip():
            keys.add(row["paper_key"].strip())
    return keys


def evidence_rows():
    if not EVIDENCE_TABLE.exists():
        return []
    with open(EVIDENCE_TABLE, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def benchmark_keys():
    """Store keys of the hand-picked benchmark papers — reference lists in
    research/references/ marked {"benchmark": "core"}. They calibrate the
    model and are always decided core (see assess_paper)."""
    want_dois, want_titles = set(), set()
    for path in sorted(REFERENCES.glob("*.json")):
        spec = json.loads(path.read_text(encoding="utf-8"))
        if spec.get("benchmark") != "core":
            continue
        for ref in spec.get("references", []):
            if ref.get("doi"):
                want_dois.add(ref["doi"].lower())
            want_titles.add(_norm_title(ref.get("title")))
    keys = set()
    for p in _jsonl(PAPERS):
        if (p.get("doi") or "").lower() in want_dois or \
                _norm_title(p.get("title")) in want_titles:
            keys.add(p["key"])
    return keys


def load_context():
    """Everything assess_paper needs besides the paper itself."""
    latest = lambda path: {r.get("key"): r for r in _jsonl(path)}  # noqa: E731
    return {
        "appraisals": latest(APPRAISALS),
        # only debate-scoped verdicts count; the latest one per key is the truth
        "screens": debate.latest_scoped(_jsonl(SCREENS)),
        "jev": debate.latest_scoped(_jsonl(JEV_SCREENS)),
        "explainers": latest(EXPLAINERS),
        "table_designs": {r["paper_key"].strip(): r.get("design") or ""
                          for r in evidence_rows()
                          if (r.get("paper_key") or "").strip()},
        "cited": project_cited_keys(),
        "benchmarks": benchmark_keys(),
        "today": date.today(),
    }


# ------------------------------------------------------------- the models --

def _crit(name, rating, weight, reason, basis="rules"):
    return {"criterion": name, "rating": None if rating is None else round(rating, 2),
            "weight": weight, "reason": reason, "basis": basis}


def _score(criteria):
    live = [c for c in criteria if c["rating"] is not None]
    total = sum(c["weight"] for c in live)
    if not total:
        return 0
    return round(100 * sum(c["rating"] * c["weight"] for c in live) / total)


def _tier(score):
    return next(t for cut, t in TIER_CUTS if score >= cut)


def _design(p, ctx, text):
    ap = ctx["appraisals"].get(p["key"])
    if ap and ap.get("design") in DESIGNS:
        return ap["design"], "appraisal", "coded by the AI appraisal from the abstract"
    td = ctx["table_designs"].get(p["key"])
    if td:
        d, hit = infer_design(td)
        if d:
            return d, "evidence-table", f"hand-coded in the living paper's evidence table as “{td}”"
    ex = ctx["explainers"].get(p["key"])
    if ex and ex.get("method_type") in EXPLAINER_DESIGN:
        d = EXPLAINER_DESIGN[ex["method_type"]]
        refined, hit = infer_design(text)
        if d == "experiment" and refined == "rct":
            d = "rct"
        if d == "observational" and refined == "quasi-experimental":
            d = "quasi-experimental"
        return d, "explainer", f"explainer method type “{ex['method_type']}”"
    d, hit = infer_design(text)
    if d:
        return d, "rules", f"abstract mentions “{hit}”"
    return "commentary", "rules", "no empirical design terms found in the abstract"


def validity(p, ctx, text, design, d_basis, d_reason):
    ap = ctx["appraisals"].get(p["key"]) or {}
    crits = []

    # identification
    strength = DESIGN_STRENGTH[design]
    ident_reason = f"{DESIGN_LABELS[design]} — {d_reason}"
    if design == "simulation-or-projection":
        m = ANCHORED_RE.search(text)
        if m:
            strength = ANCHORED_PROJECTION
            ident_reason += f"; anchored in measured estimates (“{m.group(0)}”)"
    if design in NON_EMPIRICAL and design != "simulation-or-projection":
        ident_reason += "; rates causal identification, not the soundness of its argument"
    basis = "appraisal" if d_basis == "appraisal" else "rules"
    if ap.get("identification") in RATING:
        strength = (strength + RATING[ap["identification"]]) / 2
        ident_reason += f"; appraisal rates identification {ap['identification']}"
        basis = "appraisal"
    crits.append(_crit("identification", strength, VALIDITY_WEIGHTS["identification"],
                       ident_reason, basis))

    # outlet
    vt = venue_type(p.get("source"), p.get("venue"))
    r, why = OUTLET_STRENGTH[vt]
    if vt != "journal" and INSTITUTIONAL_RE.search(
            " ".join(filter(None, [p.get("venue"), p.get("url"), p.get("source")]))):
        r, why = INSTITUTIONAL_STRENGTH
    if p.get("source") == "lab":
        r, why = LAB_STRENGTH
    crits.append(_crit("outlet", r, VALIDITY_WEIGHTS["outlet"], why))

    # sample & data
    if ap.get("sample") in RATING:
        crits.append(_crit("sample", RATING[ap["sample"]], VALIDITY_WEIGHTS["sample"],
                           f"appraisal rates sample/data {ap['sample']}", "appraisal"))
    elif design in NON_EMPIRICAL or design in ("meta-analysis", "review"):
        crits.append(_crit("sample", None, VALIDITY_WEIGHTS["sample"],
                           "n/a — no primary sample for this design"))
    else:
        n = sample_size(text)
        if CONVENIENCE_RE.search(text):
            crits.append(_crit("sample", 0.25, VALIDITY_WEIGHTS["sample"],
                               "convenience / pilot sample stated in the abstract"))
        elif LARGE_DATA_RE.search(text):
            crits.append(_crit("sample", 0.95, VALIDITY_WEIGHTS["sample"],
                               "administrative, census or population-scale data"))
        elif n:
            r = 1.0 if n >= 1000 else 0.8 if n >= 300 else 0.55 if n >= 100 else 0.3
            crits.append(_crit("sample", r, VALIDITY_WEIGHTS["sample"],
                               f"stated sample of about {n:,}"))
        else:
            crits.append(_crit("sample", None, VALIDITY_WEIGHTS["sample"],
                               "n/a — sample size not stated in the abstract"))

    # transparency
    if ap.get("transparency") in RATING:
        crits.append(_crit("transparency", RATING[ap["transparency"]],
                           VALIDITY_WEIGHTS["transparency"],
                           f"appraisal rates transparency {ap['transparency']}", "appraisal"))
    else:
        m = TRANSPARENCY_RE.search(text)
        if m:
            crits.append(_crit("transparency", 1.0, VALIDITY_WEIGHTS["transparency"],
                               f"abstract mentions “{m.group(0)}”"))
        elif p.get("open_access") or p.get("source") in ("arxiv", "nber"):
            crits.append(_crit("transparency", 0.6, VALIDITY_WEIGHTS["transparency"],
                               "full text openly available; no preregistration or "
                               "replication material mentioned"))
        else:
            crits.append(_crit("transparency", 0.35, VALIDITY_WEIGHTS["transparency"],
                               "no open access, preregistration or replication material recorded"))

    # scrutiny — citations per year, OpenAlex only (other sources carry none)
    year = paper_year(p.get("date"))
    if p.get("source") == "openalex" and year:
        age = max(ctx["today"].year - year, 0) + 1
        cpy = (p.get("cited_by") or 0) / age
        r = min(1.0, math.log2(1 + cpy) / math.log2(1 + 25))
        crits.append(_crit("scrutiny", r, VALIDITY_WEIGHTS["scrutiny"],
                           f"{p.get('cited_by') or 0} citations over ~{age} year"
                           f"{'' if age == 1 else 's'} (OpenAlex)"))
    else:
        crits.append(_crit("scrutiny", None, VALIDITY_WEIGHTS["scrutiny"],
                           "n/a — no citation count for this source"))

    # generalizability — only an appraisal can judge it
    if ap.get("generalizability") in RATING:
        crits.append(_crit("generalizability", RATING[ap["generalizability"]],
                           VALIDITY_WEIGHTS["generalizability"],
                           f"appraisal rates generalizability {ap['generalizability']}",
                           "appraisal"))
    else:
        crits.append(_crit("generalizability", None, VALIDITY_WEIGHTS["generalizability"],
                           "n/a — needs an appraisal"))

    flags = list(ap.get("red_flags") or [])
    if CONVENIENCE_RE.search(text) and "convenience-sample" not in flags:
        flags.append("convenience-sample")
    score = _score(crits) - 5 * len(flags)
    return max(score, 0), crits, flags


def usefulness(p, ctx, text, design):
    ap = ctx["appraisals"].get(p["key"]) or {}
    crits = []
    theme = p.get("theme") or "Other"

    # topical fit — distinct economic-outcome terms (stricter than the
    # collector's gate, which "productivity tool" CS papers also pass)
    econ = sorted({m.group(0).lower() for m in ECON_OUTCOME_RE.finditer(text)})
    if ap.get("relevance") in RATING:
        crits.append(_crit("topical", RATING[ap["relevance"]], USEFULNESS_WEIGHTS["topical"],
                           f"appraisal rates relevance to AI × economy {ap['relevance']}",
                           "appraisal"))
    else:
        r = max(0.1, min(1.0, len(econ) / 5))
        if theme == "Other":
            r *= 0.5
        crits.append(_crit("topical", r, USEFULNESS_WEIGHTS["topical"],
                           f"{len(econ)} economic-outcome term{'' if len(econ) == 1 else 's'}"
                           + (f" ({', '.join(econ[:4])}{'…' if len(econ) > 4 else ''})"
                              if econ else "") + f"; theme “{theme}”"))

    # debate linkage — the theme maps to a claim; full credit only when the
    # paper is also substantively economic
    claim = THEME_CLAIM.get(theme)
    if claim and (len(econ) >= 3 or ap.get("relevance") == "high"):
        crits.append(_crit("debate", 1.0, USEFULNESS_WEIGHTS["debate"],
                           f"speaks to the “{claim}” debate claim"))
    elif claim:
        crits.append(_crit("debate", 0.5, USEFULNESS_WEIGHTS["debate"],
                           f"filed under the “{claim}” claim by keyword, with few "
                           "economic outcomes"))
    else:
        crits.append(_crit("debate", 0.15, USEFULNESS_WEIGHTS["debate"],
                           "theme does not map to a debate claim"))

    # quantified findings — a number only counts with economic context
    if ap.get("decision_relevance") in RATING:
        crits.append(_crit("quantified", RATING[ap["decision_relevance"]],
                           USEFULNESS_WEIGHTS["quantified"],
                           f"appraisal rates decision relevance {ap['decision_relevance']}",
                           "appraisal"))
    else:
        m = QUANT_RE.search(p.get("abstract") or "")
        if m and len(econ) >= 2:
            crits.append(_crit("quantified", 1.0, USEFULNESS_WEIGHTS["quantified"],
                               f"reports a quantified estimate (“{m.group(0).strip()}”)"))
        elif m:
            crits.append(_crit("quantified", 0.5, USEFULNESS_WEIGHTS["quantified"],
                               "reports numbers, but not on economic outcomes"))
        else:
            r = 0.5 if design in ("theory", "review", "meta-analysis") else 0.3
            crits.append(_crit("quantified", r, USEFULNESS_WEIGHTS["quantified"],
                               "no quantified estimate in the abstract"))

    # recency
    year = paper_year(p.get("date"))
    if year:
        age = max(ctx["today"].year - year, 0)
        r = 1.0 if age <= 1 else 0.85 if age <= 2 else 0.7 if age <= 4 \
            else 0.5 if age <= 7 else 0.3
        crits.append(_crit("recency", r, USEFULNESS_WEIGHTS["recency"],
                           f"published {year}"))
    else:
        crits.append(_crit("recency", None, USEFULNESS_WEIGHTS["recency"],
                           "n/a — publication date not recorded"))

    # signatory connection — the guide is about the letter's researchers
    if p.get("seed_authors"):
        crits.append(_crit("connection", 1.0, USEFULNESS_WEIGHTS["connection"],
                           "authored by a letter signatory"))
    elif p.get("seed_institutions"):
        crits.append(_crit("connection", 0.6, USEFULNESS_WEIGHTS["connection"],
                           "from a seed institution"))
    else:
        crits.append(_crit("connection", 0.2, USEFULNESS_WEIGHTS["connection"],
                           "no signatory author or seed institution"))

    # already used in the guide
    used = p["key"] in ctx["cited"]
    crits.append(_crit("used", 1.0 if used else 0.0, USEFULNESS_WEIGHTS["used"],
                       "cited elsewhere in this guide" if used
                       else "not yet cited in the guide"))
    return _score(crits), crits


def assess_paper(p, ctx):
    """The full, explainable assessment for one paper record."""
    text = " ".join([p.get("title") or "", p.get("abstract") or ""])
    has_abstract = bool((p.get("abstract") or "").strip())
    design, d_basis, d_reason = _design(p, ctx, text)
    v_score, v_crits, flags = validity(p, ctx, text, design, d_basis, d_reason)
    u_score, u_crits = usefulness(p, ctx, text, design)
    v_tier, u_tier = _tier(v_score), _tier(u_score)
    ap = ctx["appraisals"].get(p["key"])
    if not has_abstract and not ap:
        decision = "needs-review"
    else:
        decision = DECISIONS[(v_tier, u_tier)]
    model_decision = decision
    screen = (ctx["screens"].get(p["key"]) or {}).get("verdict")
    jev = (ctx["jev"].get(p["key"]) or {}).get("verdict")
    if "out" in (screen, jev):
        decision = "off-topic"
    benchmark = p["key"] in ctx["benchmarks"]
    if benchmark:
        decision = "core"   # hand-picked core: the model is calibrated to it
    return {
        "key": p["key"],
        "design": design,
        "validity": {"score": v_score, "tier": v_tier, "criteria": v_crits,
                     "red_flags": flags},
        "usefulness": {"score": u_score, "tier": u_tier, "criteria": u_crits},
        "decision": decision,
        "basis": (("rules+appraisal" if ap else "rules") + ("+screen" if screen else "")
                  + ("+jev" if jev else "")
                  + ("+benchmark" if benchmark else "")),
        "model_decision": model_decision,
        "screen": screen,
        "jev": jev,
        "appraisal_note": (ap or {}).get("rationale"),
    }


def assess_all(papers=None, ctx=None):
    papers = load_papers() if papers is None else papers
    ctx = load_context() if ctx is None else ctx
    return {p["key"]: assess_paper(p, ctx) for p in papers}


def is_published(paper, assessment, cited):
    # both the Claude screen and Jev must say "in" (Bob, 2026-10-20)
    return ((assessment["decision"] in PUBLISH_DECISIONS
             and assessment.get("screen") == "in" and assessment.get("jev") == "in")
            or "benchmark" in assessment["basis"]
            or bool(paper.get("curated")) or paper["key"] in cited)


def published_keys(papers=None, ctx=None):
    """Keys of the papers that pass the publish gate."""
    papers = load_papers() if papers is None else papers
    ctx = load_context() if ctx is None else ctx
    return {p["key"] for p in papers
            if is_published(p, assess_paper(p, ctx), ctx["cited"])}


# ---------------------------------------------------------------- outputs --

def pending_screens(limit):
    """Papers still lacking a debate-scoped in/out screen: the ones the gate
    would publish (or could, once screened in) first, then by collector
    score. Title-grounded when there is no abstract (lab posts)."""
    papers = load_papers()
    ctx = load_context()
    out = []
    for p in papers:
        if p["key"] in ctx["screens"]:
            continue
        a = assess_paper(p, ctx)
        live = a["decision"] in PUBLISH_DECISIONS or p["key"] in ctx["cited"]
        out.append((-live, -(p.get("score") or 0), p))
    out.sort(key=lambda t: t[:2])
    return [{"key": p["key"], "title": p.get("title"),
             "abstract": (p.get("abstract") or "")[:1500] or None,
             "venue": p.get("venue"), "source": p.get("source"),
             "theme": p.get("theme")}
            for *_, p in out[:limit]]


def pending_appraisals(limit):
    """Papers to appraise next: guide-cited first, then those the rules
    put closest to a decision boundary (where an appraisal changes most),
    then by collector score. Abstract required — appraisals are
    abstract-grounded."""
    papers = load_papers()
    ctx = load_context()
    out = []
    for p in papers:
        if p["key"] in ctx["appraisals"] or not (p.get("abstract") or "").strip():
            continue
        a = assess_paper(p, ctx)
        margin = min(abs(a["validity"]["score"] - c) for c, _ in TIER_CUTS[:2])
        out.append((-(p["key"] in ctx["cited"]),
                    -(a["usefulness"]["tier"] != "low"), margin,
                    -(p.get("score") or 0), p, a))
    out.sort(key=lambda t: t[:4])
    return [{"key": p["key"], "title": p.get("title"), "abstract": p.get("abstract"),
             "venue": p.get("venue"), "source": p.get("source"), "date": p.get("date"),
             "theme": p.get("theme"),
             "rule_design": a["design"],
             "rule_validity": a["validity"]["score"],
             "rule_usefulness": a["usefulness"]["score"]}
            for *_, p, a in out[:limit]]


def write_report(papers, assessments, published):
    by_key = {p["key"]: p for p in papers}
    rows = list(assessments.values())
    dec = Counter(a["decision"] for a in rows)
    des = Counter(a["design"] for a in rows)
    appraised = sum(1 for a in rows if "appraisal" in a["basis"])
    today = date.today().isoformat()

    def line(a):
        p = by_key[a["key"]]
        url = p.get("url") or ""
        title = (p.get("title") or a["key"]).replace("|", "/")
        t = f"[{title}]({url})" if url else title
        return (f"| {t} | {DESIGN_LABELS[a['design']]} | {a['validity']['score']} | "
                f"{a['usefulness']['score']} | {a['basis']} |")

    out = [
        "# Paper assessments — validity & usefulness",
        "",
        f"_Generated {today} by `research/scripts/assess.py` — do not edit by hand._",
        "",
        f"{len(rows)} papers assessed; {appraised} carry an AI appraisal "
        f"(`research/data/paper_appraisals.jsonl`), the rest are rule-based.",
        "See the model description in `research/PLAN.md` (Decision models).",
        "",
        f"**Publish gate:** {len(published)} papers published to the site and digests, "
        f"{len(rows) - len(published)} held back (low priority, off topic, not yet "
        "screened in, or no abstract to assess). Held papers stay in the store and are "
        "re-evaluated every run; every paper's in/out call is in `research/data/decisions.csv`.",
        "",
        "## Decisions",
        "",
        "| Decision | Papers | Meaning |",
        "|---|---:|---|",
    ]
    for d in DECISION_ORDER:
        label, meaning = DECISION_LABELS[d]
        out.append(f"| {label} | {dec.get(d, 0)} | {meaning} |")
    bench = sorted((a for a in rows if "benchmark" in a["basis"]),
                   key=lambda a: -a["validity"]["score"])
    if bench:
        hit = sum(1 for a in bench if a["model_decision"] == "core")
        out += ["", "## Calibration against the core benchmark", "",
                f"{len(bench)} hand-picked core papers (`research/references/*.json` "
                f"marked `\"benchmark\": \"core\"`) are always decided core. "
                f"The model reaches core on its own for **{hit} of {len(bench)}**; "
                "the rest show where the rubric and the benchmark disagree.", "",
                "| Paper | Design | Validity | Usefulness | Model decision |",
                "|---|---|---:|---:|---|"]
        for a in bench:
            p = by_key[a["key"]]
            title = (p.get("title") or a["key"]).replace("|", "/")
            out.append(f"| {title} | {DESIGN_LABELS[a['design']]} | "
                       f"{a['validity']['score']} | {a['usefulness']['score']} | "
                       f"{a['model_decision']} |")
    out += ["", "## Study designs", "", "| Design | Papers |", "|---|---:|"]
    for d in DESIGNS:
        if des.get(d):
            out.append(f"| {DESIGN_LABELS[d]} | {des[d]} |")
    held = sorted((a for a in rows if a["key"] not in published),
                  key=lambda a: -a["usefulness"]["score"])
    if held:
        out += ["", f"## Held back (top {min(len(held), 25)} by usefulness)", "",
                "| Paper | Design | Validity | Usefulness | Basis |",
                "|---|---|---:|---:|---|"]
        out += [line(a) for a in held[:25]]
    for d in ("core", "caution"):
        group = sorted((a for a in rows if a["decision"] == d),
                       key=lambda a: (-a["usefulness"]["score"], -a["validity"]["score"]))
        if not group:
            continue
        out += ["", f"## {DECISION_LABELS[d][0]} (top {min(len(group), 25)})", "",
                "| Paper | Design | Validity | Usefulness | Basis |",
                "|---|---|---:|---:|---|"]
        out += [line(a) for a in group[:25]]
    datastore.write_text(REPORT, "\n".join(out) + "\n")
    write_decisions(papers, assessments, published)
    return dec


def write_decisions(papers, assessments, published):
    """research/data/decisions.csv: the stored in/out record for every
    paper (derived, rewritten each run like the report; no scores)."""
    f = io.StringIO(newline="")
    w = csv.writer(f)
    w.writerow(["key", "published", "decision", "model_decision", "screen",
                "basis", "title"])
    for p in papers:
        a = assessments[p["key"]]
        w.writerow([p["key"], "in" if p["key"] in published else "out",
                    a["decision"], a["model_decision"], a["screen"] or "",
                    a["basis"], p.get("title") or ""])
    datastore.write_text(DECISIONS_CSV, f.getvalue())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--key", help="print one paper's full assessment as JSON")
    ap.add_argument("--pending-appraisals", action="store_true",
                    help="print papers lacking an appraisal as JSON and exit")
    ap.add_argument("--pending-screens", action="store_true",
                    help="print papers lacking an in/out relevance screen as JSON and exit")
    ap.add_argument("--limit", type=int,
                    help="max papers for --pending-appraisals (default 5) "
                         "or --pending-screens (default 40)")
    ap.add_argument("--calibrate", action="store_true",
                    help="print how the model scores the core benchmark papers")
    args = ap.parse_args()

    if args.calibrate:
        papers = load_papers()
        by_key = {p["key"]: p for p in papers}
        bench = [a for a in assess_all(papers).values() if "benchmark" in a["basis"]]
        for a in sorted(bench, key=lambda a: -a["validity"]["score"]):
            print(f"{a['model_decision']:>13}  V{a['validity']['score']:>3} "
                  f"U{a['usefulness']['score']:>3}  {a['design']:<24} "
                  f"{(by_key[a['key']].get('title') or '')[:60]}")
        hit = sum(1 for a in bench if a["model_decision"] == "core")
        print(f"model reaches core for {hit} of {len(bench)} benchmark papers")
        return
    if args.pending_appraisals:
        print(json.dumps(pending_appraisals(args.limit or 5), ensure_ascii=False, indent=1))
        return
    if args.pending_screens:
        print(json.dumps({"questions": debate.QUESTIONS,
                          "papers": pending_screens(args.limit or 40)},
                         ensure_ascii=False, indent=1))
        return
    papers = load_papers()
    ctx = load_context()
    assessments = assess_all(papers, ctx)
    if args.key:
        if args.key not in assessments:
            raise SystemExit(f"unknown key {args.key!r}")
        print(json.dumps(assessments[args.key], ensure_ascii=False, indent=1))
        return
    published = {p["key"] for p in papers
                 if is_published(p, assessments[p["key"]], ctx["cited"])}
    dec = write_report(papers, assessments, published)
    print(f"Assessed {len(assessments)} papers → {REPORT.relative_to(ROOT)}: " +
          ", ".join(f"{d} {dec.get(d, 0)}" for d in DECISION_ORDER) +
          f" · published {len(published)}, held {len(papers) - len(published)}")


if __name__ == "__main__":
    main()
