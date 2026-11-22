#!/usr/bin/env python3
"""The main arguments on each debate question (added 2026-11-22 at Bob's
request: "group the arguments for and against productivity gains ... a broad
overview to orient the user in the main arguments"; assessment in the project
thread "Group arguments for and against productivity gains").

The assumption drivers (assumptions.py) say what a paper takes for granted;
an argument is the reason a paper gives for its answer. Many papers agree
that AI speeds up single tasks and still disagree on how much that adds up
to, for different reasons: bottlenecks, gains that come late, hidden costs.
ARGUMENTS is that list per question, written for readers new to the topic,
each argument on one side of the question. Frozen like the other taxonomies:
extend it, don't bypass it. Argument ids are unique across questions (the research
library filters on the id alone). Productivity is coded first; the other questions
get their own lists when they are coded.

An embedding cluster check (UMAP + k-means on the abstracts, 2026-11-22) found
topics, not arguments (adjusted Rand 0.2 against hand groups), so the groups
are coded, not clustered: the session codes each paper with a verbatim quote
per argument (merge_arguments.py checks it against the abstract, evidence-table
row or curated reference), into `research/data/paper_arguments.jsonl`
(append-only, latest per paper and question wins).

  python3 research/scripts/arguments.py --pending [--question productivity] [--limit 30]
  python3 research/scripts/arguments.py --ls                     # papers per argument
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
STORE = ROOT / "research" / "data" / "paper_arguments.jsonl"
SCREENS = ROOT / "research" / "data" / "paper_screens.jsonl"

# question -> intro, the sides in display order, and the arguments. Plain words
# only: the site shows `name` and `explain` as written here.
ARGUMENTS = {
    "productivity": {
        "intro": ("Most researchers agree that AI helps people do single tasks faster. "
                  "They disagree on how much that adds up to for whole firms and the economy, "
                  "and these are the reasons they give."),
        "sides": {
            "large": "Why the gains could be large",
            "limited": "Why the gains could stay small",
            "depends": "Why it varies",
        },
        "arguments": {
            "measured_task_gains": {
                "side": "large", "name": "Measured speed-ups on real tasks",
                "explain": ("When people get AI for writing, coding or customer support, studies "
                            "measure them finishing faster or doing better work."),
            },
            "adopters_do_better": {
                "side": "large", "name": "Firms that use AI do better",
                "explain": ("Companies, regions and workers that take up AI show higher output, "
                            "sales or productivity than those that don't."),
            },
            "added_up_large": {
                "side": "large", "name": "Many small savings add up",
                "explain": ("Adding up the time AI can save across the tasks of many jobs gives "
                            "a large total for the economy."),
            },
            "faster_research": {
                "side": "large", "name": "AI speeds up invention",
                "explain": ("AI helps scientists and engineers find new ideas faster, and new "
                            "ideas are what keep growth going."),
            },
            "general_purpose": {
                "side": "large", "name": "Like electricity or computers",
                "explain": ("AI is a technology that can be used almost everywhere, like steam, "
                            "electricity or computers, which changed whole economies."),
            },
            "full_automation": {
                "side": "large", "name": "If AI can do nearly all work",
                "explain": ("If AI can do almost every task, research included, growth could "
                            "speed up far beyond anything seen before."),
            },
            "bottlenecks": {
                "side": "limited", "name": "The slowest step sets the pace",
                "explain": ("Work AI can't do, and slow steps such as approvals, energy or "
                            "physical work, become bottlenecks that cap the overall gain."),
            },
            "small_share": {
                "side": "limited", "name": "Few tasks, modest savings",
                "explain": ("AI touches only part of the work and saves only some time there; "
                            "multiplied out, the gain for the whole economy is small."),
            },
            "gains_come_late": {
                "side": "limited", "name": "Gains come late",
                "explain": ("Firms first have to reorganise, retrain and invest, so productivity "
                            "can stall or even dip before it rises."),
            },
            "hidden_costs": {
                "side": "limited", "name": "Hidden costs eat into the gains",
                "explain": ("Checking AI's output, fixing its mistakes and the skills people lose "
                            "take back part of the time saved."),
            },
            "little_sign_yet": {
                "side": "limited", "name": "Little sign in the statistics yet",
                "explain": ("National figures on productivity, wages and output show little "
                            "effect of AI so far."),
            },
            "it_depends": {
                "side": "depends", "name": "It depends on who uses it, and how",
                "explain": ("Skills, digital infrastructure, management and rules decide how much "
                            "AI helps, so gains differ between workers, firms and countries."),
            },
        },
    },
}


def latest(rows):
    """(paper key, question) -> the latest record."""
    out = {}
    for r in rows:
        if r.get("key") and r.get("question"):
            out[(r["key"], r["question"])] = r
    return out


def load():
    return latest(datastore.read_jsonl(STORE))


def by_question(question, recs=None, keys=None):
    """paper key -> [{argument, quote}] for one question (papers coded "none"
    map to []), limited to `keys` when given. Arguments no longer in the
    frozen list are dropped."""
    recs = load() if recs is None else recs
    allowed = (ARGUMENTS.get(question) or {}).get("arguments") or {}
    out = {}
    for (k, q), r in recs.items():
        if q != question or (keys is not None and k not in keys):
            continue
        out[k] = [a for a in r.get("arguments") or [] if a.get("argument") in allowed]
    return out


def counts(question, recs=None, keys=None):
    """argument -> number of papers making it, and the number of papers read."""
    coded = by_question(question, recs, keys)
    c = {a: 0 for a in (ARGUMENTS.get(question) or {}).get("arguments") or {}}
    for items in coded.values():
        for a in {x["argument"] for x in items}:
            c[a] += 1
    return c, len(coded)


def question_keys(question, published):
    """Published papers whose latest debate screen lists the question."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import debate
    screens = debate.latest_scoped(datastore.read_jsonl(SCREENS))
    return {k for k in published if question in ((screens.get(k) or {}).get("questions") or [])}


