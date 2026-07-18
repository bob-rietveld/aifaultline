#!/usr/bin/env python3
"""Merge the AI-written lede into a weekly briefing file.

Input: one JSON file
  {"week": "2026-W29",
   "lede_md": "...",                       # <= 320 words, markdown subset
   "picks": [{"kind": "paper"|"news", "ref": <store key>, "why": "..."}]}
with at most 3 picks; every pick ref must exist in the corresponding store
(research/data/papers.jsonl or news/data/articles.jsonl).

Replaces the `<!-- lede: pending -->` marker in
briefing/briefings/<week>.md with the lede plus a "**Worth your time:**"
list, wrapped in `<!-- lede:start -->` / `<!-- lede:end -->` markers.
Re-merging replaces the existing lede block.

NOTE: this in-place file update is the one exception to append-only —
briefing files are generated artifacts, like report/ (see briefing/PLAN.md).
The underlying stores are never touched here.

Usage: python3 briefing/scripts/merge_briefing.py lede.json
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BRIEFINGS = ROOT / "briefing" / "briefings"
PAPERS = ROOT / "research" / "data" / "papers.jsonl"
ARTICLES = ROOT / "news" / "data" / "articles.jsonl"

PENDING_MARKER = "<!-- lede: pending -->"
LEDE_START = "<!-- lede:start -->"
LEDE_END = "<!-- lede:end -->"

LEDE_MAX_WORDS = 320
MAX_PICKS = 3
PICK_KINDS = ["paper", "news"]


def load_store(path):
    recs = {}
    if path.exists():
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    recs[r["key"]] = r
    return recs


def check_markdown_subset(text, errors):
    """Allow paragraphs, bold/italic, links, lists, blockquotes only."""
    if "```" in text or "~~~" in text:
        errors.append("lede_md: code fences are not allowed")
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("|"):
            errors.append("lede_md: tables are not allowed")
            break
        if s.startswith("#"):
            errors.append("lede_md: headings are not allowed in the lede")
            break
        if s.startswith("<") and not s.startswith("<!--"):
            errors.append("lede_md: raw HTML is not allowed")
            break


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: merge_briefing.py lede.json")
    lede = json.loads(Path(sys.argv[1]).read_text())
    errors = []

    week = lede.get("week") or ""
    if not re.fullmatch(r"\d{4}-W\d{2}", week):
        errors.append(f"invalid week {week!r} (expected YYYY-Www)")
        path = None
    else:
        path = BRIEFINGS / f"{week}.md"
        if not path.exists():
            errors.append(f"{path.relative_to(ROOT)} does not exist — run "
                          f"build_briefing.py first")
            path = None

    text = path.read_text(encoding="utf-8") if path else ""
    has_pending = PENDING_MARKER in text
    has_block = LEDE_START in text and LEDE_END in text
    if path and not (has_pending or has_block):
        errors.append(f"{week}.md has no lede marker or lede block to replace")

    lede_md = (lede.get("lede_md") or "").strip()
    if not lede_md:
        errors.append("empty lede_md")
    n_words = len(lede_md.split())
    if n_words > LEDE_MAX_WORDS:
        errors.append(f"lede_md over {LEDE_MAX_WORDS} words ({n_words})")
    check_markdown_subset(lede_md, errors)

    papers = load_store(PAPERS)
    articles = load_store(ARTICLES)
    picks = lede.get("picks") or []
    if len(picks) > MAX_PICKS:
        errors.append(f"at most {MAX_PICKS} picks allowed ({len(picks)} given)")
    pick_lines = []
    for p in picks:
        kind = p.get("kind")
        if kind not in PICK_KINDS:
            errors.append(f"pick kind must be one of {PICK_KINDS}, "
                          f"got {kind!r}")
            continue
        store = papers if kind == "paper" else articles
        rec = store.get(p.get("ref"))
        if rec is None:
            errors.append(f"pick ref {p.get('ref')!r} not found in the "
                          f"{kind} store")
            continue
        why = (p.get("why") or "").strip()
        if not why:
            errors.append(f"pick {p['ref']}: empty why")
            continue
        check_markdown_subset(why, errors)
        title = rec["title"].strip()
        link = f"[{title}]({rec['url']})" if rec.get("url") else title
        pick_lines.append(f"- {link} — {why}")

    if errors:
        print(f"Rejected lede for {week or '?'}:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    block = LEDE_START + "\n" + lede_md
    if pick_lines:
        block += "\n\n**Worth your time:**\n" + "\n".join(pick_lines)
    block += "\n" + LEDE_END

    if has_pending:
        text = text.replace(PENDING_MARKER, block, 1)
    else:
        text = re.sub(re.escape(LEDE_START) + r"\n.*?" + re.escape(LEDE_END),
                      lambda _: block, text, count=1, flags=re.DOTALL)
    path.write_text(text, encoding="utf-8")
    print(f"Merged lede ({n_words} words, {len(pick_lines)} picks) → "
          f"{path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
