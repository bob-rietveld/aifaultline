#!/usr/bin/env python3
"""Summary of the day: a short written overview of everything new on Today.

Stdlib only. Bob, 2026-11-27: "Make a tab in the daily summary, where you
generate a small summary of the articles and news found for that day, include
references, and try to group topics if possible." It shows as the Summary tab
of the daily edition (/today/summary/, /today/<date>/summary/), next to the
edition's picks.

The pool is every paper and news item that is new on `day` and published:
added to the library in the last ADDED_DAYS days, papers dated within
today.PAPER_DAYS days and news within NEWS_DAYS (the same freshness as the
edition, a little wider because the daily run sees yesterday's finds only once
Jev has screened them at that deploy), and never in an earlier summary, so each
item is summarised once. At most MAX_ITEMS (library order for papers, the news
model's order for news); the rest are counted, not dropped from the library.

AI-in-the-loop (CLAUDE.md): this script never calls a model. The daily run
does, after the evaluation:

  python3 content/scripts/daily_summary.py --pending        # the day's pool (JSON)
  # → {date, groups: [{label, text, items: [key, ...]}]}: 1-6 topic groups
  #   covering every pool item once; text 1-4 plain sentences that cite the
  #   group's items as [1], [2] … (positions in `items`), grounded only in the
  #   emitted titles and summaries, then:
  python3 content/scripts/daily_summary.py --merge <summary.json>
  python3 content/scripts/daily_summary.py --ls

validate() rejects unknown or missing keys, uncited items, markers out of
range, markup or links, ranking words, and any number the cited items' own
text does not state. Records go to the append-only store
content/data/daily_summaries.jsonl (latest per date wins); the site labels the
summary AI-written.
"""
import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "content" / "scripts"))
sys.path.insert(0, str(ROOT / "site"))
sys.path.insert(0, str(ROOT / "scripts"))
import today  # noqa: E402
from today import build  # noqa: E402
import store as datastore  # noqa: E402

STORE = ROOT / "content" / "data" / "daily_summaries.jsonl"
ADDED_DAYS = 3        # added today, yesterday or the day before
NEWS_DAYS = 2         # news dated within two days
MAX_ITEMS = 40
MAX_GROUPS = 6
MAX_SENTENCES = 4
MAX_TEXT = 600        # characters per group, citation markers left out
MAX_LABEL_WORDS = 5

RANKING_WORDS = re.compile(
    r"\b(best|worst|greatest|most important|must[- ]read|leading|top|definitive|"
    r"brilliant|renowned|famous|landmark|groundbreaking|seminal|stunning|shocking|"
    r"bombshell|alarming|game[- ]chang\w*|revolutionary|unprecedented)\b", re.I)
MARKUP = re.compile(r"[*_`<>{}]|https?://|www\.")
MARKER = re.compile(r"\[(\d+)\]")
NUMBER = re.compile(r"\d[\d,.]*")


def load_summaries():
    """{date: record}, the latest row per date."""
    out = {}
    for r in build.load_optional_jsonl(STORE):
        if r.get("date"):
            out[r["date"]] = r
    return out


def summarised(summaries, before):
    return {k for d, r in summaries.items() if d < before
            for g in r.get("groups") or [] for k in g.get("items") or []}