def pending(question, limit):
    import assess
    import merge_datapoints as md
    papers = datastore.read_jsonl(PAPERS)
    published = assess.published_keys(papers)
    keys = question_keys(question, published)
    done = {k for (k, q) in load() if q == question}
    texts = md.source_texts(papers)
    rows = [p for p in papers if p["key"] in keys and p["key"] not in done
            and any(t for t in texts.get(p["key"]) or [])]
    rows.sort(key=lambda p: -(p.get("cited_by") or 0))
    spec = ARGUMENTS[question]
    print(json.dumps({
        "instructions": ("For each paper return {key, question, arguments:[{argument, quote}]} or "
                         "{key, question, none:true}. Code an argument only when the paper itself makes "
                         "it, as a reason for or against the question's answer, with a verbatim quote "
                         "from one of `texts` (8-600 chars) that shows it. A paper that only reports a "
                         "result makes the argument its result is evidence for (a measured task speed-up "
                         "is measured_task_gains). Many papers make none; no outside knowledge, no "
                         "judgement of the authors."),
        "question": question,
        "arguments": {a: {"side": spec["sides"][s["side"]], "name": s["name"], "explain": s["explain"]}
                      for a, s in spec["arguments"].items()},
        "papers": [{"key": p["key"], "title": p.get("title"), "date": p.get("date"),
                    "texts": [t[:3000] for t in texts.get(p["key"]) or [] if t]} for p in rows[:limit]],
        "remaining": max(0, len(rows) - limit),
    }, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pending", action="store_true")
    ap.add_argument("--question", default="productivity", choices=sorted(ARGUMENTS))
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--ls", action="store_true")
    a = ap.parse_args()
    if a.pending:
        pending(a.question, a.limit)
    elif a.ls:
        import assess
        published = assess.published_keys(datastore.read_jsonl(PAPERS))
        for q in ARGUMENTS:
            keys = question_keys(q, published)
            c, n = counts(q, keys=keys)
            print(f"{q}: {n} of {len(keys)} published papers read")
            for arg, v in sorted(c.items(), key=lambda t: -t[1]):
                print(f"  {v:4d}  {ARGUMENTS[q]['arguments'][arg]['side']:8s} {arg}")
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
