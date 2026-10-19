#!/usr/bin/env python3
"""Assemble the week's newsletter issue and store it in Convex as a draft.

Stdlib only. An issue is built from the same publish set as the site: papers
and news that passed the publish gates and were collected this ISO week, plus
positions coded this week (always with their denominator). If the week's
briefing (briefing/briefings/YYYY-Www.md) has a merged lede, it opens the
issue, labeled AI-written. Scores never appear.

  python3 scripts/newsletter_issue.py                 # this week → Convex draft
  python3 scripts/newsletter_issue.py --week 2026-W43
  python3 scripts/newsletter_issue.py --out DIR       # write issue.html/.txt, send nothing

Drafts are overwritten until the issue is sent. Sending is a separate,
deliberate step: POST /newsletter/issues/send {"week": ...} with SYNC_SECRET
(see convex/README.md). Every email gets the subscriber's own unsubscribe
link in place of {{unsubscribe_url}}.
"""
import argparse
import html
import json
import os
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "site"))
import build  # noqa: E402

MAX_PAPERS = 8
MAX_NEWS = 8
LEDE_RX = re.compile(r"<!-- lede:start -->\s*(.*?)\s*<!-- lede:end -->", re.S)
esc = html.escape


def iso_week(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def in_week(day, week):
    try:
        return iso_week(date.fromisoformat(str(day)[:10])) == week
    except ValueError:
        return False


def site_url():
    return (os.environ.get("SITE_URL") or "https://bob-rietveld.github.io/wemustactnow").rstrip("/")


def absolute_links(fragment, base):
    """Briefing markdown links site-relative; email needs absolute URLs."""
    def fix(m):
        href = m.group(1)
        if re.match(r"^(https?:|mailto:|#)", href):
            return m.group(0)
        return f'href="{base}/{href.lstrip("./")}"'
    return re.sub(r'href="([^"]+)"', fix, fragment)


def assemble(week):
    base = site_url()
    papers = build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl")
    slugs = build.paper_slugs(papers)
    published = build.assess.published_keys(papers)
    new_papers = [p for p in papers if p.get("key") in published and in_week(p.get("collected"), week)]
    new_papers.sort(key=lambda p: (bool(p.get("summary")), p.get("date") or ""), reverse=True)

    news_path = ROOT / "news" / "data" / "articles.jsonl"
    news = build.load_jsonl(news_path) if news_path.exists() else []
    news_pub = build.news_assess.published_keys(news)
    new_news = [a for a in news if a.get("key") in news_pub and in_week(a.get("collected"), week)]
    new_news.sort(key=lambda a: a.get("date") or "", reverse=True)

    stances = build.load_optional_jsonl(ROOT / "network" / "data" / "stances.jsonl")
    week_stances = [s for s in stances if s.get("stance") in build.STANCE_ORDER
                    and in_week(s.get("classified"), week)]
    graph_path = ROOT / "network" / "graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8")) if graph_path.exists() else {}
    n_nodes = graph.get("stats", {}).get("nodes", len(graph.get("nodes", [])))

    lede_md = None
    bf = ROOT / "briefing" / "briefings" / f"{week}.md"
    if bf.exists():
        m = LEDE_RX.search(bf.read_text(encoding="utf-8"))
        if m and "lede: pending" not in m.group(1):
            lede_md = m.group(1)

    h, t = [], []
    title = f"AI & the Economy: the week of {week}"
    h.append(f'<h1 style="font-size:22px;margin:0 0 4px">{esc(title)}</h1>'
             f'<p style="color:#5b5b57;margin:0 0 20px">A weekly briefing from the '
             f'<a href="{base}/">AI &amp; the Economy field guide</a>.</p>')
    t += [title, "=" * len(title), f"A weekly briefing from the AI & the Economy field guide: {base}/", ""]

    if lede_md:
        h.append('<p style="color:#5b5b57;font-size:13px;margin:0">This overview is AI-written. '
                 f'<a href="{base}/about/">How we label AI content</a></p>')
        h.append(absolute_links(build.md_to_html(lede_md), base))
        t += ["(This overview is AI-written.)", "", lede_md, ""]

    if new_papers:
        h.append(f'<h2 style="font-size:18px;margin:24px 0 8px">New research ({len(new_papers)})</h2><ul>')
        t += [f"New research ({len(new_papers)})", "-" * 20]
        for p in new_papers[:MAX_PAPERS]:
            url = f"{base}/research/p/{slugs[p['key']]}/"
            year = build.paper_year(p.get("date"))
            meta = " · ".join(x for x in (p.get("venue"), str(year) if year else "") if x)
            summ = p.get("summary") or ""
            h.append(f'<li style="margin-bottom:10px"><a href="{esc(url)}">{esc(p.get("title") or "")}</a>'
                     + (f'<br><span style="color:#5b5b57;font-size:13px">{esc(meta)}</span>' if meta else "")
                     + (f'<br>{esc(summ)}' if summ else "") + "</li>")
            t += [f"* {p.get('title')}" + (f" ({meta})" if meta else ""), f"  {url}"]
            if summ:
                t.append(f"  {summ}")
        h.append("</ul>")
        if len(new_papers) > MAX_PAPERS:
            h.append(f'<p><a href="{base}/research/">All {len(new_papers)} new papers</a></p>')
            t.append(f"All new papers: {base}/research/")
        t.append("")

    if new_news:
        h.append(f'<h2 style="font-size:18px;margin:24px 0 8px">In the news ({len(new_news)})</h2><ul>')
        t += [f"In the news ({len(new_news)})", "-" * 20]
        for a in new_news[:MAX_NEWS]:
            label = "Podcast · " if a.get("kind") == "podcast" else ""
            src = a.get("show") or a.get("outlet") or ""
            h.append(f'<li style="margin-bottom:10px"><a href="{esc(a.get("url") or "")}">{esc(a.get("title") or "")}</a>'
                     f'<br><span style="color:#5b5b57;font-size:13px">{esc(label + src)}</span>'
                     + (f'<br>{esc(a["summary"])}' if a.get("summary") else "") + "</li>")
            t += [f"* {label}{a.get('title')} ({src})", f"  {a.get('url')}"]
        h.append("</ul>")
        if len(new_news) > MAX_NEWS:
            h.append(f'<p><a href="{base}/news/">All {len(new_news)} new items</a></p>')
        t.append("")

    if week_stances:
        authors = len({s.get("author_id") for s in week_stances})
        by_claim = {}
        for s in week_stances:
            by_claim[s["claim"]] = by_claim.get(s["claim"], 0) + 1
        parts = ", ".join(f"{n} on {c}" for c, n in sorted(by_claim.items()))
        line = (f"{len(week_stances)} documented positions were coded this week for {authors} "
                f"researchers ({parts}), out of {n_nodes} researchers in the network.")
        h.append('<h2 style="font-size:18px;margin:24px 0 8px">The debate</h2>'
                 f'<p>{esc(line)} <a href="{base}/debate/">See where the debate stands</a>.</p>')
        t += ["The debate", "-" * 20, line, f"{base}/debate/", ""]

    if not (new_papers or new_news or week_stances):
        return None
    h.append('<hr style="border:none;border-top:1px solid #e1e0d9;margin:28px 0 12px">'
             '<p style="color:#5b5b57;font-size:13px">Summaries are AI-written and evidence-cited; '
             f'see <a href="{base}/about/">about &amp; methods</a>. '
             'You get this because you subscribed on the site. '
             '<a href="{{unsubscribe_url}}">Unsubscribe</a> in one click.</p>')
    t += ["--", "Summaries are AI-written and evidence-cited; see " + base + "/about/",
          "Unsubscribe in one click: {{unsubscribe_url}}"]

    body = ('<!doctype html><html><body style="margin:0;padding:24px 16px;background:#fbfaf7">'
            '<div style="max-width:600px;margin:0 auto;font:16px/1.55 -apple-system,Segoe UI,'
            'Helvetica,Arial,sans-serif;color:#0b0b0b">' + "\n".join(h) + "</div></body></html>")
    return {"week": week, "subject": title, "html": body, "text": "\n".join(t) + "\n"}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--week", default=iso_week(date.today()))
    ap.add_argument("--out", metavar="DIR")
    args = ap.parse_args()
    issue = assemble(args.week)
    if issue is None:
        print(json.dumps({"week": args.week, "skipped": "nothing new this week"}))
        return
    if args.out:
        d = Path(args.out)
        d.mkdir(parents=True, exist_ok=True)
        (d / "issue.html").write_text(issue["html"], encoding="utf-8")
        (d / "issue.txt").write_text(issue["text"], encoding="utf-8")
        print(json.dumps({"week": args.week, "written": str(d)}))
        return
    base = os.environ.get("CONVEX_SITE_URL", "").strip().rstrip("/")
    secret = os.environ.get("SYNC_SECRET", "").strip()
    if not base or not secret:
        sys.exit("newsletter_issue: set CONVEX_SITE_URL and SYNC_SECRET (or use --out)")
    req = urllib.request.Request(base + "/newsletter/issues", data=json.dumps(issue).encode(),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {secret}"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        print(json.dumps({"week": args.week, **json.loads(r.read())}))


if __name__ == "__main__":
    main()
