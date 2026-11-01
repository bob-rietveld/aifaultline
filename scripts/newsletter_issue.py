#!/usr/bin/env python3
"""Assemble the week's newsletter issue and store it in Convex as a draft.

Stdlib only. One issue per ISO week, built from the same publish set as the
site: of the papers and news items that passed the publish gates and were
collected that week, the five best papers, the five best news items, and the
five sources with the most new published items. "Best" uses the curation
models (paper decision tier, then validity + usefulness; news publish score),
with at most two papers from one source and one news item per outlet. The
scores pick the items; they never appear in the email.

  python3 scripts/newsletter_issue.py                 # this week -> Convex draft
  python3 scripts/newsletter_issue.py --week 2026-W44
  python3 scripts/newsletter_issue.py --out DIR       # write issue.html/.txt/.json, send nothing

Drafts are overwritten until the issue is sent (Render runs this after every
deploy of main, so the draft follows the daily run). Sending is a separate,
deliberate step: the owner approves the draft on the review page Convex mails
on Sunday evening, or POST /newsletter/issues/send {"week": ...} with
SYNC_SECRET (see convex/README.md). Every email gets the subscriber's own
unsubscribe link in place of {{unsubscribe_url}}.
"""
import argparse
import html
import json
import os
import sys
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "site"))
import build  # noqa: E402

PICKS = 5
MAX_PER_SOURCE = 2                      # papers from one source
DECISION_RANK = {"core": 0, "supporting": 1, "caution": 2, "background": 3}
# data deposits (replication packages, datasets) rank after papers
DATA_REPOS = {"mendeley data", "figshare", "dryad", "harvard dataverse", "icpsr", "openicpsr"}
esc = html.escape

# Email-safe copies of the site tokens (site/build.py: BASE_CSS)
INK, MUTED, RULE, ACCENT, BAND = "#061b31", "#50617a", "#e5edf5", "#533afd", "#f8fafd"
FONT = ("-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif")


