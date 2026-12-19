#!/usr/bin/env python3
"""Newsletters as a source (Bob, 2026-11-01).

The project subscribes to newsletters at sources@aifaultline.com (a Resend
inbox). convex/sources.ts reads every email that arrives there, keeps the
links the editor recommends (unsubscribe/share/social furniture dropped,
click trackers followed to their targets) and appends one row per email to
the store `research/data/inbox_mails.jsonl`. This script is the daily run's
side of it, in the usual pending / merge pattern:

  python3 research/scripts/inbox.py --pending [--limit 60]
      links nobody has judged yet, newest email first, with the newsletter,
      subject, anchor text and the email's text for context; links already
      in the paper or news store or on a reference list are left out (and
      recorded as `known`). Confirmation emails still waiting are listed too.

  # → for each link decide {url, verdict, reason} with verdict
  #   paper  a paper or report that bears on one of the five debate questions;
  #          add ref: {title, first_author?, authors?, year?, date?, venue_hint?,
  #          doi?, arxiv?, abstract? (the source's own words)}
  #   news   a news article, essay or post on one of the five questions; add
  #          news: {title, date?, outlet?, description? (the source's own words)}
  #   skip   anything else (products, events, jobs, CS methods, off-topic)

  python3 research/scripts/inbox.py --merge <triage.json>   # scratch input
      validates and appends every verdict to `research/data/inbox_triage.jsonl`
      (append-only, latest per link wins), adds papers to the `newsletters`
      reference list, and appends news items to the news store. Then:
  python3 research/scripts/fetch_references.py newsletters

Nothing here publishes. Papers carry `found_via: "newsletters"` (a screened
list, fetch_references.py: SCREENED_LISTS) and news items the same tag, so
both scope screens (Claude and Jev) decide, like any collector find.

  python3 research/scripts/inbox.py --ls     # emails received, links, judged
"""
import argparse
import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import store as datastore  # noqa: E402
import references  # noqa: E402

MAILS = ROOT / "research" / "data" / "inbox_mails.jsonl"
TRIAGE = ROOT / "research" / "data" / "inbox_triage.jsonl"
PAPERS = ROOT / "research" / "data" / "papers.jsonl"
NEWS = ROOT / "news" / "data" / "articles.jsonl"
LIST = "newsletters"
VERDICTS = {"paper", "news", "skip", "known"}


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lookup = _module("lookup_mod", ROOT / "scripts" / "lookup.py")


def mails():
    out = {}
    for r in datastore.read_jsonl(MAILS):
        out[r["mail_id"]] = r
    return sorted(out.values(), key=lambda r: r.get("received", ""), reverse=True)


def triaged():
    """Latest verdict per normalised link."""
    out = {}
    for r in datastore.read_jsonl(TRIAGE):
        out[r["link"]] = r
    return out


def known_links():
    links = set()
    for path in (PAPERS, NEWS):
        for r in datastore.read_jsonl(path):
            links |= lookup.record_links(r)
    for r in references.load():
        links |= lookup.record_links(r)
    return links


def pending(limit):
    done = triaged()
    known = known_links()
    out, auto = [], []
    seen = set()
    waiting = []
    for m in mails():
        if m.get("kind") == "confirmation":
            if not m.get("confirmed"):
                waiting.append({"newsletter": m["newsletter"], "from": m["from"], "subject": m["subject"],
                                "received": m["received"], "confirm_links": m.get("confirm_links", [])})
            continue
        for l in m.get("links", []):
            n = lookup.norm_link(l["url"])
            if not n or n in done or n in seen:
                continue
            seen.add(n)
            if n in known:
                auto.append({"link": n, "url": l["url"], "verdict": "known",
                             "reason": "already in the paper or news store or on a reference list",
                             "newsletter": m["newsletter"], "mail_id": m["mail_id"],
                             "triaged": date.today().isoformat()})
                continue
            out.append({"url": l["url"], "text": l.get("text", ""), "newsletter": m["newsletter"],
                        "subject": m["subject"], "received": m["received"], "mail_id": m["mail_id"]})
    if auto:
        datastore.append_jsonl(TRIAGE, auto)
    batch = out[:limit]
    context = {m["mail_id"]: m.get("text", "") for m in mails() if m["mail_id"] in {x["mail_id"] for x in batch}}
    return {"links": batch, "remaining": max(0, len(out) - limit), "already_known": len(auto),
            "mail_text": context, "confirmations_waiting": waiting}


