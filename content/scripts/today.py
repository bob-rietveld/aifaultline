#!/usr/bin/env python3
"""Today: one short daily edition of the best new research and news.

Stdlib only. Bob, 2026-11-14: "the best of the day, you visit, view this and
be done". Each day after the daily run, one edition of at most five items:

  1. lead     the best new published paper: where it appeared (journals,
              leading working-paper series and labs before preprints), then
              whether it has a summary, then its curation tier, then whether its coded finding takes a clear
              side on a debate question, then the internal validity +
              usefulness score;
  2. counter  a published paper on the lead's question whose coded finding
              points the other way (the guide's purpose: same development,
              different conclusion); skipped when there is none;
  3. news     three published news items, highest news score first, one per
              outlet, never two on one story, spread over the questions.

Only items that passed the publish gates are picked, and no item is featured
twice. On a quiet day (no new paper, or only preprints and unranked venues)
the lead can be the best unfeatured paper of the last 7 days. The scores only order the candidates; they are never stored
in an edition or shown. Editions are frozen: the append-only store
content/data/daily_editions.jsonl keeps the keys picked each day, so a past
edition never changes; the site renders them at /today/.

  python3 content/scripts/today.py            # print today's picks (writes nothing)
  python3 content/scripts/today.py --write    # store today's edition once the
                                              #   day's evaluation has run (Render build)
  python3 content/scripts/today.py --ls       # stored editions
"""
import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "site"))
sys.path.insert(0, str(ROOT / "scripts"))
import build  # noqa: E402
import store as datastore  # noqa: E402

STORE = ROOT / "content" / "data" / "daily_editions.jsonl"
DECISIONS = "research/data/decisions.csv"
N_NEWS = 3
FALLBACK_DAYS = 7          # quiet day: the lead comes from the last week
COUNTER_REST_DAYS = 30     # a counterpoint is not repeated within a month
DECISION_RANK = {"core": 0, "supporting": 1, "caution": 2, "background": 3}
# where a paper appeared, coarsely (research/scripts/source_rank.py: TIERS):
# journals, leading series and labs first, then ranked journals and reports,
# then preprints and unranked venues; within a group the finer tier decides
STANDING_GROUP = {"top": 0, "leading": 0, "series": 0, "lab": 0, "ranked": 1, "report": 1}
SIDES = ("supports", "mixed", "contradicts")
OTHER_SIDE = {"supports": ("contradicts",), "contradicts": ("supports",),
              "mixed": ("supports", "contradicts")}


def day_of(d):
    return str(d or "")[:10]


def side_on(stances, key, questions):
    """(question, side) of a paper's first coded finding on one of its own
    debate questions, or (None, None)."""
    coded = ((stances or {}).get(key) or {}).get("stances") or {}
    for q in build.CLAIMS_ORDER:
        st = (coded.get(q) or {}).get("stance")
        if q in questions and st in SIDES:
            return q, st
    return None, None


def featured(editions, since=None):
    out = set()
    for e in editions:
        if since and e.get("date", "") < since:
            continue
        out |= {k for k in (e.get("lead"), e.get("counter")) if k}
        out |= set(e.get("news") or [])
    return out


