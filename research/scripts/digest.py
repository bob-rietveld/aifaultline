#!/usr/bin/env python3
"""Generate the daily digest and the research database index.

Writes:
  research/digests/YYYY-MM-DD.md  — new papers collected that day, ranked,
                                    grouped by theme, with AI summaries when
                                    available
  research/README.md              — database index: totals, breakdowns,
                                    highlights, digest archive links

Only papers that pass the publish gate (assess.py: search → evaluate →
publish) are listed; the digest notes how many new papers were held back.

Usage:
  python3 research/scripts/digest.py                # digest for today
  python3 research/scripts/digest.py --date 2026-07-16
"""
import argparse
import json
from datetime import date
from pathlib import Path

from assess import published_keys
import store as datastore  # noqa: E402  (on sys.path via assess; the stores live in Convex)

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "research" / "data" / "papers.jsonl"
DIGESTS = ROOT / "research" / "digests"
INDEX = ROOT / "research" / "README.md"

THEME_ORDER = [
    "Productivity & Firms", "Labor & Work", "Growth & Macro",
    "Policy & Governance", "Inequality & Society", "Other",
]
MAX_PER_THEME = 8


def load():
    return datastore.read_jsonl(STORE)


def fmt_authors(rec):
    names = []
    seed = set(rec.get("seed_authors", []))
    for a in rec["authors"][:6]:
        n = a["name"]
        names.append(f"**{n}**" if n in seed else n)
    if len(rec["authors"]) > 6:
        names.append("et al.")
    return ", ".join(names)


def fmt_entry(rec, with_abstract=True):
    lines = [f"#### [{rec['title']}]({rec['url']})"]
    meta = [fmt_authors(rec)]
    if rec.get("venue"):
        meta.append(f"*{rec['venue']}*")
    if rec.get("date"):
        meta.append(rec["date"])
    if rec.get("seed_institutions"):
        meta.append("🏛 " + ", ".join(rec["seed_institutions"][:3]).title())
    lines.append(" · ".join(meta))
    if rec.get("summary"):
        lines.append(f"\n> {rec['summary']}")
    elif with_abstract and rec.get("abstract"):
        ab = rec["abstract"]
        lines.append(f"\n> {ab[:400]}{'…' if len(ab) > 400 else ''}")
    return "\n".join(lines)


def write_digest(recs, day, published):
    collected = [r for r in recs if r.get("collected") == day]
    todays = [r for r in collected if r["key"] in published]
    held = len(collected) - len(todays)
    todays.sort(key=lambda r: -r["score"])
    path = DIGESTS / f"{day}.md"

    out = [f"# AI & Economy research digest — {day}", ""]
    if not todays:
        out += ["No new papers collected today." if not held else
                f"No new papers passed the evaluation today ({held} held back).", ""]
        datastore.write_text(path, "\n".join(out))
        return path, 0

    n_seed = sum(1 for r in todays if r["seed_authors"])
    out += [
        f"**{len(todays)} new papers** on AI × economy / productivity / policy"
        + (f", including **{n_seed}** by tracked authors (signatories + curated)" if n_seed else "")
        + "."
        + (f" {held} more were held back by the evaluation." if held else ""),
        "",
    ]

    highlights = [r for r in todays if r["seed_authors"]][:5]
    if highlights:
        out += ["## ⭐ From tracked authors", ""]
        for r in highlights:
            out += [fmt_entry(r), ""]

    shown = {r["key"] for r in highlights}
    for theme in THEME_ORDER:
        group = [r for r in todays if r["theme"] == theme and r["key"] not in shown][
            :MAX_PER_THEME
        ]
        if not group:
            continue
        out += [f"## {theme}", ""]
        for r in group:
            out += [fmt_entry(r), ""]
        rest = len([r for r in todays if r["theme"] == theme]) - len(group)
        if rest > 0:
            out += [f"*…and {rest} more in the [database](../data/papers.jsonl).*", ""]

    datastore.write_text(path, "\n".join(out))
    return path, len(todays)


def write_index(recs):
    by_theme, by_source = {}, {}
    for r in recs:
        by_theme[r["theme"]] = by_theme.get(r["theme"], 0) + 1
        by_source[r["source"]] = by_source.get(r["source"], 0) + 1
    seed_papers = sorted(
        [r for r in recs if r["seed_authors"]],
        key=lambda r: -(r.get("score", 0)),
    )
    digests = [Path(n) for n in sorted(datastore.listdir(DIGESTS), reverse=True)
               if n.endswith(".md")]

    out = [
        "# AI & Economy research database",
        "",
        "Daily-updated collection of academic papers on the impact of AI on the",
        "**economy, productivity, and policy**, seeded from the universities and",
        "researchers who signed [wemustactnow.ai](https://wemustactnow.ai)",
        "(see [`seeds.json`](seeds.json)).",
        "",
        f"**{len(recs)} papers** · sources: "
        + ", ".join(f"{k} ({v})" for k, v in sorted(by_source.items()))
        + f" · {sum(1 for r in recs if r['seed_authors'])} by tracked authors",
        "",
        "| Theme | Papers |",
        "|---|---|",
    ]
    for t in THEME_ORDER:
        if by_theme.get(t):
            out.append(f"| {t} | {by_theme[t]} |")
    out += [
        "",
        "## Recent digests",
        "",
    ]
    for p in digests[:14]:
        out.append(f"- [{p.stem}](digests/{p.name})")
    out += [
        "",
        "## Top papers by tracked authors",
        "",
    ]
    for r in seed_papers[:10]:
        out += [fmt_entry(r, with_abstract=False), ""]
    out += [
        "## How it works",
        "",
        "See [PLAN.md](PLAN.md). Pipeline: `scripts/collect.py` pulls from",
        "OpenAlex, arXiv, and NBER daily; an AI agent summarizes the top new",
        "papers; `scripts/digest.py` writes the daily digest and this index.",
        "The database lives in [`data/papers.jsonl`](data/papers.jsonl)",
        "(append-only, deduped by DOI/title).",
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
    print(f"Wrote {path.relative_to(ROOT)} ({n} papers) and {INDEX.relative_to(ROOT)} to the store")


if __name__ == "__main__":
    main()