def pool(day, pub, pub_news, ctx, summaries):
    """(papers, news, n_left_out): the new published items for `day`."""
    seen = summarised(summaries, day)

    def back(n):
        return (date.fromisoformat(day) - timedelta(days=n)).isoformat()

    def fresh(rows, days):
        return [r for r in rows if r["key"] not in seen
                and back(ADDED_DAYS) < today.day_of(r.get("collected")) <= day
                and back(days) <= (today.published_on(r.get("date")) or "") <= day]

    papers = sorted(fresh(pub, today.PAPER_DAYS), key=lambda p: ctx["order"].get(p["key"], 1e9))
    news = sorted(fresh(pub_news, NEWS_DAYS),
                  key=lambda a: (-ctx["news_score"].get(a["key"], 0), a["key"]))
    n_papers = min(len(papers), max(MAX_ITEMS // 2, MAX_ITEMS - len(news)))
    n_news = min(len(news), MAX_ITEMS - n_papers)
    return papers[:n_papers], news[:n_news], len(papers) + len(news) - n_papers - n_news


def item_text(it):
    """What the summary may draw on for one item: title and its own summary
    (a paper without one: the start of its abstract)."""
    body = it.get("summary") or (it.get("abstract") or "")[:700]
    return f'{it.get("title") or ""}. {body}'.strip()


def pending(day):
    papers = build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl")
    news = build.load_jsonl(ROOT / "news" / "data" / "articles.jsonl")
    pub, pub_news, ctx = today.context(papers, news)
    ps, ns, left = pool(day, pub, pub_news, ctx, load_summaries())
    srcs = build.item_sources(ps, ns)
    items = []
    for kind, rows in (("paper", ps), ("news", ns)):
        for it in rows:
            k = "newsletter" if kind == "news" and build.is_newsletter_item(it) else kind
            items.append({"key": it["key"], "kind": k, "title": it.get("title"),
                          "source": srcs[(kind, it["key"])][0], "date": today.published_on(it.get("date")),
                          "questions": ctx["questions"].get((kind, it["key"]), []),
                          "text": item_text(it)})
    return {"date": day, "items": items, "left_out": left,
            "instructions": "Group every item into 1-6 topics (a plain 1-5 word label, a topic, never a "
                            "side or a ranking). For each group write 1-4 short plain sentences for "
                            "readers new to the subject, citing the group's items as [1], [2] … by their "
                            "position in the group's `items` list; cite every item. Use only what the "
                            "items' title and text say; no numbers they do not state, no links, no "
                            "markup, no verdicts on quality, no characterisation of people. Output "
                            "{date, groups: [{label, text, items: [key, ...]}]}."}


def validate(rec, items):
    """Errors for a summary record against the day's pool {key: item}."""
    errs, used = [], []
    groups = rec.get("groups")
    if not isinstance(groups, list) or not 1 <= len(groups) <= MAX_GROUPS:
        return [f"groups: 1-{MAX_GROUPS} required"]
    for i, g in enumerate(groups, 1):
        label, text, keys = g.get("label") or "", g.get("text") or "", g.get("items") or []
        where = f"group {i} ({label or 'no label'})"
        if not label or len(label.split()) > MAX_LABEL_WORDS or MARKUP.search(label) or "[" in label:
            errs.append(f"{where}: label must be 1-{MAX_LABEL_WORDS} plain words")
        if RANKING_WORDS.search(label) or RANKING_WORDS.search(text):
            errs.append(f"{where}: ranking or hype word ({(RANKING_WORDS.search(label + ' ' + text)).group(0)})")
        if not keys:
            errs.append(f"{where}: no items")
            continue
        unknown = [k for k in keys if k not in items]
        if unknown:
            errs.append(f"{where}: not in the day's pool: {unknown}")
        used += keys
        if MARKUP.search(text) or re.search(r"\[(?!\d+\])", text):
            errs.append(f"{where}: plain text only (citations as [n])")
        plain = MARKER.sub("", text)
        sentences = [s for s in re.split(r"(?<=[.!?])\s+", plain.strip()) if s]
        if not plain.strip() or len(sentences) > MAX_SENTENCES or len(plain) > MAX_TEXT:
            errs.append(f"{where}: 1-{MAX_SENTENCES} sentences, at most {MAX_TEXT} characters")
        cited = [int(n) for n in MARKER.findall(text)]
        bad = sorted({n for n in cited if not 1 <= n <= len(keys)})
        if bad:
            errs.append(f"{where}: citations out of range: {bad}")
        missing = [keys[n - 1] for n in range(1, len(keys) + 1) if n not in cited]
        if missing:
            errs.append(f"{where}: items never cited: {missing}")
        # every number must be stated by an item the same sentence cites
        for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z\[])", text.strip()):
            refs = [keys[int(n) - 1] for n in MARKER.findall(sent) if 1 <= int(n) <= len(keys)]
            source = " ".join(item_text(items[k]) for k in refs if k in items).replace(",", "")
            for num in NUMBER.findall(MARKER.sub("", sent)):
                num = num.rstrip(".,").replace(",", "")
                if num and not re.search(rf"(?<![\d.]){re.escape(num)}(?![\d])", source):
                    errs.append(f"{where}: {num!r} is not stated by the items this sentence cites")
    dup = sorted({k for k in used if used.count(k) > 1})
    if dup:
        errs.append(f"items in more than one group: {dup}")
    left = [k for k in items if k not in used]
    if left:
        errs.append(f"pool items in no group: {left}")
    return errs


def merge(path):
    rec = json.loads(Path(path).read_text())
    day = rec.get("date") or datetime.now(timezone.utc).date().isoformat()
    papers = build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl")
    news = build.load_jsonl(ROOT / "news" / "data" / "articles.jsonl")
    pub, pub_news, ctx = today.context(papers, news)
    ps, ns, left = pool(day, pub, pub_news, ctx, load_summaries())
    items = {it["key"]: it for it in ps + ns}
    errs = validate(rec, items)
    if errs:
        sys.exit("daily_summary: rejected\n  " + "\n  ".join(errs))
    out = {"date": day,
           "groups": [{"label": g["label"].strip(), "text": " ".join(g["text"].split()),
                       "items": list(g["items"])} for g in rec["groups"]],
           "counts": {"papers": len(ps), "news": len(ns), "left_out": left},
           "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    datastore.append_jsonl(STORE, [out])
    print(json.dumps({"date": day, "groups": len(out["groups"]), "items": len(items)}))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pending", action="store_true", help="the day's pool (JSON)")
    ap.add_argument("--merge", metavar="JSON", help="validate and store a summary")
    ap.add_argument("--ls", action="store_true")
    ap.add_argument("--day", default=datetime.now(timezone.utc).date().isoformat())
    args = ap.parse_args()
    if args.merge:
        return merge(args.merge)
    if args.ls:
        for d, r in sorted(load_summaries().items()):
            print(f'{d}  {len(r.get("groups") or [])} groups  '
                  f'{sum(len(g.get("items") or []) for g in r.get("groups") or [])} items  '
                  + " · ".join(g.get("label", "") for g in r.get("groups") or []))
        return
    rec = pending(args.day)
    if args.day in load_summaries() or not rec["items"]:
        rec = {"date": args.day, "items": [], "note": "already summarised" if args.day in load_summaries()
               else "nothing new published"}
    print(json.dumps(rec, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
