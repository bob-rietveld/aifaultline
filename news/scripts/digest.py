#!/usr/bin/env python3
"""Generate the daily news digest and the news database index.

Writes:
  news/digests/YYYY-MM-DD.md  — new articles collected that day, ranked,
                                grouped by topic, with AI summaries when
                                available and the US/EU balance visible
  news/README.md              — database index: totals, breakdowns,
                                digest archive links

Only articles that pass the publish gate (assess.py: search → evaluate →
publish) are listed; the digest notes how many new articles were held back.

Usage:
  python3 news/scripts/digest.py                # digest for today
  python3 news/scripts/digest.py --date 2026-07-16
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

from assess import published_keys

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "news" / "data" / "articles.jsonl"
DIGESTS = ROOT / "news" / "digests"
INDEX = ROOT / "news" / "README.md"
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)

TOPIC_ORDER = [
    "Jobs & Labor", "Policy & Regulation", "Economy & Growth",
    "Business & Industry", "Inequality & Society", "Other",
]
REGION_LABEL = {"us": "US", "eu": "EU", "global": "Global"}
MAX_PER_TOPIC = 6


def load():
    return datastore.read_jsonl(STORE)


def fmt_entry(rec):
    lines = [f"#### [{rec['title']}]({rec['url']})"]
    meta = [f"**[{REGION_LABEL[rec['region']]}]**", rec.get("show") or rec["outlet"]]
    if rec.get("kind") == "podcast":
        meta.insert(0, "🎙 podcast")
    if rec.get("date"):
        meta.append(rec["date"])
    lines.append(" · ".join(meta))
    if rec.get("summary"):
        lines.append(f"\n> {rec['summary']}")
    elif rec.get("description"):
        d = rec["description"]
        lines.append(f"\n> {d[:300]}{'…' if len(d) > 300 else ''}")
    return "\n".join(lines)


def region_counts(recs):
    counts = {r: 0 for r in ("us", "eu", "global")}
    for r in recs:
        counts[r["region"]] += 1
    return counts


def write_digest(recs, day, published):
    collected = [r for r in recs if r.get("collected") == day]
    todays = [r for r in collected if r["key"] in published]
    held = len(collected) - len(todays)
    todays.sort(key=lambda r: -r["score"])
    path = DIGESTS / f"{day}.md"

    out = [f"# AI economy & society news digest — {day}", ""]
    if not todays:
        out += ["No new articles collected today." if not held else
                f"No new articles passed the evaluation today ({held} held back).", ""]
        datastore.write_text(path, "\n".join(out))
        return path, 0

    rc = region_counts(todays)
    out += [
        f"**{len(todays)} new articles** — "
        f"{rc['us']} US · {rc['eu']} EU · {rc['global']} global."
        + (f" {held} more were held back by the evaluation." if held else ""),
        "",
    ]

    for topic in TOPIC_ORDER:
        group = [r for r in todays if r["topic"] == topic][:MAX_PER_TOPIC]
        if not group:
            continue
        out += [f"## {topic}", ""]
        for r in group:
            out += [fmt_entry(r), ""]
        rest = len([r for r in todays if r["topic"] == topic]) - len(group)
        if rest > 0:
            out += [f"*…and {rest} more in the [database](../data/articles.jsonl).*", ""]

    datastore.write_text(path, "\n".join(out))
    return path, len(todays)


def write_index(recs):
    by_topic, by_source = {}, {}
    for r in recs:
        by_topic[r["topic"]] = by_topic.get(r["topic"], 0) + 1
        by_source[r["source"]] = by_source.get(r["source"], 0) + 1
    rc = region_counts(recs)
    digests = [Path(n) for n in sorted(datastore.listdir(DIGESTS), reverse=True)
               if n.endswith(".md")]

    out = [
        "# AI economy & society news database",
        "",
        "Daily-updated collection of US and EU news coverage of AI's impact on",
        "**jobs, the economy, and regulation**, complementing the academic",
        "[research database](../research/README.md) around",
        "[wemustactnow.ai](https://wemustactnow.ai).",
        "",
        f"**{len(recs)} articles** · sources: "
        + ", ".join(f"{k} ({v})" for k, v in sorted(by_source.items()))
        + f" · regions: {rc['us']} US / {rc['eu']} EU / {rc['global']} global",
        "",
        "| Topic | Articles |",
        "|---|---|",
    ]
    for t in TOPIC_ORDER:
        if by_topic.get(t):
            out.append(f"| {t} | {by_topic[t]} |")
    out += ["", "## Recent digests", ""]
    for p in digests[:14]:
        out.append(f"- [{p.stem}](digests/{p.name})")
    out += [
        "",
        "## How it works",
        "",
        "See [PLAN.md](PLAN.md). Pipeline: `scripts/collect.py` pulls from the",
        "Firecrawl news search API (US + EU geo-targeted queries) and a set of",
        "keyless RSS feeds daily; an AI agent summarizes the top new articles;",
        "`scripts/digest.py` writes the daily digest and this index. The",
        "database lives in [`data/articles.jsonl`](data/articles.jsonl)",
        "(append-only, deduped by URL and title).",
        "",
    ]
    datastore.write_text(INDEX, "\n".join(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=date.today().isoformat())
    args = ap.parse_args()
    recs = load()
    path, n = write_digest(recs, args.date, published_keys(recs))
    write_index(recs)
    print(f"Wrote {path.relative_to(ROOT)} ({n} articles) and {INDEX.relative_to(ROOT)} to the store")


if __name__ == "__main__":
    main()
