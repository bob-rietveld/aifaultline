#!/usr/bin/env python3
"""Essentials: the key papers, figures, people and sources per debate question.

For anyone short on time (Bob, 2026-10-29: "limited time, not limited
understanding"). One set for the whole debate ("all") and one per debate
question, each with four short lists:

  papers   — published papers in scope for the question, chosen for their
             weight in the debate (citations, cited by this guide, benchmark)
  figures  — checked data points (session-coded or accepted Clairic points),
             each shown with its verbatim quote
  people   — profiled researchers, spanning documented positions
  sources  — researcher newsletters already collected (by outlet name) and
             outside aggregators from the resources store (by resource id)

The AI-in-the-loop pattern holds: `candidates()` ranks candidates by fixed
rules (the signals stay in this JSON and are never shown on the site), the
scheduled Claude session picks and writes one plain "why" line per pick, and
`validate()` (called by merge_content.py --type essentials) rejects anything
unpublished, out of scope, unbalanced or written in ranking language.
Records go to the append-only content/data/essentials.jsonl store; the
latest record per set id wins.

Usage:
  python3 content/scripts/pending.py --type essentials        # sets due (JSON)
  python3 content/scripts/essentials.py --candidates jobs      # one set's candidates
  python3 content/scripts/merge_content.py --type essentials <records.json>
"""
import argparse
import json
import math
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "research" / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)
import debate  # noqa: E402

STORE = ROOT / "content" / "data" / "essentials.jsonl"
SETS = ["all"] + list(debate.QUESTIONS)
# list name -> (min, max) picks per set
SIZES = {"papers": (3, 5), "figures": (3, 5), "people": (3, 5), "sources": (3, 5)}
WHY_MAX = 200
STALE_DAYS = 14
RECENT_DAYS = 365

FOR_SIDE = {"supports"}
OTHER_SIDE = {"contradicts", "mixed"}
AGREE = {"agree", "lean_agree"}
DISAGREE = {"disagree", "lean_disagree", "mixed"}

# Picks are chosen for weight in the debate, but the page never ranks people
# or work: no superlatives, no verdicts on quality.
RANKING_WORDS = re.compile(
    r"\b(best|greatest|most important|most influential|must[- ]read|leading|top|"
    r"definitive|brilliant|renowned|famous|genius|star|legendary|seminal|landmark|"
    r"groundbreaking|world[- ]class|influential|authoritative|essential reading)\b", re.I)
MARKUP = re.compile(r"[\[\]*_`<>]|https?://")


# ------------------------------------------------------------------ data --

def _latest(rows, *keys):
    out = {}
    for r in rows:
        k = tuple(r.get(x) for x in keys)
        if all(k):
            out[k if len(k) > 1 else k[0]] = r
    return out