def pick(day, papers, news, ctx, editions):
    """One edition for `day` (YYYY-MM-DD). `papers`/`news` are the published
    records; ctx holds {rank: key -> sort tuple, news_score: key -> float,
    questions: (kind, key) -> [q], stances: key -> Jev coding, order: key ->
    library position, outlet: key -> source slug}. Returns the edition record."""
    editions = sorted((e for e in editions if e.get("date", "") < day), key=lambda e: e["date"])
    prev = editions[-1]["date"] if editions else (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    seen = featured(editions)
    qs = ctx["questions"]

    def fresh(rows, since):
        return [r for r in rows if since < day_of(r.get("collected")) <= day and r["key"] not in seen]

    new_papers = fresh(papers, prev)
    new_news = fresh(news, prev)

    def paper_rank(p):
        decision, tier, score = ctx["rank"][p["key"]]
        _, st = side_on(ctx["stances"], p["key"], qs.get(("paper", p["key"]), []))
        clear = 0 if st in ("supports", "contradicts") else 1 if st == "mixed" else 2
        return (STANDING_GROUP.get(tier, 2), not p.get("summary"), decision, clear,
                build.source_rank.TIER_ORDER.get(tier, 9), score)

    # a quiet day, or only preprints and unranked venues: the best unfeatured
    # paper of the past week can lead instead
    week = fresh(papers, (date.fromisoformat(day) - timedelta(days=FALLBACK_DAYS)).isoformat())
    strong = [p for p in new_papers if paper_rank(p)[0] < 2]
    pool = new_papers if strong else (new_papers + week)
    lead = min(pool, key=paper_rank) if pool else None

    counter = None
    if lead:
        q, st = side_on(ctx["stances"], lead["key"], qs.get(("paper", lead["key"]), []))
        if q:
            rest = featured(editions, (date.fromisoformat(day) - timedelta(days=COUNTER_REST_DAYS)).isoformat())
            opp = [p for p in papers if p["key"] != lead["key"] and p["key"] not in rest
                   and q in qs.get(("paper", p["key"]), [])
                   and side_on(ctx["stances"], p["key"], [q])[1] in OTHER_SIDE[st]]
            if opp:
                counter = min(opp, key=lambda p: ctx["order"].get(p["key"], 1e9))

    # news: best first, one per outlet, one per story, then spread the questions
    news_pool = new_news or fresh(news, (date.fromisoformat(day) - timedelta(days=2)).isoformat())
    ranked = sorted(news_pool, key=lambda a: (-ctx["news_score"].get(a["key"], 0), not a.get("summary"),
                                              a["key"]))
    covered = set(qs.get(("paper", lead["key"]), [])[:1]) if lead else set()
    picks, outlets = [], set()
    for want_new in (True, False):
        for a in ranked:
            if len(picks) == N_NEWS:
                break
            if a in picks or ctx["outlet"].get(a["key"]) in outlets:
                continue
            if any(same_story(a.get("title") or "", b.get("title") or "") for b in picks):
                continue
            aq = set(qs.get(("news", a["key"]), []))
            if want_new and aq and aq <= covered:
                continue
            picks.append(a)
            outlets.add(ctx["outlet"].get(a["key"]))
            covered |= aq
    return {"date": day, "lead": lead["key"] if lead else None,
            "counter": counter["key"] if counter else None,
            "news": [a["key"] for a in picks],
            "added": {"papers": len(new_papers), "news": len(new_news)},
            "quiet": bool(lead) and lead not in new_papers,
            "since": prev}


def words(title):
    out = set()
    for tok in title.casefold().split():
        tok = tok.strip(".,:;!?'\"()%$€–-")
        if any(c.isdigit() for c in tok):
            out.add(tok)
        elif len(tok) > 3:
            out.add(tok[:5])
    return out


def same_story(a, b):
    """Two outlets' headlines on one event (as in scripts/newsletter_issue.py)."""
    wa, wb = words(a), words(b)
    both = wa & wb
    if not wa or not wb:
        return False
    number = any(any(c.isdigit() for c in w) for w in both)
    return len(both) >= 2 and (number or len(both) / min(len(wa), len(wb)) >= 0.4)


def context(papers, news):
    """Published papers and news plus the private orderings pick() needs."""
    actx = build.assess.load_context()
    assessed = {p["key"]: build.assess.assess_paper(p, actx) for p in papers}
    pub = [p for p in papers if build.assess.is_published(p, assessed[p["key"]], actx["cited"])]
    news_keys = build.news_assess.published_keys(news)
    pub_news = [a for a in news if a.get("key") in news_keys]
    screens = build.news_assess.load_screens()
    srcs = build.item_sources(pub, pub_news)
    rank = {}
    for p in pub:
        a = assessed[p["key"]]
        rank[p["key"]] = (DECISION_RANK.get(a["decision"], 4), build.paper_standing(p)[0],
                          -(a["validity"]["score"] + a["usefulness"]["score"]))
    ctx = {"rank": rank,
           "news_score": {a["key"]: build.news_assess.assess_article(a, screens)["score"] for a in pub_news},
           "questions": build.item_questions(),
           "stances": build.latest_by(build.load_optional_jsonl(
               ROOT / "research" / "data" / "paper_stances.jsonl"), "key"),
           "order": {p["key"]: i for i, p in enumerate(build.key_first_order(pub))},
           "outlet": {a["key"]: srcs[("news", a["key"])][1] for a in pub_news}}
    return pub, pub_news, ctx


def load_editions():
    """Stored editions, one per date (the first stored for a date wins)."""
    out = {}
    for e in build.load_optional_jsonl(STORE):
        out.setdefault(e.get("date"), e)
    return [out[d] for d in sorted(out)]


def evaluated_on():
    """UTC date of the last paper evaluation (assess.py writes decisions.csv)."""
    try:
        rows = datastore.backend().list(DECISIONS)
    except Exception:  # noqa: BLE001
        return None
    for r in rows:
        if r.get("name") == DECISIONS:
            return datetime.fromtimestamp(r["updatedAt"] / 1000, tz=timezone.utc).date().isoformat()
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="store today's edition (once per day)")
    ap.add_argument("--ls", action="store_true")
    ap.add_argument("--day", default=datetime.now(timezone.utc).date().isoformat())
    args = ap.parse_args()
    editions = load_editions()
    if args.ls:
        for e in editions:
            print(f'{e["date"]}  lead={e.get("lead")}  counter={e.get("counter")}  '
                  f'news={len(e.get("news") or [])}  added={e.get("added")}')
        return
    if args.write:
        if any(e["date"] == args.day for e in editions):
            print(json.dumps({"date": args.day, "skipped": "edition already stored"}))
            return
        if evaluated_on() != args.day:
            print(json.dumps({"date": args.day, "skipped": "today's evaluation has not run yet"}))
            return
    papers = build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl")
    news = build.load_jsonl(ROOT / "news" / "data" / "articles.jsonl")
    pub, pub_news, ctx = context(papers, news)
    rec = pick(args.day, pub, pub_news, ctx, editions)
    if not rec["lead"] and not rec["news"]:
        print(json.dumps({"date": args.day, "skipped": "nothing published to feature"}))
        return
    if args.write:
        rec["created"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        datastore.append_jsonl(STORE, [rec])
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main()