def validate(t):
    errs = []
    if not isinstance(t.get("url"), str) or not lookup.norm_link(t["url"]):
        errs.append("url is required")
    if t.get("verdict") not in VERDICTS - {"known"}:
        errs.append(f"verdict {t.get('verdict')!r} (one of paper, news, skip)")
    if not isinstance(t.get("reason"), str) or len(t["reason"].strip()) < 3:
        errs.append("reason is required")
    if t.get("verdict") == "paper":
        ref = t.get("ref")
        if not isinstance(ref, dict):
            errs.append("a paper needs ref: {title, ...}")
        else:
            errs += references.validate({**ref, "url": t["url"]})
    if t.get("verdict") == "news":
        n = t.get("news")
        if not isinstance(n, dict) or not isinstance(n.get("title"), str) or len(n["title"]) < 3:
            errs.append("a news item needs news: {title, ...}")
    return [f"{(t.get('url') or '?')[:70]}: {e}" for e in errs]


def merge(items):
    errs = [e for t in items for e in validate(t)]
    if errs:
        raise SystemExit("rejected:\n  " + "\n  ".join(errs))
    by_url = {}
    for m in mails():
        for l in m.get("links", []):
            by_url.setdefault(lookup.norm_link(l["url"]), m)
    today = date.today().isoformat()
    rows, refs, news = [], [], []
    for t in items:
        link = lookup.norm_link(t["url"])
        m = by_url.get(link) or {}
        newsletter = t.get("newsletter") or m.get("newsletter") or "newsletter"
        rows.append({"link": link, "url": t["url"], "verdict": t["verdict"], "reason": t["reason"].strip(),
                     "newsletter": newsletter, "mail_id": m.get("mail_id"), "triaged": today})
        if t["verdict"] == "paper":
            refs.append({**t["ref"], "url": t["ref"].get("url") or t["url"], "found_in": newsletter})
        elif t["verdict"] == "news":
            news.append((t, newsletter, m))
    n_refs = references.add(LIST, refs) if refs else 0
    n_news = add_news(news, today) if news else 0
    datastore.append_jsonl(TRIAGE, rows)
    print(f"{len(rows)} verdicts recorded; {n_refs} reference rows added to {LIST!r}; {n_news} news items added")
    if n_refs:
        print(f"next: python3 research/scripts/fetch_references.py {LIST}")


def add_news(items, today, source="newsletter", found_via=LIST):
    """Append news items in the news collector's shape; the news model and both
    scope screens then decide whether they publish. Also used by x_source.py
    (source "x", found_via "x_accounts")."""
    nc = _module("news_collect", ROOT / "news" / "scripts" / "collect.py")
    store, titles = nc.load_store()
    rows = []
    for t, newsletter, m in items:
        n = t["news"]
        key = nc.url_key(t["url"])
        if key in store or nc.title_key(n["title"]) in titles:
            continue
        rec = {
            "source": source,
            "source_id": newsletter,
            "title": nc.clean_text(n["title"], 300),
            "url": t["url"],
            "outlet": (n.get("outlet") or nc.outlet_from_url(t["url"])).lower(),
            "description": nc.clean_text(n.get("description") or ""),
            "date": nc.parse_date(n.get("date") or (m.get("received") or "")[:10], today),
            "found_via": found_via,
            "found_in": newsletter,
        }
        # the session judged it on a debate question, so the keyword gate does
        # not drop it; topic, region and score are computed the usual way
        enriched = nc.score_and_enrich(dict(rec), "us", today)
        if enriched is None:
            text = f" {rec['title'].lower()} {(rec['description'] or '').lower()} "
            enriched = {**rec, "topic": nc.classify_topic(text),
                        "region": nc.classify_region(text, rec["outlet"], "us"), "score": 0}
        enriched.update(key=key, collected=today, summary=None)
        store[key] = enriched
        titles.add(nc.title_key(n["title"]))
        rows.append(enriched)
    datastore.append_jsonl(NEWS, rows)
    return len(rows)


def ls():
    done = triaged()
    for m in mails():
        judged = sum(1 for l in m.get("links", []) if lookup.norm_link(l["url"]) in done)
        print(f"{m['received'][:16]}  {m.get('kind', 'issue'):12} {len(m.get('links', [])):3} links, "
              f"{judged:3} judged  {m['newsletter'][:28]:28} {m['subject'][:60]}")
    counts = {}
    for r in done.values():
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    print("verdicts:", ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none yet")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pending", action="store_true")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--merge", metavar="TRIAGE_JSON")
    ap.add_argument("--ls", action="store_true")
    a = ap.parse_args()
    if a.pending:
        print(json.dumps(pending(a.limit), ensure_ascii=False, indent=1))
    elif a.merge:
        spec = json.loads(Path(a.merge).read_text(encoding="utf-8"))
        merge(spec if isinstance(spec, list) else spec["links"])
    elif a.ls:
        ls()
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
