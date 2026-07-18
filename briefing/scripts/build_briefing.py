#!/usr/bin/env python3
"""Assemble the current ISO week's raw material into a weekly briefing.

Reads the append-only stores (papers, news articles, signature history,
stances) and writes/updates briefing/briefings/YYYY-WW.md: a title, a lede
slot, and one section per non-empty stream. The lede itself is written by
the scheduled Claude session (pending/merge pattern — see CLAUDE.md):

  python3 briefing/scripts/build_briefing.py [--date YYYY-MM-DD]
  python3 briefing/scripts/build_briefing.py --pending   # also print the
      week's material as JSON for the session to write the lede, then:
  python3 briefing/scripts/merge_briefing.py lede.json

Briefing files are generated artifacts (like report/ — see briefing/PLAN.md):
this script regenerates the sections each run but preserves an already
merged lede block, so re-running after merge_briefing.py is safe.
"""
import argparse
import csv
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PAPERS = ROOT / "research" / "data" / "papers.jsonl"
ARTICLES = ROOT / "news" / "data" / "articles.jsonl"
HISTORY = ROOT / "data" / "history.csv"
STANCES = ROOT / "network" / "data" / "stances.jsonl"
GRAPH = ROOT / "network" / "graph.json"
OUT_DIR = ROOT / "briefing" / "briefings"

MAX_PAPERS = 10
MAX_NEWS = 10
MAX_STANCE_AUTHORS = 12

PENDING_MARKER = "<!-- lede: pending -->"
LEDE_START = "<!-- lede:start -->"
LEDE_END = "<!-- lede:end -->"


