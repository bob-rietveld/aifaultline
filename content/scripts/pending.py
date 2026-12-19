#!/usr/bin/env python3
"""Detect gaps in the content/ editorial stores and emit them as JSON.

This script never calls the network or any LLM API. It only reads the
local stores and prints a JSON list of gaps to stdout; the scheduled
Claude session authors the missing records itself and merges them via
content/scripts/merge_content.py (see content/PLAN.md for quotas and
editorial rules).

Gap logic per type:
  glossary   — term ids referenced anywhere (glossary related_terms,
               `learn/#<id>` links in explainer bodies and claim notes)
               but absent from the store, plus the frozen BACKLOG below.
  explainer  — frozen EXPLAINER_BACKLOG slugs not yet in the store.
  path       — personas (5 + "list") with no path in the store.
  claim_note — claims whose latest note is missing or > 14 days old.
  resource   — none: resources are curated ad hoc, not backlogged.
  essentials — Essentials sets (all + one per debate question) that are
               missing or > 14 days old, each with its ranked candidates
               (content/scripts/essentials.py).
  crux_note  — debate questions whose crux note (why experts disagree) is
               missing or > 14 days old, with the coded papers per driver
               (content/scripts/cruxes.py).

Usage:
  python3 content/scripts/pending.py --type glossary [--limit N]
  python3 content/scripts/pending.py --type explainer|path|claim_note|resource|essentials|crux_note
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "content" / "data"

sys.path.insert(0, str(ROOT / "content" / "scripts"))
sys.path.insert(0, str(ROOT / "network" / "scripts"))
from merge_content import PATH_PERSONAS, load_latest  # noqa: E402
from build_network import CLAIMS  # noqa: E402

STALE_DAYS = 14

# Cross-references to glossary terms inside markdown bodies use
# root-relative links of the form [text](learn/#term-id).
TERM_REF = re.compile(r"learn/#([a-z0-9][a-z0-9-]*)")

# Frozen backlog of desired glossary term ids (fixed so daily sessions
# work through a stable queue; extend deliberately, don't churn).
GLOSSARY_BACKLOG = [
    "productivity", "total-factor-productivity", "productivity-paradox",
    "productivity-j-curve", "task-exposure", "displacement-effect",
    "reinstatement-effect", "general-purpose-technology", "rct",
    "effect-size", "macro-projection", "labor-share",
    "skill-biased-technical-change", "gini-coefficient", "ai-adoption-rate",
    "open-letter", "meta-analysis", "working-paper", "peer-review",
    "automation", "augmentation", "so-so-automation", "task-model",
    "wage-polarization", "technological-unemployment", "human-capital",
    "diffusion", "complementarity", "elasticity", "natural-experiment",
    "difference-in-differences", "external-validity", "structural-model",
    "general-equilibrium", "universal-basic-income", "wage-insurance",
    "active-labor-market-policy", "compute-governance",
    "algorithmic-collusion", "frontier-model",
]

# Frozen backlog of core explainers (ids double as slugs).
EXPLAINER_BACKLOG = [
    "what-the-letter-says", "micro-vs-macro", "task-exposure-vs-job-loss",
    "why-projections-disagree", "reading-an-effect-size",
    "the-policy-toolkit", "who-studies-this", "how-this-site-works",
]


def referenced_term_ids(glossary, explainers, claim_notes):
    """Every glossary id the existing content points at."""
    refs = set()
    for rec in glossary.values():
        refs.update(rec.get("related_terms") or [])
    for rec in explainers.values():
        for field in ("summary", "body_md"):
            refs.update(TERM_REF.findall(rec.get(field) or ""))
    for rec in claim_notes.values():
        for field in ("summary_md", "agree_md", "disagree_md",
                      "open_questions_md"):
            refs.update(TERM_REF.findall(rec.get(field) or ""))
    return refs


def pending_glossary(limit):
    glossary = load_latest(DATA / "glossary.jsonl", key="id")
    explainers = load_latest(DATA / "explainers.jsonl", key="id")
    claim_notes = load_latest(DATA / "claim_notes.jsonl", key="claim")
    have = set(glossary)
    gaps = []
    for term in sorted(referenced_term_ids(glossary, explainers, claim_notes)):
        if term not in have and term not in GLOSSARY_BACKLOG:
            gaps.append({"id": term, "reason": "referenced but missing"})
    for term in GLOSSARY_BACKLOG:
        if term not in have:
            gaps.append({"id": term, "reason": "backlog"})
    return gaps[:limit]


def pending_explainers(limit):
    have = set(load_latest(DATA / "explainers.jsonl", key="id"))
    return [{"id": slug, "slug": slug, "reason": "backlog"}
            for slug in EXPLAINER_BACKLOG if slug not in have][:limit]


def pending_paths(limit):
    have = {rec.get("persona")
            for rec in load_latest(DATA / "paths.jsonl", key="id").values()}
    return [{"persona": p, "reason": "no path for this persona"}
            for p in PATH_PERSONAS if p not in have][:limit]


def pending_claim_notes(limit):
    notes = load_latest(DATA / "claim_notes.jsonl", key="claim")
    today = date.today()
    gaps = []
    for claim, text in CLAIMS.items():
        rec = notes.get(claim)
        if rec is None:
            gaps.append({"claim": claim, "text": text, "reason": "missing"})
            continue
        updated = date.fromisoformat(rec["updated"])
        age = (today - updated).days
        if age > STALE_DAYS:
            gaps.append({"claim": claim, "text": text,
                         "reason": f"stale ({age} days old)",
                         "last_updated": rec["updated"]})
    return gaps[:limit]


def pending_resources(limit):
    return [{"note": "Resources are curated ad hoc, not backlogged: add "
                     "entries when a durable, well-known source earns its "
                     "place, via merge_content.py --type resource."}]


def pending_essentials(limit):
    import essentials
    return essentials.pending(limit)


def pending_crux_notes(limit):
    import cruxes
    return cruxes.pending(limit)


def main():
    ap = argparse.ArgumentParser(description="Emit content gaps as JSON.")
    ap.add_argument("--type", required=True,
                    choices=["glossary", "explainer", "path", "claim_note",
                             "resource", "essentials", "crux_note"])
    ap.add_argument("--limit", type=int, default=20,
                    help="max gaps to emit (default 20)")
    args = ap.parse_args()
    emit = {
        "glossary": pending_glossary,
        "explainer": pending_explainers,
        "path": pending_paths,
        "claim_note": pending_claim_notes,
        "resource": pending_resources,
        "essentials": pending_essentials,
        "crux_note": pending_crux_notes,
    }[args.type]
    print(json.dumps(emit(args.limit), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