class Data:
    """Everything the selector and the validator read, loaded once."""

    def __init__(self):
        import assess
        import datapoints
        sys.path.insert(0, str(ROOT / "news" / "scripts"))
        import importlib.util
        spec = importlib.util.spec_from_file_location("news_assess", ROOT / "news" / "scripts" / "assess.py")
        news_assess = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(news_assess)

        papers = datastore.read_jsonl(ROOT / "research/data/papers.jsonl")
        ctx = assess.load_context()
        published = assess.published_keys(papers, ctx)
        self.papers = {p["key"]: p for p in papers if p["key"] in published}
        self.cited = set(ctx["cited"])
        self.benchmarks = set(ctx["benchmarks"])
        self.paper_qs = self._questions(ctx["screens"], ctx["jev"])
        self.sides = {k: r.get("stances") or {}
                      for k, r in _latest(datastore.read_jsonl(ROOT / "research/data/paper_stances.jsonl"), "key").items()}
        self.points = {k: r for k, r in datapoints.all_records(papers).items() if k in self.papers}

        self.people = _latest(datastore.read_jsonl(ROOT / "network/data/people.jsonl"), "author_id")
        self.stances = defaultdict(dict)
        for (aid, claim), r in _latest(datastore.read_jsonl(ROOT / "network/data/stances.jsonl"),
                                       "author_id", "claim").items():
            if r.get("stance") and r["stance"] != "unknown":
                self.stances[aid][claim] = r["stance"]
        try:
            graph = json.loads(datastore.read_text(ROOT / "network/graph.json"))
        except Exception:
            graph = {}
        self.nodes = {n["id"]: n for n in graph.get("nodes", [])}

        articles = datastore.read_jsonl(ROOT / "news/data/articles.jsonl")
        news_pub = news_assess.published_keys(articles)
        nscreens = debate.latest_scoped(datastore.read_jsonl(news_assess.SCREENS))
        njev = debate.latest_scoped(datastore.read_jsonl(news_assess.JEV_SCREENS))
        self.newsletters = defaultdict(list)  # outlet -> [(date, questions)]
        for a in articles:
            if a["key"] in news_pub and str(a.get("source_id") or "").startswith("rss:substack-"):
                qs = (nscreens.get(a["key"]) or {}).get("questions") or (njev.get(a["key"]) or {}).get("questions") or []
                self.newsletters[a.get("outlet") or ""].append(((a.get("date") or "")[:10], qs))
        self.resources = _latest(datastore.read_jsonl(ROOT / "content/data/resources.jsonl"), "id")
        self.today = date.today()

    def _questions(self, screens, jev):
        out = {}
        for key in self.papers:
            qs = (screens.get(key) or {}).get("questions") or (jev.get(key) or {}).get("questions") or []
            out[key] = set(q for q in qs if q in debate.QUESTIONS)
        notes = _latest(datastore.read_jsonl(ROOT / "content/data/claim_notes.jsonl"), "claim")
        for q, note in notes.items():
            for ref in note.get("sources") or []:
                if ref.get("paper_key") in out and q in debate.QUESTIONS:
                    out[ref["paper_key"]].add(q)
        return out

    # helpers shared by the selector, the validator and the site
    def in_scope(self, key, set_id):
        qs = self.paper_qs.get(key, set())
        return bool(qs) if set_id == "all" else set_id in qs

    def side(self, key, set_id):
        """Jev's coding of the paper's finding: on the question, or for "all"
        on the first question it addresses."""
        st = self.sides.get(key, {})
        claims = list(debate.QUESTIONS) if set_id == "all" else [set_id]
        for c in claims:
            s = (st.get(c) or {}).get("stance")
            if s and s != "not_addressed":
                return c, s
        return None, None

    def person_side(self, aid, set_id):
        st = self.stances.get(aid, {})
        claims = list(debate.QUESTIONS) if set_id == "all" else [set_id]
        return {c: st[c] for c in claims if c in st}

    def newsletter_posts(self, outlet, set_id, days=90):
        out = []
        for d, qs in self.newsletters.get(outlet, []):
            try:
                age = (self.today - date.fromisoformat(d)).days
            except ValueError:
                continue
            if age <= days and (qs if set_id == "all" else set_id in qs):
                out.append(d)
        return sorted(out)

    def find_point(self, key, label):
        for p in (self.points.get(key) or {}).get("points", []):
            if p.get("label") == label:
                return p
        return None


def _age_days(d, today):
    try:
        return (today - date.fromisoformat((d or "")[:10])).days
    except ValueError:
        return None


def _lead(p):
    a = (p.get("authors") or [{}])[0]
    return (a.get("name") or "").casefold()


# ------------------------------------------------------------ candidates --

def candidates(data, set_id, n=15):
    """The ranked candidates for one set, with the facts the session needs to
    pick and write the reasons. Signals are internal and never published."""
    today = data.today

    def paper_signal(p):
        age = max(1, (_age_days(p.get("date"), today) or 365) / 365)
        s = math.log1p((p.get("cited_by") or 0) / age) * 10
        s += 25 if p["key"] in data.cited else 0
        s += 20 if p["key"] in data.benchmarks else 0
        s += 5 if p.get("summary") else 0
        return round(s, 1)

    papers = []
    for p in data.papers.values():
        if not data.in_scope(p["key"], set_id):
            continue
        claim, side = data.side(p["key"], set_id)
        age = _age_days(p.get("date"), today)
        papers.append({
            "key": p["key"], "signal": paper_signal(p), "title": p.get("title"),
            "authors": [a.get("name") for a in (p.get("authors") or [])[:4]],
            "date": p.get("date"), "venue": p.get("venue"), "cited_by": p.get("cited_by"),
            "cited_in_guide": p["key"] in data.cited, "benchmark": p["key"] in data.benchmarks,
            "recent": age is not None and age <= RECENT_DAYS,
            "questions": sorted(data.paper_qs.get(p["key"], ())), "side": side, "side_on": claim,
            "summary": p.get("summary") or (p.get("abstract") or "")[:600]})
    papers.sort(key=lambda x: -x["signal"])
    # keep a few recent papers in view even when older ones outscore them
    recent = [x for x in papers if x["recent"]][:4]
    papers = papers[:n] + [x for x in recent if x not in papers[:n]]

    figures = []
    for key, rec in data.points.items():
        p = data.papers[key]
        for pt in rec.get("points", []):
            if set_id != "all" and pt.get("claim") != set_id:
                continue
            figures.append({
                "key": key, "label": pt.get("label"), "claim": pt.get("claim"),
                "measure": pt.get("measure"), "unit": pt.get("unit"), "value": pt.get("value"),
                "low": pt.get("low"), "high": pt.get("high"), "horizon": pt.get("horizon"),
                "quote": pt.get("quote"), "paper": p.get("title"), "date": p.get("date"),
                "signal": paper_signal(p), "benchmark": key in data.benchmarks})
    figures.sort(key=lambda x: -x["signal"])

    people = []
    for aid, rec in data.people.items():
        pos = data.person_side(aid, set_id)
        if not pos:
            continue
        node = data.nodes.get(aid) or {}
        people.append({
            "author_id": aid, "name": rec.get("name"), "role_line": rec.get("role_line"),
            "positions": pos, "pr_rank": node.get("pr_rank"),
            "links": [l.get("kind") for l in rec.get("links") or []],
            "bio": rec.get("bio_md")})
    people.sort(key=lambda x: (-len(x["positions"]), x["pr_rank"] or 10**6))

    sources = []
    for outlet in data.newsletters:
        posts = data.newsletter_posts(outlet, set_id)
        if posts:
            sources.append({"name": outlet, "kind": "newsletter", "in_scope_posts_90d": len(posts),
                            "last_post": posts[-1]})
    sources.sort(key=lambda x: (-x["in_scope_posts_90d"], x["name"]))
    outside = [{"resource": rid, "title": r.get("title"), "org": r.get("org"), "kind": r.get("kind"),
                "url": r.get("url"), "note": r.get("note_md")}
               for rid, r in sorted(data.resources.items())]

    return {"id": set_id, "question": debate.QUESTIONS.get(set_id, "The whole debate"),
            "papers": papers, "figures": figures[:25], "people": people[:12],
            "newsletters": sources, "outside_sources": outside}