def load_jsonl(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def week_of(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}", date.fromisocalendar(y, w, 1)


def in_window(iso, lo, hi):
    return bool(iso) and lo.isoformat() <= iso[:10] <= hi.isoformat()


def collect(today):
    week, start = week_of(today)

    papers = [p for p in load_jsonl(PAPERS)
              if in_window(p.get("collected"), start, today)]
    papers.sort(key=lambda p: (-(p.get("score") or 0), p["key"]))

    news = [a for a in load_jsonl(ARTICLES)
            if in_window(a.get("collected"), start, today)]
    news.sort(key=lambda a: (-(a.get("score") or 0), a["key"]))

    sig_rows = []
    if HISTORY.exists():
        with open(HISTORY, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if in_window(row.get("date"), start, today):
                    sig_rows.append(row)
    sig_delta = None
    if sig_rows:
        sig_delta = {
            "runs": len(sig_rows),
            "new": sum(int(r["new"] or 0) for r in sig_rows),
            "deactivated": sum(int(r["deactivated"] or 0) for r in sig_rows),
            "tracked": int(sig_rows[-1]["tracked"] or 0),
            "as_of": sig_rows[-1]["date"],
        }

    stance_recs = [s for s in load_jsonl(STANCES)
                   if in_window(s.get("classified"), start, today)]
    names = {}
    if GRAPH.exists():
        names = {n["id"]: n["name"]
                 for n in json.loads(GRAPH.read_text(encoding="utf-8"))["nodes"]}
    by_author = {}
    for s in stance_recs:
        by_author.setdefault(s["author_id"], []).append(s)
    stance_updates = [
        {"author_id": aid, "name": names.get(aid, aid),
         "n_claims": len({s["claim"] for s in recs}),
         "stances": {s["claim"]: s["stance"] for s in recs}}
        for aid, recs in sorted(by_author.items())
    ]

    return {"week": week, "week_start": start.isoformat(),
            "date": today.isoformat(), "papers": papers, "news": news,
            "sig_delta": sig_delta, "stance_updates": stance_updates}


def render(m):
    lines = [f"# Weekly briefing — {m['week']}", "", PENDING_MARKER, ""]

    if m["papers"]:
        lines.append("## New research")
        lines.append("")
        for p in m["papers"][:MAX_PAPERS]:
            venue = f" — *{p['venue']}*" if p.get("venue") else ""
            year = f", {p['date'][:4]}" if p.get("date") else ""
            title = p["title"].strip()
            link = f"[{title}]({p['url']})" if p.get("url") else title
            lines.append(f"- {link}{venue}{year}")
        extra = len(m["papers"]) - MAX_PAPERS
        if extra > 0:
            lines.append(f"- *…and {extra} more in the "
                         f"[research database](../../research/data/papers.jsonl).*")
        lines.append("")

    if m["news"]:
        lines.append("## In the news")
        lines.append("")
        for a in m["news"][:MAX_NEWS]:
            title = a["title"].strip()
            link = f"[{title}]({a['url']})" if a.get("url") else title
            meta = " · ".join(x for x in [a.get("outlet"), a.get("topic"),
                                          (a.get("region") or "").upper() or None]
                              if x)
            lines.append(f"- {link} — {meta}" if meta else f"- {link}")
        extra = len(m["news"]) - MAX_NEWS
        if extra > 0:
            lines.append(f"- *…and {extra} more in the "
                         f"[news database](../../news/data/articles.jsonl).*")
        lines.append("")

    if m["sig_delta"]:
        d = m["sig_delta"]
        lines.append("## Signatures")
        lines.append("")
        lines.append(f"- **{d['tracked']:,}** signatures tracked as of "
                     f"{d['as_of']} — {d['new']:,} new and "
                     f"{d['deactivated']:,} deactivated this week "
                     f"({d['runs']} scrape run(s)).")
        lines.append("")

    if m["stance_updates"]:
        lines.append("## Stance updates")
        lines.append("")
        n_recs = sum(u["n_claims"] for u in m["stance_updates"])
        lines.append(f"Positions coded or revised this week: {n_recs} "
                     f"(author, claim) records across "
                     f"{len(m['stance_updates'])} authors "
                     f"(see the [network map](../../network/graph.json) "
                     f"for evidence-cited detail).")
        lines.append("")
        shown = sorted(m["stance_updates"],
                       key=lambda u: (-u["n_claims"], u["author_id"]))
        for u in shown[:MAX_STANCE_AUTHORS]:
            lines.append(f"- **{u['name']}** — {u['n_claims']} claim(s) coded")
        extra = len(shown) - MAX_STANCE_AUTHORS
        if extra > 0:
            lines.append(f"- *…and {extra} more authors.*")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def preserve_lede(new_text, old_text):
    """Carry an already merged lede block over from the previous file."""
    m = re.search(re.escape(LEDE_START) + r"\n.*?" + re.escape(LEDE_END),
                  old_text, re.DOTALL)
    if m:
        return new_text.replace(PENDING_MARKER, m.group(0), 1)
    return new_text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="build as of this date (YYYY-MM-DD, "
                                   "default today)")
    ap.add_argument("--pending", action="store_true",
                    help="also print the week's material as JSON for the "
                         "lede-writing session")
    args = ap.parse_args()
    today = date.fromisoformat(args.date) if args.date else date.today()

    m = collect(today)
    out = OUT_DIR / f"{m['week']}.md"
    text = render(m)
    if out.exists():
        text = preserve_lede(text, out.read_text(encoding="utf-8"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")

    if args.pending:
        print(json.dumps({
            "week": m["week"],
            "week_start": m["week_start"],
            "papers": [{"key": p["key"], "title": p["title"],
                        "venue": p.get("venue"), "score": p.get("score")}
                       for p in m["papers"][:MAX_PAPERS]],
            "news": [{"key": a["key"], "title": a["title"],
                      "outlet": a.get("outlet"), "topic": a.get("topic"),
                      "region": a.get("region"), "score": a.get("score")}
                     for a in m["news"][:MAX_NEWS]],
            "sig_delta": m["sig_delta"],
            "stance_updates": m["stance_updates"],
        }, ensure_ascii=False, indent=1))
    else:
        print(f"{out.relative_to(ROOT)}: {len(m['papers'])} papers, "
              f"{len(m['news'])} articles, "
              f"{len(m['stance_updates'])} stance authors"
              + ("" if PENDING_MARKER not in text else " — lede pending"))


if __name__ == "__main__":
    main()
