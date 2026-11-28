#!/usr/bin/env python3
"""Draft today's posts for X from the daily edition and mail them to the owner.

Stdlib only. Bob, 2026-11-28: "add my twitter account so i can start posting
on twitter most interesting research", then chose the email option: nothing
is posted for him. Each day, once today's edition (/today/) is stored, this
drafts up to two posts from it:

  1. lead     the edition's lead paper: its debate question, the first
              sentence of its summary, and a link to its page on the guide;
  2. counter  the paper on the same question whose finding points the other
              way ("Same question, a different answer"), when the edition
              has one.

The drafts go to Convex (POST /x/drafts), which mails them to
NEWSLETTER_OWNER_EMAIL once per day, each with a "Post on X" button: an X
intent link that opens X, signed in as whoever is signed in there, with the
text filled in. The owner reads it, may edit it, and presses Post. No X API,
no keys; nothing is ever posted without that press. Only published items are
drafted, from their own title and summary; no score or decision appears.

  python3 scripts/x_posts.py               # draft today's posts -> Convex (mails once a day)
  python3 scripts/x_posts.py --dry-run     # print the drafts, send nothing
  python3 scripts/x_posts.py --day 2026-11-27 --dry-run
"""
import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "site"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "content" / "scripts"))
import build  # noqa: E402
import debate  # noqa: E402
import today  # noqa: E402

LIMIT = 280      # characters in a post
LINK_LEN = 23    # X counts every link as 23 characters (t.co)


def site_url():
    return (os.environ.get("SITE_URL") or "https://aifaultline.com").rstrip("/")


def clip(text, n):
    text = " ".join(str(text or "").split())
    if len(text) <= n:
        return text
    return text[: n - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def sentences(p):
    """The paper's summary (AI-written, published on its page) as sentences,
    else its title."""
    text = " ".join(str(p.get("summary") or "").split())
    parts = [m.strip() for m in re.findall(r".+?[.!?](?=\s|$)|.+$", text) if m.strip()]
    return parts or [" ".join(str(p.get("title") or "").split())]


def x_length(text):
    """Length as X counts it: every URL is 23 characters."""
    return len(re.sub(r"https?://\S+", "x" * LINK_LEN, text))


def compose(head, parts, url):
    """'head\n\nbody\n\nurl': as many whole summary sentences as fit (the
    first one setting up the study, the next usually giving the finding),
    the first clipped only when even it is too long."""
    room = LIMIT - x_length(f"{head}\n\n\n\n{url}")
    body = clip(parts[0], room)
    for s in parts[1:]:
        if len(body) + 1 + len(s) > room:
            break
        body += " " + s
    return f"{head}\n\n{body}\n\n{url}"


def drafts_for(edition, papers, stances, questions):
    """[{slot, key, text, url}] for one stored edition."""
    by_key = {p["key"]: p for p in papers}
    slugs = build.paper_slugs(papers)  # from the full store, like the site
    lead = by_key.get(edition.get("lead") or "")
    if not lead:
        return []
    qs = questions.get(("paper", lead["key"]), [])
    q, _ = today.side_on(stances, lead["key"], qs)
    q = q or (qs[0] if qs else None)
    ask = debate.QUESTIONS.get(q, "")
    out = []

    def add(slot, p, head):
        url = f"{site_url()}/research/p/{slugs[p['key']]}/"
        out.append({"slot": slot, "key": p["key"], "title": p.get("title") or "",
                    "text": compose(head, sentences(p), url), "url": url})

    add("lead", lead, f"{ask} New research:" if ask else "New research:")
    counter = by_key.get(edition.get("counter") or "")
    if counter:
        add("counter", counter, "Same question, a different answer:")
    return out


def post(path, body):
    base = (os.environ.get("CONVEX_SITE_URL") or "").rstrip("/")
    secret = os.environ.get("SYNC_SECRET") or ""
    if not base or not secret:
        sys.exit("x_posts: CONVEX_SITE_URL and SYNC_SECRET are needed (or use --dry-run)")
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {secret}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--day", default=datetime.now(timezone.utc).date().isoformat())
    ap.add_argument("--dry-run", action="store_true", help="print the drafts, send nothing")
    args = ap.parse_args()
    edition = next((e for e in today.load_editions() if e.get("date") == args.day), None)
    if not edition:
        print(json.dumps({"date": args.day, "skipped": "no edition stored for this day"}))
        return
    papers = build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl")
    stances = build.latest_by(build.load_optional_jsonl(
        ROOT / "research" / "data" / "paper_stances.jsonl"), "key")
    drafts = drafts_for(edition, papers, stances, build.item_questions())
    if not drafts:
        print(json.dumps({"date": args.day, "skipped": "the edition has no lead paper"}))
        return
    if args.dry_run:
        for d in drafts:
            print(f"--- {d['slot']} ({x_length(d['text'])}/{LIMIT})\n{d['text']}\n")
        return
    print(json.dumps(post("/x/drafts", {"date": args.day, "drafts": drafts})))


if __name__ == "__main__":
    main()
