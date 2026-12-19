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
library filters on the id alone). Productivity was coded first (2026-11-22); jobs,
inequality, pace and regulation followed the same day, each list drawn from reading
all the question's published abstracts.

An embedding cluster check (UMAP + k-means on the abstracts, 2026-11-22) found
topics, not arguments (adjusted Rand 0.2 against hand groups), so the groups
are coded, not clustered: the session codes each paper with a verbatim quote
per argument (merge_arguments.py checks it against the abstract, evidence-table
row or curated reference), into `research/data/paper_arguments.jsonl`
(append-only, latest per paper and question wins).

  python3 research/scripts/arguments.py --pending [--question productivity] [--limit 30]
  python3 research/scripts/arguments.py --ls                     # papers per argument
  python3 research/scripts/arguments.py --agreement              # Jev vs session per argument
  python3 research/scripts/arguments.py --ts > convex/argumentList.ts   # after changing ARGUMENTS

Jev reads every published paper's abstract against its questions' arguments
(convex/jevCoding.ts, one table per question) into
`research/data/jev_arguments.jsonl`; the session never writes it. Jev's
reading is a check on the coding, shown nowhere on the site.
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
JEV_STORE = ROOT / "research" / "data" / "jev_arguments.jsonl"
JEV_YES = 0.5  # Jev "makes the argument" at or above this score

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
    "jobs": {
        "intro": ("Most researchers agree that AI can do part of the work in many jobs. "
                  "They disagree on whether that means fewer jobs, and these are the reasons they give."),
        "sides": {
            "lost": "Why many jobs could be lost",
            "hold": "Why jobs could hold up",
            "depends": "Why it varies",
        },
        "arguments": {
            "many_jobs_exposed": {
                "side": "lost", "name": "AI can do much of the work in many jobs",
                "explain": ("Counting the tasks AI can already do shows that a large share of jobs, "
                            "often office jobs, could be partly or fully automated."),
            },
            "job_losses_showing": {
                "side": "lost", "name": "Job losses are already showing",
                "explain": ("Firms, occupations or regions that use more AI already employ fewer "
                            "people or post fewer job ads."),
            },
            "starter_jobs_first": {
                "side": "lost", "name": "Starter jobs go first",
                "explain": ("Young people and new graduates find fewer openings, because AI does "
                            "the simple tasks that used to be their way in."),
            },
            "steered_to_replace": {
                "side": "lost", "name": "Firms are pushed to replace workers",
                "explain": ("Taxes, competition and how AI is built make replacing people more "
                            "attractive than helping them, even when it is not best for society."),
            },
            "worse_jobs_left": {
                "side": "lost", "name": "The jobs that remain get worse",
                "explain": ("Where people keep their jobs, AI can lower their pay, skills or "
                            "control over their work."),
            },
            "tasks_not_jobs": {
                "side": "hold", "name": "AI changes tasks, not whole jobs",
                "explain": ("Most jobs mix tasks AI can do with tasks it can't, so jobs get "
                            "redesigned rather than disappearing."),
            },
            "new_work_appears": {
                "side": "hold", "name": "New kinds of work appear",
                "explain": ("Past technologies created new jobs as they removed old ones, and AI "
                            "is already creating roles that did not exist before."),
            },
            "cheaper_more_demand": {
                "side": "hold", "name": "Firms that use AI hire more",
                "explain": ("When AI makes a firm more productive it can sell more and grow, so "
                            "AI-using firms and regions often add workers."),
            },
            "no_job_losses_yet": {
                "side": "hold", "name": "No sign of job losses yet",
                "explain": ("Employment, hours and earnings have so far changed little, even in "
                            "the jobs most exposed to AI."),
            },
            "jobs_depend": {
                "side": "depends", "name": "It depends on choices and policy",
                "explain": ("How firms use AI, retraining and support for workers decide whether "
                            "jobs are lost or changed, so outcomes differ a lot."),
            },
        },
    },
    "inequality": {
        "intro": ("Most researchers agree that AI's gains will not be shared evenly at first. "
                  "They disagree on whether it widens or narrows gaps between people, firms and "
                  "countries, and these are the reasons they give."),
        "sides": {
            "widen": "Why gaps could widen",
            "narrow": "Why gaps could narrow",
            "depends": "Why it varies",
        },
        "arguments": {
            "capital_gains": {
                "side": "widen", "name": "Owners gain more than workers",
                "explain": ("When machines do more of the work, a larger share of income goes to "
                            "the people who own them and a smaller share to wages."),
            },
            "skilled_gain_more": {
                "side": "widen", "name": "The skilled and experienced gain most",
                "explain": ("Highly educated, senior or well-paid workers get more out of AI, so "
                            "their pay pulls further ahead."),
            },
            "big_firms_gain": {
                "side": "widen", "name": "Big firms pull ahead",
                "explain": ("AI rewards scale, data and computing power, so the largest firms "
                            "capture more of the market and its profits."),
            },
            "rich_places_ahead": {
                "side": "widen", "name": "Rich countries and cities pull ahead",
                "explain": ("The places with the skills, money and infrastructure to use AI "
                            "gain first, leaving poorer regions and countries behind."),
            },
            "unequal_access": {
                "side": "widen", "name": "Not everyone gets to use it",
                "explain": ("Women, older workers, some ethnic groups and small firms use AI "
                            "less or are treated worse by it, which widens existing gaps."),
            },
            "displaced_lose": {
                "side": "widen", "name": "Workers who lose out fall far behind",
                "explain": ("People whose work is automated lose income for years, and "
                            "their children's chances can suffer too."),
            },
            "helps_novices_most": {
                "side": "narrow", "name": "AI helps beginners most",
                "explain": ("In many studies the least experienced or lowest-performing workers "
                            "gain the most, which shrinks the gap with the best."),
            },
            "hits_high_earners": {
                "side": "narrow", "name": "AI reaches well-paid work",
                "explain": ("Unlike earlier machines, AI does tasks of educated, well-paid "
                            "workers, which can squeeze their pay premium."),
            },
            "poorer_catch_up": {
                "side": "narrow", "name": "Poorer places can catch up",
                "explain": ("Cheap AI tools can bring expert knowledge to people and countries "
                            "that could not afford it before."),
            },
            "ineq_depends": {
                "side": "depends", "name": "It depends on policy and institutions",
                "explain": ("Education, taxes, unions and access to tools decide who gains, so "
                            "AI can widen or narrow gaps."),
            },
        },
    },
    "pace": {
        "intro": ("Most researchers agree that AI is improving quickly in the lab. "
                  "They disagree on how fast that will change the economy, and these are the "
                  "reasons they give."),
        "sides": {
            "fast": "Why change could come fast",
            "slow": "Why change could take decades",
            "depends": "Why it varies",
        },
        "arguments": {
            "capabilities_rising_fast": {
                "side": "fast", "name": "AI keeps getting better, fast",
                "explain": ("Measures of what AI can do, and experts' forecasts of when it will "
                            "match people, keep moving closer."),
            },
            "adoption_record_speed": {
                "side": "fast", "name": "People take it up faster than past technologies",
                "explain": ("AI reached more users in two years than the personal computer or "
                            "the internet did in the same time."),
            },
            "ai_improves_ai": {
                "side": "fast", "name": "AI helps build better AI",
                "explain": ("When AI speeds up research, including research on AI itself, "
                            "progress can feed on itself and speed up."),
            },
            "growth_takeoff": {
                "side": "fast", "name": "Growth could jump to new levels",
                "explain": ("If AI can do nearly all work, some models and forecasters expect "
                            "growth far faster than anything seen before."),
            },
            "diffusion_takes_time": {
                "side": "slow", "name": "Firms need years to adapt",
                "explain": ("Using AI well means changing how work is organised, training people "
                            "and investing, which has taken decades for past technologies."),
            },
            "weak_links": {
                "side": "slow", "name": "The slowest steps hold everything back",
                "explain": ("Tasks AI can't do, and limits such as energy, chips or rules, slow "
                            "the whole economy down even when AI is fast elsewhere."),
            },
            "not_reliable_yet": {
                "side": "slow", "name": "AI isn't reliable enough yet",
                "explain": ("Early gains come from easy tasks; harder, messier work needs AI that "
                            "is more dependable than it is today."),
            },
            "slow_so_far": {
                "side": "slow", "name": "Little has changed in the data so far",
                "explain": ("Despite fast adoption, figures on productivity, investment and the "
                            "pace of change show no clear speed-up yet."),
            },
            "pace_depends": {
                "side": "depends", "name": "It depends on how fast AI improves",
                "explain": ("Forecasts differ mostly because people expect different speeds of "
                            "progress, so the same models give slow or fast answers."),
            },
        },
    },
    "regulation": {
        "intro": ("Most researchers agree that AI raises questions governments will have to answer. "
                  "They disagree on how much to act now, and these are the reasons they give."),
        "sides": {
            "act": "Why governments should act now",
            "wait": "Why caution about new rules",
            "depends": "Why it varies",
        },
        "arguments": {
            "prepare_workers": {
                "side": "act", "name": "Prepare workers before job losses come",
                "explain": ("Unemployment insurance, retraining and other support take years to "
                            "build, so they need to be ready before disruption arrives."),
            },
            "tax_ai": {
                "side": "act", "name": "Tax AI to share the gains",
                "explain": ("If income shifts from wages to profits, taxes on AI or capital can "
                            "fund support and keep public budgets healthy."),
            },
            "steer_ai": {
                "side": "act", "name": "Steer AI toward helping people",
                "explain": ("Policy can shape which kinds of AI get built, favouring tools that "
                            "help workers over tools that only replace them."),
            },
            "curb_big_tech": {
                "side": "act", "name": "Stop a few firms controlling AI",
                "explain": ("A handful of companies control the chips, cloud and models, so "
                            "competition rules are needed to keep markets open."),
            },
            "serious_risks": {
                "side": "act", "name": "The risks are serious and hard to undo",
                "explain": ("Misuse, harm to people and accidents with powerful AI can be large, "
                            "and companies do not bear the full cost themselves."),
            },
            "public_wants_rules": {
                "side": "act", "name": "Most people want rules",
                "explain": ("Surveys find most people, and many experts, worry that governments "
                            "will do too little rather than too much."),
            },
            "rules_backfire": {
                "side": "wait", "name": "Rules can backfire",
                "explain": ("Badly aimed rules can protect the biggest firms, push innovation "
                            "elsewhere or cause the harm they meant to prevent."),
            },
            "learn_first": {
                "side": "wait", "name": "Learn first, then act",
                "explain": ("Because so much is still unknown, a gradual approach that adjusts "
                            "as evidence comes in can do better than strict rules now."),
            },
            "rules_design": {
                "side": "depends", "name": "It depends on how rules are designed",
                "explain": ("Different uses of AI carry different risks, so rules need to match "
                            "the use and the harm rather than treat all AI the same."),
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


def ts_module():
    """convex/argumentList.ts: the frozen lists for Jev, generated from ARGUMENTS
    (a test checks the file matches)."""
    lists = {q: {a: f"{s['name']}: {s['explain']}" for a, s in spec["arguments"].items()}
             for q, spec in ARGUMENTS.items()}
    return ("// Generated by `python3 research/scripts/arguments.py --ts`; do not edit.\n"
            "// The frozen main-argument lists (research/scripts/arguments.py: ARGUMENTS).\n"
            "export const ARGUMENT_LISTS = " + json.dumps(lists, ensure_ascii=False, indent=2)
            + " as const;\n")


def jev_latest():
    """(key, question) -> {argument: score} from Jev's latest reading."""
    out = {}
    for r in datastore.read_jsonl(JEV_STORE):
        if r.get("key") and r.get("question"):
            out[(r["key"], r["question"])] = r.get("arguments") or {}
    return out


def kappa(a, b, c, d):
    """Cohen's kappa for a 2x2 table: a both yes, b session only, c Jev only, d neither."""
    n = a + b + c + d
    if not n:
        return None
    po = (a + d) / n
    pe = ((a + b) * (a + c) + (c + d) * (b + d)) / (n * n)
    return None if pe == 1 else (po - pe) / (1 - pe)


def agreement(recs=None, jev=None):
    """Per question and argument: papers both read, the 2x2 counts, agreement and kappa."""
    recs = load() if recs is None else recs
    jev = jev_latest() if jev is None else jev
    out = {}
    for q, spec in ARGUMENTS.items():
        both = [k for (k, qq) in recs if qq == q and (k, q) in jev]
        rows = {}
        for a in spec["arguments"]:
            t = [0, 0, 0, 0]
            for k in both:
                s = any(x.get("argument") == a for x in recs[(k, q)].get("arguments") or [])
                j = (jev[(k, q)].get(a) or 0) >= JEV_YES
                t[(0 if j else 1) if s else (2 if j else 3)] += 1
            n = sum(t)
            rows[a] = {"n": n, "both": t[0], "session_only": t[1], "jev_only": t[2], "neither": t[3],
                       "agree": round((t[0] + t[3]) / n, 2) if n else None,
                       "kappa": None if kappa(*t) is None else round(kappa(*t), 2)}
        out[q] = {"papers": len(both), "arguments": rows}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pending", action="store_true")
    ap.add_argument("--question", default="productivity", choices=sorted(ARGUMENTS))
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--ls", action="store_true")
    ap.add_argument("--agreement", action="store_true")
    ap.add_argument("--ts", action="store_true")
    a = ap.parse_args()
    if a.ts:
        sys.stdout.write(ts_module())
    elif a.agreement:
        for q, r in agreement().items():
            print(f"{q}: {r['papers']} papers read by both")
            for arg, x in r["arguments"].items():
                print(f"  {arg:26s} n={x['n']:3d} both={x['both']:3d} session={x['session_only']:3d} "
                      f"jev={x['jev_only']:3d} agree={x['agree']} kappa={x['kappa']}")
    elif a.pending:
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
