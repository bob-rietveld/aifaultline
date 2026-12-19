#!/usr/bin/env python3
"""Decision model for news articles: publish or hold (search → evaluate → publish).

The news counterpart of research/scripts/assess.py. Articles are judged from
what the store holds (title, description, outlet, AI summary) on four
transparent criteria, each rated 0-1 with a plain-language reason:

  relevance (35) — distinct economic-outcome terms (jobs, wages, GDP, prices,
                   productivity, regulation…) on top of the collector topic;
                   topic "Other" halves it
  source    (30) — outlet class: institutional (central banks, statistical
                   offices, international organizations, government) ·
                   established news · business & trade press · unknown ·
                   viral / entertainment; podcasts: curated show · episode
                   naming a profiled researcher · other show
  evidence  (20) — refers to data, a study, survey or report, or a figure
  tone      (15) — sensational framing ("takeover", "doom", "no jobs will
                   survive") or a product press release lowers it

Score ≥ PUBLISH_CUT publishes (if the scope screens agree, see SCREENS); anything below is held, and sensational
framing or a product press release holds an article whatever its score. Held articles stay in
the append-only store and are re-evaluated every run (a later summary can
release one). The model is a curation aid for what the site surfaces, never
shown on the site and never a verdict on an outlet's journalism overall.
Outlet lists, weights and the cut are frozen like the other taxonomies —
change them deliberately, in one commit, with a note in news/PLAN.md.

Usage:
  python3 news/scripts/assess.py             # summary → news/ASSESSMENT.md
  python3 news/scripts/assess.py --key <key> # one article's breakdown (JSON)
  python3 news/scripts/assess.py --pending-screens [--limit N]
                                             # items to screen against the debate questions
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "news" / "data" / "articles.jsonl"
REPORT = ROOT / "news" / "ASSESSMENT.md"
# scope screens (Bob, 2026-10-20): an item publishes only when it relates to
# one of the five debate questions according to BOTH the Claude screen
# (research/scripts/merge_screens.py --news) and Jev (convex/jev.ts, which
# appends to JEV_SCREENS in Convex). Latest debate-scoped verdict per key wins.
SCREENS = ROOT / "news" / "data" / "screens.jsonl"
JEV_SCREENS = ROOT / "news" / "data" / "jev_screens.jsonl"
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)
import debate  # noqa: E402  (scripts/debate.py: the five debate questions)

WEIGHTS = {"relevance": 35, "source": 30, "evidence": 20, "tone": 15}
PUBLISH_CUT = 50

# outlet classes, matched as substrings of the stored (lower-cased) outlet
INSTITUTIONAL = ("federal reserve", "central bank", "bank of england", "ecb",
                 "european central", "bureau of labor", "bls.gov", "eurostat",
                 "oecd", "imf", "world bank", "ilo", "european commission",
                 "europa.eu", ".gov", "national association of counties",
                 "world economic forum", "brookings", "nber", "university",
                 "professor")
ESTABLISHED = ("reuters", "apnews", "associated press", "bloomberg", "ft.com",
               "financial times", "wsj", "wall street journal", "nytimes",
               "new york times", "washingtonpost", "washington post",
               "economist", "politico", "euractiv", "theguardian", "guardian",
               "technologyreview", "bbc", "cnbc", "abc news", "time magazine",
               "theverge", "the verge", "axios", "npr", "le monde", "spiegel",
               "the logic", "fedscoop", "telegraph", "ct mirror", "the atlantic",
               "fortune", "fast company", "wired", "forbes")
VIRAL = ("ladbible", "unilad", "buzzfeed", "daily star", "the sun", "aol.com",
         "crypto", "tradingview", "the block")

# lower-cased names of the curated shows in collect.py PODCAST_FEEDS
CURATED_SHOWS = ("voxtalks economics", "econtalk", "odd lots", "planet money",
                 "capitalisn't", "exponential view", "hard fork", "dwarkesh podcast")

ECON_RE = re.compile(
    r"\b(labou?r markets?|employment|unemployment|jobs?|workers?|workforce|"
    r"wages?|pay|earnings|income|layoffs?|hiring|gdp|growth|economy|economic|"
    r"productivity|inflation|prices?|investment|inequality|tax(es)?|"
    r"regulation|regulators?|ai act|law|rules|policy|antitrust|competition|"
    r"trade|moratorium|enforcement|compliance|interest rates?)\b", re.I)
EVIDENCE_RE = re.compile(
    r"\d+(\.\d+)?\s?(%|percent|per cent|billion|million|trillion)|"
    r"\b(survey|study|report|data|research|analysis|statistics|index|"
    r"findings|estimate[sd]?)\b", re.I)
SENSATIONAL_RE = re.compile(
    r"takeover|apocalyp|(?<![p(-])doom|terrif|shocking|nightmare|wipe (out|away)|"
    r"(no|almost no|zero) jobs|will survive|end of work|destroy (all|every)", re.I)
NEGATION_RE = re.compile(r"\b(no|not|isn'?t|without|myth of|against)\b[^.]*$", re.I)
PROMO_RE = re.compile(
    r"\b(introduces|launches|unveils|debuts|rolls out)\b.{0,60}"
    r"\b(platform|product|tool|solution|simulator|suite|agent)\b", re.I)


def load():
    return datastore.read_jsonl(STORE)


def _crit(name, rating, reason):
    return {"criterion": name, "rating": round(rating, 2),
            "weight": WEIGHTS[name], "reason": reason}


def load_screens():
    return {"screen": debate.latest_scoped(datastore.read_jsonl(SCREENS)),
            "jev": debate.latest_scoped(datastore.read_jsonl(JEV_SCREENS))}


def assess_article(a, screens=None):
    outlet = (a.get("outlet") or "").lower()
    text = " ".join(filter(None, [a.get("title"), a.get("description"),
                                  a.get("summary")]))
    crits = []

    terms = sorted({m.group(0).lower() for m in ECON_RE.finditer(text)})
    # a collector topic already means the article passed the AI × economy
    # gate; the terms measure how squarely it addresses economic outcomes
    if (a.get("topic") or "Other") == "Other":
        r = 0.5 * min(1.0, len(terms) / 4)
    else:
        r = min(1.0, 0.4 + len(terms) / 5)
    crits.append(_crit("relevance", r, f"{len(terms)} economic term"
                       f"{'' if len(terms) == 1 else 's'}; topic “{a.get('topic')}”"))

    if a.get("kind") == "podcast":
        # podcasts: a curated show, or an episode naming a profiled researcher
        # (found by the guest search), is a vetted source; any other show is not
        if outlet in CURATED_SHOWS:
            crits.append(_crit("source", 0.85, f"{outlet}: curated podcast"))
        elif a.get("people"):
            crits.append(_crit("source", 0.75, f"{outlet}: podcast episode naming "
                               "a profiled researcher"))
        else:
            crits.append(_crit("source", 0.45, f"{outlet}: podcast, not classified"))
    elif any(k in outlet for k in VIRAL):
        crits.append(_crit("source", 0.15, f"{outlet}: viral, entertainment or "
                           "market-promotion outlet"))
    elif any(k in outlet for k in INSTITUTIONAL):
        crits.append(_crit("source", 1.0, f"{outlet}: institutional source"))
    elif any(k in outlet for k in ESTABLISHED):
        crits.append(_crit("source", 0.85, f"{outlet}: established news outlet"))
    elif any(k in outlet for k in ("dive", "review", "news", "today", "times",
                                   "week", "journal", "report", "law")):
        crits.append(_crit("source", 0.6, f"{outlet}: business or trade press"))
    else:
        crits.append(_crit("source", 0.45, f"{outlet or 'outlet'}: not classified"))

    m = EVIDENCE_RE.search(text)
    crits.append(_crit("evidence", 1.0 if m else 0.4,
                       f"refers to “{m.group(0)}”" if m
                       else "no data, study or figure mentioned"))

    # a negated alarm ("No AI jobs apocalypse (yet)") is the opposite of
    # sensational framing, so a negation just before the match lifts the veto
    s = next((m for m in SENSATIONAL_RE.finditer(text)
              if not NEGATION_RE.search(text[max(0, m.start() - 25):m.start()])),
             None)
    p = PROMO_RE.search(text)
    veto = None
    if s:
        veto = f"sensational framing (“{s.group(0)}”)"
        crits.append(_crit("tone", 0.0, veto))
    elif p:
        veto = "product announcement / press release"
        crits.append(_crit("tone", 0.0, veto))
    else:
        crits.append(_crit("tone", 1.0, "neutral framing"))

    score = round(100 * sum(c["rating"] * c["weight"] for c in crits)
                  / sum(WEIGHTS.values()))
    model = "publish" if score >= PUBLISH_CUT and not veto else "hold"
    screens = load_screens() if screens is None else screens
    screen = (screens["screen"].get(a["key"]) or {}).get("verdict")
    jev = (screens["jev"].get(a["key"]) or {}).get("verdict")
    if model == "publish" and "out" in (screen, jev):
        veto = "unrelated to the five debate questions"
    decision = "publish" if model == "publish" and screen == "in" and jev == "in" else "hold"
    return {"key": a["key"], "score": score, "decision": decision,
            "model_decision": model, "screen": screen, "jev": jev,
            "questions": (screens["screen"].get(a["key"]) or {}).get("questions"),
            "veto": veto, "criteria": crits}


def published_keys(articles=None):
    articles = load() if articles is None else articles
    screens = load_screens()
    return {a["key"] for a in articles
            if assess_article(a, screens)["decision"] == "publish"}


def pending_screens(limit, articles=None):
    """News items lacking a debate-scoped Claude screen, the ones the model
    would publish first, newest first."""
    articles = load() if articles is None else articles
    screens = load_screens()
    out = [a for a in articles if a["key"] not in screens["screen"]]
    out.sort(key=lambda a: (assess_article(a, screens)["model_decision"] != "publish",
                            a.get("date") or ""), reverse=False)
    return [{"key": a["key"], "title": a.get("title"), "kind": a.get("kind"),
             "outlet": a.get("outlet"),
             "text": (a.get("summary") or a.get("description") or "")[:800] or None}
            for a in out[:limit]]


def write_report(articles, assessed):
    by_key = {a["key"]: a for a in articles}
    dec = Counter(x["decision"] for x in assessed.values())
    held = sorted((x for x in assessed.values() if x["decision"] == "hold"),
                  key=lambda x: -x["score"])
    out = ["# News assessments — publish or hold", "",
           f"_Generated {date.today().isoformat()} by `news/scripts/assess.py` — "
           "do not edit by hand._", "",
           f"{len(assessed)} articles: **{dec.get('publish', 0)} published**, "
           f"{dec.get('hold', 0)} held (score below {PUBLISH_CUT}, a veto, or not "
           "in scope of the five debate questions per both screens).", "",
           "## Held back", "",
           "| Article | Outlet | Score | Lowest criterion |", "|---|---|---:|---|"]
    for x in held:
        a = by_key[x["key"]]
        low = min(x["criteria"], key=lambda c: c["rating"])
        out.append(f"| [{a['title'].replace('|', '/')}]({a['url']}) | {a.get('outlet')} "
                   f"| {x['score']} | {low['criterion']}: {low['reason']} |")
    datastore.write_text(REPORT, "\n".join(out) + "\n")
    return dec


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--key", help="print one article's assessment as JSON")
    ap.add_argument("--pending-screens", action="store_true",
                    help="print items lacking a debate-scope screen as JSON and exit")
    ap.add_argument("--limit", type=int, default=60)
    args = ap.parse_args()
    articles = load()
    if args.pending_screens:
        print(json.dumps({"questions": debate.QUESTIONS,
                          "items": pending_screens(args.limit, articles)},
                         ensure_ascii=False, indent=1))
        return
    screens = load_screens()
    assessed = {a["key"]: assess_article(a, screens) for a in articles}
    if args.key:
        if args.key not in assessed:
            raise SystemExit(f"unknown key {args.key!r}")
        print(json.dumps(assessed[args.key], ensure_ascii=False, indent=1))
        return
    dec = write_report(articles, assessed)
    print(f"Assessed {len(assessed)} articles → {REPORT.relative_to(ROOT)}: "
          f"publish {dec.get('publish', 0)}, hold {dec.get('hold', 0)}")


if __name__ == "__main__":
    main()