# ------------------------------------------------------------- validation --

def _check_why(item, at, errors):
    why = item.get("why")
    if not (isinstance(why, str) and why.strip()):
        errors.append(f"{at}: why must be a non-empty string")
        return
    if len(why) > WHY_MAX:
        errors.append(f"{at}: why exceeds {WHY_MAX} chars ({len(why)})")
    if RANKING_WORDS.search(why):
        errors.append(f"{at}: why uses ranking language ({RANKING_WORDS.search(why).group(0)!r})")
    if MARKUP.search(why):
        errors.append(f"{at}: why must be plain text (no markup or links)")


def validate(rec, data, where, errors):
    """Validate one essentials record; append problems to `errors`."""
    n_before = len(errors)
    set_id = rec.get("id")
    if set_id not in SETS:
        errors.append(f"{where}: id must be one of {', '.join(SETS)}, got {set_id!r}")
        return False
    for name, (lo, hi) in SIZES.items():
        items = rec.get(name)
        if not isinstance(items, list) or not lo <= len(items) <= hi:
            errors.append(f"{where}: {name} must be a list of {lo} to {hi} picks")
            return False
    extra = set(rec) - set(SIZES) - {"id", "added", "updated", "ai_generated"}
    if extra:
        errors.append(f"{where}: unknown fields {sorted(extra)}")

    # papers: published, in scope, distinct lead authors, both sides, one recent
    keys, leads, sides, recent = set(), set(), set(), False
    for i, it in enumerate(rec["papers"]):
        at = f"{where}: papers[{i}]"
        p = data.papers.get(it.get("key")) if isinstance(it, dict) else None
        if not p:
            errors.append(f"{at}: key {it.get('key') if isinstance(it, dict) else it!r} is not a published paper")
            continue
        if not data.in_scope(p["key"], set_id):
            errors.append(f"{at}: {p['key']} is not in scope for {set_id}")
        if p["key"] in keys:
            errors.append(f"{at}: duplicate paper {p['key']}")
        keys.add(p["key"])
        lead = _lead(p)
        if lead and lead in leads:
            errors.append(f"{at}: second paper by lead author {lead!r}")
        leads.add(lead)
        sides.add(data.side(p["key"], set_id)[1])
        age = _age_days(p.get("date"), data.today)
        recent |= age is not None and age <= RECENT_DAYS
        _check_why(it, at, errors)
    pool = [k for k in data.papers if data.in_scope(k, set_id)]
    pool_sides = {data.side(k, set_id)[1] for k in pool}
    if pool_sides & FOR_SIDE and pool_sides & OTHER_SIDE and not (sides & FOR_SIDE and sides & OTHER_SIDE):
        errors.append(f"{where}: papers must include evidence on both sides "
                      f"(at least one 'supports' and one 'contradicts' or 'mixed')")
    if not recent and any((_age_days(data.papers[k].get("date"), data.today) or 10**6) <= RECENT_DAYS for k in pool):
        errors.append(f"{where}: papers must include at least one from the last {RECENT_DAYS} days")

    # figures: checked points of published papers, on the question, >= 2 papers
    fig_papers, seen = set(), set()
    for i, it in enumerate(rec["figures"]):
        at = f"{where}: figures[{i}]"
        if not isinstance(it, dict):
            errors.append(f"{at}: must be an object with key + label")
            continue
        pt = data.find_point(it.get("key"), it.get("label"))
        if not pt:
            errors.append(f"{at}: no checked data point {it.get('label')!r} for {it.get('key')!r}")
            continue
        if set_id != "all" and pt.get("claim") != set_id:
            errors.append(f"{at}: point is about {pt.get('claim')}, not {set_id}")
        if (it["key"], it["label"]) in seen:
            errors.append(f"{at}: duplicate figure")
        seen.add((it["key"], it["label"]))
        fig_papers.add(it["key"])
        if "why" in it:
            _check_why(it, at, errors)
    if len(fig_papers) < 2:
        errors.append(f"{where}: figures must come from at least two papers")

    # people: profiled, with a documented position here; both sides when they exist
    agree = disagree = False
    seen = set()
    for i, it in enumerate(rec["people"]):
        at = f"{where}: people[{i}]"
        aid = it.get("author_id") if isinstance(it, dict) else None
        if aid not in data.people:
            errors.append(f"{at}: {aid!r} has no profile")
            continue
        if aid in seen:
            errors.append(f"{at}: duplicate person {aid}")
        seen.add(aid)
        pos = data.person_side(aid, set_id)
        if not pos:
            errors.append(f"{at}: {aid} has no documented position on {set_id}")
        agree |= any(s in AGREE for s in pos.values())
        disagree |= any(s in DISAGREE for s in pos.values())
        _check_why(it, at, errors)
    pool_pos = [data.person_side(a, set_id) for a in data.people]
    if (any(s in AGREE for p in pool_pos for s in p.values())
            and any(s in DISAGREE for p in pool_pos for s in p.values())
            and not (agree and disagree)):
        errors.append(f"{where}: people must span documented positions "
                      f"(at least one agrees and one disagrees or finds it complicated)")

    # sources: an active researcher newsletter, or an outside resource
    outside, seen = 0, set()
    for i, it in enumerate(rec["sources"]):
        at = f"{where}: sources[{i}]"
        if not isinstance(it, dict):
            errors.append(f"{at}: must be an object")
            continue
        if it.get("resource"):
            if it["resource"] not in data.resources:
                errors.append(f"{at}: resource {it['resource']!r} not in the resources store")
            outside += 1
            ref = ("r", it["resource"])
        elif it.get("name"):
            posts = data.newsletter_posts(it["name"], "all", days=60)
            if it["name"] not in data.newsletters:
                errors.append(f"{at}: newsletter {it['name']!r} is not a collected newsletter")
            elif not posts:
                errors.append(f"{at}: newsletter {it['name']!r} has no published post in the last 60 days")
            ref = ("n", it["name"])
        else:
            errors.append(f"{at}: needs a newsletter name or a resource id")
            continue
        if ref in seen:
            errors.append(f"{at}: duplicate source")
        seen.add(ref)
        _check_why(it, at, errors)
    if set_id == "all" and outside < 2:
        errors.append(f"{where}: the 'all' set needs at least two outside aggregators")
    return len(errors) == n_before


def latest_sets(rows=None):
    """{set id: latest record}."""
    rows = datastore.read_jsonl(STORE) if rows is None else rows
    return {r["id"]: r for r in rows if r.get("id") in SETS}


def pending(limit=len(SETS)):
    """Sets that are missing or older than STALE_DAYS, with their candidates."""
    have = latest_sets()
    today = date.today()
    due = []
    for s in SETS:
        rec = have.get(s)
        age = _age_days(rec.get("updated"), today) if rec else None
        if rec is None or age is None or age > STALE_DAYS:
            due.append((s, "missing" if rec is None else f"stale ({age} days old)"))
    if not due:
        return []
    data = Data()
    out = []
    for s, reason in due[:limit]:
        c = candidates(data, s)
        c["reason"] = reason
        if s in have:
            c["current"] = have[s]
        out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser(description="Essentials candidates (JSON).")
    ap.add_argument("--candidates", choices=SETS, help="print one set's candidates")
    args = ap.parse_args()
    if args.candidates:
        print(json.dumps(candidates(Data(), args.candidates), ensure_ascii=False, indent=1))
    else:
        print(json.dumps(pending(), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