def iso_week(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def in_week(day, week):
    try:
        return iso_week(date.fromisoformat(str(day)[:10])) == week
    except ValueError:
        return False


def week_range(week):
    y, w = week.split("-W")
    start = date.fromisocalendar(int(y), int(w), 1)
    end = date.fromisocalendar(int(y), int(w), 7)
    return start, end


def site_url():
    return (os.environ.get("SITE_URL") or "https://aifaultline.com").rstrip("/")


def clip(text, n=260):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


# ------------------------------------------------------------------ picks --

def pick_papers(week_papers, assessments, srcs):
    def rank(p):
        a = assessments[p["key"]]
        deposit = (srcs[("paper", p["key"])][0].casefold() in DATA_REPOS
                   or "replication package" in (p.get("summary") or p.get("title") or "").lower())
        return (deposit, DECISION_RANK.get(a["decision"], 4),
                -(a["validity"]["score"] + a["usefulness"]["score"]),
                not p.get("summary"), str(p.get("date") or ""))
    out, per_source = [], Counter()
    for p in sorted(week_papers, key=rank):
        src = srcs[("paper", p["key"])][0]
        if per_source[src] >= MAX_PER_SOURCE:
            continue
        per_source[src] += 1
        out.append(p)
        if len(out) == PICKS:
            break
    return out


def words(title):
    """Rough word stems of a headline, numbers kept whole ("3.4")."""
    out = set()
    for tok in title.casefold().split():
        tok = tok.strip(".,:;!?'\"()%$€–-")
        if any(c.isdigit() for c in tok):
            out.add(tok)
        elif len(tok) > 3:
            out.add(tok[:5])
    return out


def same_story(a, b):
    """Two outlets' headlines on one event (e.g. the same GDP release)."""
    wa, wb = words(a), words(b)
    both = wa & wb
    number = any(any(c.isdigit() for c in w) for w in both)
    return len(both) >= 2 and (number or len(both) / min(len(wa), len(wb)) >= 0.4)


def pick_news(week_news, srcs):
    screens = build.news_assess.load_screens()
    scored = [(build.news_assess.assess_article(a, screens)["score"], a) for a in week_news]
    scored.sort(key=lambda t: (-t[0], not t[1].get("summary"), str(t[1].get("date") or "")),)
    out, seen = [], set()
    for _, a in scored:
        src = srcs[("news", a["key"])][0]
        if src in seen or any(same_story(a.get("title") or "", o.get("title") or "") for o in out):
            continue
        seen.add(src)
        out.append(a)
        if len(out) == PICKS:
            break
    return out


def pick_sources(week_papers, week_news, srcs):
    counts, info = Counter(), {}
    for kind, items in (("paper", week_papers), ("news", week_news)):
        for it in items:
            name, slug, cat = srcs[(kind, it["key"])]
            if name.endswith("not recorded"):
                continue
            counts[slug] += 1
            info[slug] = (name, cat)
    # the busiest source in each category first (labs, research, news,
    # newsletters, podcasts), then the busiest of the rest
    ranked = sorted(counts, key=lambda s: (-counts[s], info[s][0].casefold()))
    top, cats = [], set()
    for s in ranked:
        if info[s][1] not in cats:
            cats.add(info[s][1])
            top.append(s)
    top += [s for s in ranked if s not in top]
    top = sorted(top[:PICKS], key=lambda s: list(build.SOURCE_CATEGORIES).index(info[s][1])
                 if info[s][1] in build.SOURCE_CATEGORIES else 9)
    return [{"name": info[s][0], "slug": s, "category": build.SOURCE_CATEGORIES.get(info[s][1], ""),
             "count": counts[s]} for s in top]


# --------------------------------------------------------------- template --

def kicker(*parts):
    return " · ".join(p for p in parts if p)


def section(title, rows_html):
    return (f'<tr><td style="padding:32px 0 8px;font:600 12px/16px {FONT};letter-spacing:.06em;'
            f'text-transform:uppercase;color:{MUTED}" class="muted">{esc(title)}</td></tr>'
            + rows_html)


def row(url, title, meta, body=""):
    return (f'<tr><td style="padding:14px 0;border-top:1px solid {RULE}" class="rule">'
            + (f'<div style="font:400 12px/16px {FONT};color:{MUTED};margin:0 0 4px" class="muted">'
               f'{esc(meta)}</div>' if meta else "")
            + f'<a href="{esc(url)}" style="font:500 16px/22px {FONT};color:{INK};text-decoration:none" '
              f'class="ink">{esc(title)}</a>'
            + (f'<div style="font:400 14px/21px {FONT};color:{MUTED};margin:6px 0 0" class="muted">'
               f'{esc(body)}</div>' if body else "")
            + "</td></tr>")


def render(week, papers, news, sources, n_papers, n_news, slugs, srcs, qs):
    base = site_url()
    start, end = week_range(week)
    span = f"{start.day} {start:%b} to {build.fmt_date(end.isoformat())}"
    subject = f"AI Fault Line: the week of {span}"
    intro = (f"This week {n_papers} new paper{'s' if n_papers != 1 else ''} and {n_news} news "
             f"item{'s' if n_news != 1 else ''} passed the guide's checks. Here are the "
             f"{'five' if len(papers) >= PICKS else len(papers)} papers and "
             f"{'five' if len(news) >= PICKS else len(news)} stories we would read first, "
             "and the sources that published the most.")
    preheader = clip(intro, 140)
    qlabel = lambda kind, key: ", ".join(build.QUESTION_LABELS.get(q, q) for q in qs.get((kind, key), [])[:2])

    h, t = [], [f"AI Fault Line, {span}", "", intro, ""]

    if papers:
        rows = ""
        t += ["RESEARCH", ""]
        for p in papers:
            url = f"{base}/research/p/{slugs[p['key']]}/"
            meta = kicker(qlabel("paper", p["key"]), srcs[("paper", p["key"])][0],
                          build.fmt_date(str(p.get("date") or "")) if p.get("date") else "")
            body = clip(p.get("summary") or p.get("abstract"))
            rows += row(url, p.get("title") or "", meta, body)
            t += [f"* {p.get('title')}", f"  {meta}", f"  {body}" if body else "", f"  {url}", ""]
        h.append(section("Research", rows))

    if news:
        rows = ""
        t += ["NEWS", ""]
        for a in news:
            label = "Podcast" if a.get("kind") == "podcast" else ""
            meta = kicker(label, qlabel("news", a["key"]), srcs[("news", a["key"])][0],
                          build.fmt_date(str(a.get("date") or "")) if a.get("date") else "")
            body = clip(a.get("summary"))
            rows += row(a.get("url") or base, a.get("title") or "", meta, body)
            t += [f"* {a.get('title')}", f"  {meta}", f"  {body}" if body else "", f"  {a.get('url')}", ""]
        h.append(section("News", rows))

    if sources:
        rows = ""
        t += ["SOURCES", ""]
        for s in sources:
            url = f"{base}/sources/{s['slug']}/"
            meta = s["category"]
            body = f"{s['count']} new item{'s' if s['count'] != 1 else ''} this week"
            rows += row(url, s["name"], meta, body)
            t += [f"* {s['name']} ({meta}): {body}", f"  {url}", ""]
        h.append(section("Sources", rows))

    reply_note = ("Reply to this email to tell us what you think or what we missed. "
                  "Every reply is read.")
    t += ["--", reply_note,
          f"Summaries are AI-written from the papers' abstracts: {base}/about/",
          f"Ask the guide or browse every question: {base}/",
          "Unsubscribe in one click: {{unsubscribe_url}}"]

    mark = (f'<span style="display:inline-block;width:20px;height:2px;background:{ACCENT};'
            f'vertical-align:middle;margin-right:8px"></span>')
    body = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">
<title>{esc(subject)}</title>
<style>
a{{color:{ACCENT}}}
@media (prefers-color-scheme: dark) {{
  body,.page{{background:#061b31!important}}
  .ink,.ink a{{color:#ffffff!important}}
  .muted{{color:#c4d0dc!important}}
  .rule{{border-color:#1d3a5c!important}}
  .band{{background:#0b2440!important}}
  .btn{{background:#9a8cff!important;color:#061b31!important}}
  a{{color:#9a8cff}}
}}
@media (max-width:620px) {{ .wrap{{padding:24px 16px!important}} }}
</style></head>
<body style="margin:0;padding:0;background:#ffffff" class="page">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{esc(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#ffffff" class="page">
<tr><td align="center" class="wrap" style="padding:40px 24px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px">
<tr><td style="padding:0 0 24px;border-bottom:1px solid {RULE}" class="rule">
<a href="{base}/" style="font:600 16px/22px {FONT};color:{INK};text-decoration:none" class="ink">{mark}AI Fault Line</a>
<div style="font:400 12px/16px {FONT};color:{MUTED};margin:4px 0 0 28px" class="muted">Why experts disagree about AI and the economy</div>
</td></tr>
<tr><td style="padding:32px 0 0">
<div style="font:300 32px/38px {FONT};color:{INK};margin:0 0 12px" class="ink">The week of {esc(span)}</div>
<div style="font:400 16px/25px {FONT};color:{INK}" class="ink">{esc(intro)}</div>
</td></tr>
{"".join(h)}
<tr><td style="padding:32px 0 0">
<table role="presentation" cellpadding="0" cellspacing="0"><tr><td style="background:{ACCENT};border-radius:4px" class="btn">
<a href="{base}/" class="btn" style="display:inline-block;padding:10px 18px;font:500 14px/20px {FONT};color:#ffffff;text-decoration:none;border-radius:4px">Ask the guide a question</a>
</td></tr></table></td></tr>
<tr><td style="padding:32px 0 0">
<div style="background:{BAND};border:1px solid {RULE};border-radius:4px;padding:16px;font:400 14px/21px {FONT};color:{INK}" class="band rule ink">{esc(reply_note)}</div>
</td></tr>
<tr><td style="padding:32px 0 0;border-bottom:1px solid {RULE}" class="rule"></td></tr>
<tr><td style="padding:16px 0 0;font:400 12px/18px {FONT};color:{MUTED}" class="muted">
Summaries are AI-written from each paper's abstract; see <a href="{base}/about/" style="color:{MUTED}">how the guide works</a>.
Papers and news pass the guide's editorial checks before they appear here.
You get this email because you subscribed at <a href="{base}/" style="color:{MUTED}">aifaultline.com</a>.
<a href="{{{{unsubscribe_url}}}}" style="color:{MUTED}">Unsubscribe</a> in one click.
</td></tr>
</table></td></tr></table>
</body></html>"""
    return {"week": week, "subject": subject, "html": body,
            "text": "\n".join(x for x in t if x is not None) + "\n",
            "webUrl": f"{base}/"}


# --------------------------------------------------------------- assemble --

def assemble(week):
    papers = build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl")
    slugs = build.paper_slugs(papers)
    ctx = build.assess.load_context()
    assessments = {p["key"]: build.assess.assess_paper(p, ctx) for p in papers}
    pub_papers = [p for p in papers
                  if build.assess.is_published(p, assessments[p["key"]], ctx["cited"])]

    news = build.load_jsonl(ROOT / "news" / "data" / "articles.jsonl")
    news_pub = build.news_assess.published_keys(news)
    pub_news = [a for a in news if a.get("key") in news_pub]

    srcs = build.item_sources(pub_papers, pub_news)   # same slugs as /sources/
    qs = build.item_questions()
    week_papers = [p for p in pub_papers if in_week(p.get("collected"), week)]
    week_news = [a for a in pub_news if in_week(a.get("collected"), week)]
    if not (week_papers or week_news):
        return None
    return render(week, pick_papers(week_papers, assessments, srcs), pick_news(week_news, srcs),
                  pick_sources(week_papers, week_news, srcs), len(week_papers), len(week_news),
                  slugs, srcs, qs)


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
        (d / "issue.json").write_text(json.dumps({k: issue[k] for k in ("week", "subject")}),
                                      encoding="utf-8")
        print(json.dumps({"week": args.week, "subject": issue["subject"], "written": str(d)}))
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
