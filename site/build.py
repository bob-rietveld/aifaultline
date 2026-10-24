#!/usr/bin/env python3
"""Build the GitHub Pages site into _site/.

Stdlib only — no dependencies. Reads the data stores (signatures, papers,
news, network graph, editorial content) and emits a static field-guide site:

  _site/
    index.html            landing page: the five debate claims + what's new
    debate/               one page per debate claim + state of the debate
    research/             evidence library (+ research/p/<slug>/ paper pages)
    news/                 curated news feed
    authors/              the researcher directory ("Researchers") and
                          authors/<id>/ researcher profiles
    about/                the letter, methods, AI-labeling and editorial rules
    search/               search (and Ask the guide) through the Convex backend
    data/                 only the coded evidence table the charts cite

Sections cut in the simplification passes (start/, learn/, resources/,
briefing/, digests/, letter/, dashboard/, signatures/; on 2026-10-24 also
sources/, data/ and data/api/, agents/, authors/network/ and paper/) get a
redirect stub (REDIRECTS), as do network/ and people/, so old links still
land somewhere useful.
"""
import csv
import hashlib
import html
import io
import json
import os
import re
import shutil
import urllib.parse
from collections import defaultdict
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"

# The Convex backend (convex/) serves search, the agent API, the MCP server and
# the newsletter. Its HTTP actions URL (https://<deployment>.convex.site) is set
# at build time; without it the site builds exactly as before, minus those features.


def _url_env(name, default=""):
    """An absolute URL from the environment: scheme added when missing, no trailing slash."""
    url = os.environ.get(name, "").strip().rstrip("/") or default
    if url and not re.match(r"https?://", url):
        url = "https://" + url
    return url


# HTTP actions are served from .convex.site only; the .convex.cloud client URL
# (the one the Convex dashboard shows first) returns 404 for every route
BACKEND_URL = re.sub(r"\.convex\.cloud$", ".convex.site", _url_env("CONVEX_SITE_URL"))

# PostHog activity tracking (see ANALYTICS_JS): the project API key (phc_…) and
# its ingestion host. Without a key no tracking code is emitted at all.
# POSTHOG_PROXY_PATH (e.g. /rel) sends events to that path on the site itself
# instead, where the host rewrites them to PostHog (render.yaml: routes), so
# blockers that drop requests to posthog.com don't drop them.
POSTHOG_KEY = os.environ.get("POSTHOG_KEY", "").strip()
POSTHOG_PROXY_PATH = "/" + os.environ.get("POSTHOG_PROXY_PATH", "").strip().strip("/")
POSTHOG_HOST = (POSTHOG_PROXY_PATH if POSTHOG_PROXY_PATH != "/"
                else _url_env("POSTHOG_HOST", "https://eu.i.posthog.com"))

# the publish gates (search → evaluate → publish) live with their pipelines;
# the site only shows what passes them and never displays the assessments
sys.path.insert(0, str(ROOT / "research" / "scripts"))
import assess  # noqa: E402
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location(
    "news_assess", ROOT / "news" / "scripts" / "assess.py")
news_assess = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(news_assess)
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (every data store lives in Convex: scripts/store.py)

import ux
import discovery
import viewpoints  # noqa: E402  (question-page charts from the per-paper data points)

esc = html.escape


def load_jsonl(path):
    return datastore.read_jsonl(path)


def embed_json(data):
    """JSON safe to inline inside a <script> tag."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def paper_slugs(papers):
    """Stable, deterministic {key: slug} for per-paper overview URLs.
    Keys are canonical (doi:… / title:sha1) so slugs never move; on the
    rare truncation collision a sha1 suffix keeps them unique."""
    out, taken = {}, set()
    for p in papers:
        key = p.get("key") or ""
        slug = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")[:80]
        if slug in taken:
            slug = f"{slug}-{hashlib.sha1(key.encode()).hexdigest()[:6]}"
        assert slug and slug not in taken, f"paper slug collision for {key!r}"
        taken.add(slug)
        out[key] = slug
    return out


def paper_year(date_str):
    """Publication year from a date field that may be ISO or 'July 2026'."""
    m = re.search(r"\d{4}", str(date_str or ""))
    return int(m.group()) if m else None


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def fmt_date(date_str):
    """One readable date format site-wide: '16 Oct 2026', or the raw text
    ('July 2026', '2026') when it isn't an ISO date."""
    m = re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?", str(date_str or ""))
    if not m:
        return str(date_str or "")
    y, mo, d = m.group(1), int(m.group(2)), m.group(3)
    if not 1 <= mo <= 12:
        return y
    return f"{int(d)} {MONTHS[mo - 1]} {y}" if d else f"{MONTHS[mo - 1]} {y}"


# Shared client-side list helpers for the paged directories (research, news,
# authors): readable dates and a numbered pager whose page lives in ?page=.
LIST_JS = r"""
var MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
function fmtDate(d) {
  var m = /^(\d{4})-(\d{2})(?:-(\d{2}))?/.exec(d || '');
  if (!m) return d || '';
  var mo = MONTHS[+m[2] - 1]; if (!mo) return m[1];
  return (m[3] ? (+m[3]) + ' ' : '') + mo + ' ' + m[1];
}
function urlPage() {
  var p = parseInt(new URLSearchParams(location.search).get('page'), 10);
  return p > 0 ? p : 1;
}
function setUrlPage(p) {
  var u = new URL(location.href);
  if (p > 1) u.searchParams.set('page', p); else u.searchParams.delete('page');
  history.replaceState(null, '', u);
}
function pagerHtml(total, page, per) {
  var n = Math.ceil(total / per);
  if (n <= 1) return '';
  var out = [], lo = Math.max(1, page - 2), hi = Math.min(n, page + 2);
  function b(p, label, cur) {
    return '<button type="button" data-page="' + p + '"' +
      (cur ? ' aria-current="page"' : ' aria-label="' + (label === String(p) ? 'Page ' + p : label + ' page') + '"') +
      '>' + label + '</button>';
  }
  out.push(page > 1 ? b(page - 1, 'Previous') : '<span class="off">Previous</span>');
  if (lo > 1) { out.push(b(1, '1')); if (lo > 2) out.push('<span class="gap">…</span>'); }
  for (var p = lo; p <= hi; p++) out.push(b(p, String(p), p === page));
  if (hi < n) { if (hi < n - 1) out.push('<span class="gap">…</span>'); out.push(b(n, String(n))); }
  out.push(page < n ? b(page + 1, 'Next') : '<span class="off">Next</span>');
  return out.join('');
}
// pager element, list element to scroll back to, and a go(page) callback
function bindPager(el, top, go) {
  el.addEventListener('click', function (e) {
    var t = e.target.closest('button[data-page]');
    if (!t || t.hasAttribute('aria-current')) return;
    go(+t.dataset.page);
    setUrlPage(+t.dataset.page);
    var y = top.getBoundingClientRect().top + window.scrollY - 96;
    if (window.scrollY > y) window.scrollTo(0, y);
  });
}
"""


# Venue-type copy is descriptive, never judgmental — it explains what kind of
# outlet this is so a reader can gauge the study's remit, not rank it.
VENUE_TYPE_NOTES = {
    "journal": ("Academic journal",
                "Published in an academic journal — typically peer-reviewed before "
                "publication, though indexing alone doesn't guarantee review depth."),
    "preprint": ("Preprint",
                 "A preprint — posted publicly before or without journal peer "
                 "review; findings may still be revised."),
    "working-paper": ("Working paper",
                      "A working paper — circulated for discussion before formal "
                      "peer review, the standard first outlet in economics."),
    "conference": ("Conference paper",
                   "Published in conference proceedings — usually reviewed, with "
                   "practices that vary by field and venue."),
    "book": ("Book / book series",
             "Published as part of a book or book series — editorial review "
             "rather than journal peer review."),
    "registry": ("Trial registry",
                 "A registered study record — a plan or registration entry, not "
                 "a peer-reviewed report of results."),
    "industry-report": ("Industry report",
                        "An industry or consultancy report — produced outside "
                        "academic peer review."),
    "lab-research": ("Lab or institute research, not peer reviewed",
                     "A report or blog post published by an AI lab or research "
                     "institute on its own site. It has not been through "
                     "independent peer review, and the publisher may have a "
                     "stake in the findings."),
    "unknown": ("Venue not recorded",
                "Publication venue not recorded by our data source — check the "
                "paper's landing page for where it appeared."),
}

_PREPRINT_HINTS = ("ssrn", "preprint", "research square", "zenodo", "osf", "rxiv", "arxiv")


def venue_type(source, venue):
    """(enum, label, plain-language note) for a paper's outlet type."""
    v = (venue or "").lower()
    if source == "nber":
        vt = "working-paper"
    elif source == "arxiv":
        vt = "preprint"
    elif source == "lab":
        vt = "lab-research"
    elif source == "manual":
        vt = "industry-report"
    elif not v:
        vt = "unknown"
    elif any(h in v for h in _PREPRINT_HINTS):
        vt = "preprint"
    elif "working paper" in v or "discussion paper" in v:
        vt = "working-paper"
    elif "proceedings" in v or "conference" in v:
        vt = "conference"
    elif "book series" in v or "lecture notes" in v:
        vt = "book"
    elif "registered" in v or "trial" in v or "registry" in v:
        vt = "registry"
    else:
        vt = "journal"
    label, note = VENUE_TYPE_NOTES[vt]
    return vt, label, note


# ---------------------------------------------------------------- chrome ---

FAVICON = (
    "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' "
    "viewBox='0 0 100 100'><text y='.9em' font-size='90'>✊</text></svg>"
)

BASE_CSS = """
/* Design system rev. 4 ("We Must Act Now design system", Claude Design,
   2026-10-19; tightened 2026-10-19): Stripe palette and surfaces (white
   canvas, Midnight Ink, Frost hairlines, one Indigo accent for what can be
   acted on) with Dieter Rams rules: no shadows, gradients or motion; lists are
   ruled rows, boxes only for destinations; stance colours only in stance bars
   and badges, always with a word. Every text colour passes WCAG AA.
   Rev. 4 keeps it quiet: two text colours (ink and one muted grey; --ink-3
   is an alias), five type sizes (12 labels, 14 meta, 16 body, 22 section
   headings, 32 page titles, plus the one 48px hero), no italics in metadata,
   item titles without underlines until hover, and nothing folded away:
   no fold-outs, long lists are paged. */
:root {
  color-scheme: light;
  --page:#ffffff; --surface-1:#ffffff; --band:#f8fafd;
  --ink-1:#061b31; --ink-2:#50617a; --ink-3:#50617a;
  --grid:#e5edf5; --border:#e5edf5; --border-control:#8792a2; --border-ghost:#b9b9f9;
  --accent:#533afd; --accent-hover:#4330e0; --accent-soft:#e8e9ff; --on-accent:#ffffff;
  --agree:#0570de; --mixed:#c97f00; --disagree:#df1b41; --unknown:#64748d;
  --gain:#16803c; --loss:#df1b41;
  --on-stance:#ffffff; --on-mixed:#061b31;
  --radius:4px; --pill:99px; --control-h:40px; --measure:68ch;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    color-scheme: dark;
    --page:#061b31; --surface-1:#0b2440; --band:#0b2440;
    --ink-1:#ffffff; --ink-2:#c4d0dc; --ink-3:#c4d0dc;
    --grid:#1d3a5c; --border:#1d3a5c; --border-control:#6b7c93; --border-ghost:#4b4fa8;
    --accent:#9a8cff; --accent-hover:#b3a8ff; --accent-soft:rgba(154,140,255,0.18); --on-accent:#061b31;
    --agree:#7ab8ff; --mixed:#ffb35c; --disagree:#ff8a9a; --unknown:#a3b3c4;
    --gain:#5fd38a; --loss:#ff8a9a;
    --on-stance:#061b31; --on-mixed:#061b31;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --page:#061b31; --surface-1:#0b2440; --band:#0b2440;
  --ink-1:#ffffff; --ink-2:#c4d0dc; --ink-3:#c4d0dc;
  --grid:#1d3a5c; --border:#1d3a5c; --border-control:#6b7c93; --border-ghost:#4b4fa8;
  --accent:#9a8cff; --accent-hover:#b3a8ff; --accent-soft:rgba(154,140,255,0.18); --on-accent:#061b31;
  --agree:#7ab8ff; --mixed:#ffb35c; --disagree:#ff8a9a; --unknown:#a3b3c4;
    --gain:#5fd38a; --loss:#ff8a9a;
  --on-stance:#061b31; --on-mixed:#061b31;
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--page); color: var(--ink-1);
  font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
  font-size: 16px; line-height: 1.6; font-feature-settings: "tnum" on;
  -webkit-font-smoothing: antialiased;
}
.wrap { max-width: 960px; margin: 0 auto; padding: 0 20px; }
a { color: var(--accent); text-decoration: underline; text-decoration-thickness: 1px;
  text-underline-offset: 3px; text-decoration-color: var(--border-ghost); }
a:hover { text-decoration-color: currentColor; }
a, code { overflow-wrap: anywhere; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
p { text-wrap: pretty; }
.md, .paper, .card .d, table.db td { overflow-wrap: break-word; }
h1, h2 { line-height: 1.2; font-weight: 300; text-wrap: balance; }
h3 { line-height: 1.35; font-weight: 600; font-size: 16px; margin: 32px 0 8px; }
h1 { font-size: 32px; letter-spacing: -0.02em; margin: 48px 0 12px; max-width: 24em; }
h2 { font-size: 22px; letter-spacing: -0.01em; margin: 56px 0 16px; }
.back { font-size: 14px; margin: 48px 0 -36px; }
.back a { color: var(--ink-2); text-decoration: none; }
.back a:hover { color: var(--accent); }
.label { display: block; font-size: 12px; font-weight: 600; text-transform: uppercase;
  letter-spacing: .05em; color: var(--ink-2); margin: 0 0 8px; }
.lede { max-width: var(--measure); }
.sub { color: var(--ink-2); margin: 0 0 32px; font-size: 16px; max-width: var(--measure); }
.md p, .md li, main > p, main > ul, main > ol, section > p { max-width: var(--measure); }
main li + li { margin-top: 4px; }
.muted { color: var(--ink-3); }
.small { font-size: 14px; }

/* Header: one row, at most 56px, sticky, one hairline (design brief, 2026-10-24). */
.site-nav { border-bottom: 1px solid var(--grid); background: var(--page);
  position: sticky; top: 0; z-index: 10; }
.site-nav .row { max-width: 960px; margin: 0 auto; padding: 0 16px; min-height: 56px;
  display: flex; align-items: center; gap: 24px; }
.site-nav .brand { font-weight: 600; color: var(--ink-1); font-size: 16px;
  text-decoration: none; white-space: nowrap; }
.site-nav .items { display: flex; align-items: stretch; align-self: stretch; gap: 24px;
  flex: 1 1 auto; min-width: 0; }
.site-nav a.item { display: flex; align-items: center; align-self: stretch;
  color: var(--ink-1); font-size: 14px; text-decoration: none; white-space: nowrap; }
.site-nav a.item:hover { color: var(--accent); }
.site-nav a.item.on { color: var(--accent); box-shadow: inset 0 -2px 0 var(--accent); }
.site-nav .nav-search { margin-left: auto; display: flex; align-items: center; min-width: 0; }
.site-nav .nav-toggle { font: inherit; font-size: 14px; cursor: pointer;
  border: 1px solid var(--border-ghost); background: transparent; color: var(--accent);
  border-radius: var(--radius); height: 32px; padding: 0 8px; white-space: nowrap;
  flex: none; display: none; margin-left: auto; }
.site-nav .nav-toggle:hover { border-color: var(--accent); }
.site-nav .nav-mobile-search { display: none; font-size: 14px; white-space: nowrap; }
@media (max-width: 860px) {
  .site-nav .row { gap: 16px; padding: 8px 16px; flex-wrap: wrap; }
  .site-nav .nav-toggle, .site-nav .nav-mobile-search { display: inline-block; }
  .site-nav .items { display: none; order: 10; flex: 1 0 100%; align-self: auto;
    flex-direction: column; gap: 0; padding: 8px 0; border-top: 1px solid var(--grid); }
  .site-nav.open .items { display: flex; }
  .site-nav .items a.item { padding: 8px; font-size: 16px; border-radius: var(--radius); }
  .site-nav .items a.item.on { box-shadow: inset 2px 0 0 var(--accent); background: var(--accent-soft); }
  .site-nav .nav-search { margin: 8px 0 0; }
  .site-nav .nav-search input { width: 100%; }
}
input[type=search], input[type=email], input[type=text]:not(.hp), input:not([type]), select {
  font: inherit; font-size: 14px; color: var(--ink-1); background: var(--surface-1);
  border: 1px solid var(--border-control); border-radius: var(--radius);
  height: var(--control-h); padding: 0 12px; }
select { padding: 0 8px; }
input[type=checkbox] { accent-color: var(--accent); width: 18px; height: 18px; margin: 0; }
.nav-search input { width: 14em; max-width: 100%; height: 36px; }
input:focus, select:focus { outline: 2px solid var(--accent); outline-offset: 0;
  border-color: var(--accent); }
@media (max-width: 980px) {
  .nav-search { padding: 6px 8px; }
  .nav-search input { width: 100%; font-size: 16px; height: var(--control-h); }
}
.signup { margin: 64px 0 0; padding: 24px; background: var(--band);
  border: 1px solid var(--border); border-radius: var(--radius); }
.signup h2 { margin: 0 0 8px; }
.signup p { color: var(--ink-2); margin: 0 0 16px; max-width: var(--measure); }
.signup form { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.signup input[type=email] { flex: 1 1 16em; max-width: 24em; }
.signup button, .search-page button, .btn.primary { font: inherit; font-size: 14px; font-weight: 400;
  cursor: pointer; border: 1px solid transparent; background: var(--accent);
  color: var(--on-accent); border-radius: var(--radius); height: var(--control-h);
  padding: 0 16px; white-space: nowrap; }
.signup button:hover, .search-page button:hover, .btn.primary:hover { background: var(--accent-hover); }
.signup button:disabled, .btn:disabled { opacity: .5; cursor: not-allowed; }
.signup .msg { color: var(--ink-2); flex-basis: 100%; font-size: 14px; }
.signup .hp { position: absolute; left: -9999px; width: 1px; height: 1px; }
.search-page form { display: flex; gap: 8px; flex-wrap: wrap; margin: 24px 0 16px; }
.search-page form .filters { flex-basis: 100%; margin: 4px 0 0; }
.search-page input[type=search] { flex: 1; font-size: 16px; height: 48px; }
.search-page .filters { display: flex; gap: 16px; flex-wrap: wrap; }
.search-page .filters label { font-size: 14px; color: var(--ink-1); cursor: pointer;
  display: inline-flex; align-items: center; gap: 8px; }
.search-page ol { list-style: none; padding: 0; margin: 0; border-top: 1px solid var(--grid); }
.search-page li { padding: 16px 0; border-bottom: 1px solid var(--grid); }
.search-page .kind { font-size: 12px; color: var(--ink-3); text-transform: uppercase;
  letter-spacing: .05em; margin-right: 6px; }
.search-page .snip { color: var(--ink-2); font-size: 14px; margin-top: 4px; max-width: var(--measure); }

/* Ask the guide (convex/ask.ts): a streamed, cited answer in plain prose,
   its sources as ruled rows. Hidden until the backend says it's on. */
.ask[hidden], .ask [hidden] { display: none !important; }
.ask { margin: 24px 0 32px; max-width: var(--measure); }
.ask form { display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0 0; }
.ask input[type=text] { flex: 1 1 16em; font-size: 16px; height: 48px; }
.search-page .modes { display: inline-flex; margin: 24px 0 0; border: 1px solid var(--border-control);
  border-radius: var(--radius); overflow: hidden; }
.search-page .modes[hidden] { display: none; }
.search-page .modes button { background: none; color: var(--ink-1); border: 0; border-radius: 0;
  height: var(--control-h); padding: 0 16px; }
.search-page .modes button + button { border-left: 1px solid var(--border-control); }
.search-page .modes button:hover { background: var(--accent-soft); }
.search-page .modes button[aria-pressed="true"] { background: var(--ink-1); color: var(--page); }
.search-page .modes + form { margin-top: 12px; }
.search-page .mode-help { flex-basis: 100%; margin: 0; }
.search-page [data-search-only][hidden] { display: none; }
.search-page .ask { margin-top: 0; }
.ask .ask-q { font-size: 22px; font-weight: 300; margin: 24px 0 8px; }
.ask .ask-answer p { margin: 0 0 12px; }
.ask .ask-answer sup a { text-decoration: none; padding: 0 1px; }
.ask .ask-sources { list-style: none; padding: 0; margin: 16px 0;
  border-top: 1px solid var(--grid); counter-reset: src; }
.ask .ask-sources li { padding: 12px 0; border-bottom: 1px solid var(--grid); font-size: 14px; }
.ask .ask-sources .n { display: inline-block; min-width: 2em; color: var(--ink-2); }
.ask .kind { font-size: 12px; color: var(--ink-3); text-transform: uppercase; letter-spacing: .05em; margin-right: 6px; }
.ask .ask-rate { display: flex; gap: 8px; align-items: center; font-size: 14px; color: var(--ink-2); }
/* Tables and charts in an answer: ruled, no boxes; a chart is a dot per
   number on one scale (green gain / red loss, as on the question pages).
   Every number is a source's own, with its quote on hover or tap. */
.ask .ask-fig { margin: 16px 0 20px; border-top: 1px solid var(--grid); padding-top: 12px; }
.ask .ask-fig figcaption { font-size: 12px; text-transform: uppercase; letter-spacing: .05em;
  color: var(--ink-2); margin: 0 0 8px; }
.ask .ask-fig .note { font-size: 12px; color: var(--ink-2); margin: 8px 0 0; }
.ask .ask-tablewrap { overflow-x: auto; }
.ask .ask-answer table { width: 100%; border-collapse: collapse; font-size: 14px; margin: 0 0 12px; }
.ask .ask-answer th { text-align: left; font-weight: 400; font-size: 12px; color: var(--ink-2);
  border-bottom: 1px solid var(--border-control); padding: 6px 12px 6px 0; vertical-align: bottom; }
.ask .ask-answer td { border-bottom: 1px solid var(--grid); padding: 8px 12px 8px 0; vertical-align: top;
  line-height: 1.4; }
.ask .ask-answer td.num { white-space: nowrap; font-variant-numeric: tabular-nums; }
.ask .ask-answer td span { display: block; color: var(--ink-2); font-size: 12px; }
.ask .ask-chart { display: grid; gap: 10px; }
.ask .ask-chart .r { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); gap: 4px 16px;
  align-items: center; }
.ask .ask-chart .t { font-size: 14px; line-height: 1.4; }
.ask .ask-chart .t span { display: block; color: var(--ink-2); font-size: 12px; }
.ask .ask-chart .trk { position: relative; height: 16px; }
.ask .ask-chart .base { position: absolute; left: 0; right: 0; top: 7px; height: 1px; background: var(--grid); }
.ask .ask-chart .zero { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--border-control); }
.ask .ask-chart .rng { position: absolute; top: 7px; height: 2px; background: var(--ink-2); }
.ask .ask-chart .dot { position: absolute; top: 3px; width: 10px; height: 10px; margin-left: -5px;
  border-radius: 50%; background: var(--ink-2); }
.ask .ask-chart .gain { background: var(--gain); }
.ask .ask-chart .loss { background: var(--loss); }
.ask .ask-chart .t .v.gain { background: none; color: var(--gain); }
.ask .ask-chart .t .v.loss { background: none; color: var(--loss); }
.ask .ask-chart .t .v { display: inline; }
.ask .ask-chart .scale { display: flex; justify-content: space-between; font-size: 12px; color: var(--ink-2); }
@media (max-width: 640px) { .ask .ask-chart .r { grid-template-columns: 1fr; } }

/* Tile: a big number on a plain rule, no box. */
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 24px; margin: 24px 0; }
.tile { border-top: 1px solid var(--grid); padding: 12px 0 0; }
.tile .value { font-size: 32px; font-weight: 300; letter-spacing: -0.025em; line-height: 1.03;
  font-variant-numeric: tabular-nums; }
.tile .label { font-size: 14px; color: var(--ink-2); margin-top: 8px; }
.tile .ctx { font-size: 14px; color: var(--ink-3); }

/* Home: calm, clearly separated sections. */
.home-sec { border-top: 1px solid var(--grid); padding: 56px 0 8px; margin-top: 48px; }
.home-head { margin-bottom: 32px; }
.home-head h2 { margin: 0 0 8px; }
.home-head .sub { margin: 0; }
.home-sec .cols h3 { margin-top: 0; }
.home-note { margin-top: 16px; }
.cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 0 48px; }
ul.latest { list-style: none; padding: 0; margin: 0; border-top: 1px solid var(--grid); }
ul.latest li { padding: 12px 0; border-bottom: 1px solid var(--grid); line-height: 1.35; }
ul.latest li > a { color: var(--ink-1); text-decoration: none; }
ul.latest li > a:hover { color: var(--accent); text-decoration: underline; }
ul.latest .small { display: inline-block; margin-top: 4px; }

/* Card: boxes are kept for destinations only. */
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(280px, 100%), 1fr));
  gap: 16px; margin: 16px 0; }
.card { display: flex; flex-direction: column; gap: 8px; background: var(--surface-1);
  border: 1px solid var(--border); border-radius: var(--radius); padding: 24px;
  color: inherit; text-decoration: none; }
.card:hover { border-color: var(--accent); }
.card .t { font-weight: 600; font-size: 16px; line-height: 1.15; color: var(--ink-1);
  text-wrap: balance; }
.card:hover .t { color: var(--accent); }
.card .d { font-size: 14px; color: var(--ink-2); text-wrap: pretty; }
.card .foot { margin-top: auto; padding-top: 8px; display: grid; gap: 8px; }
.card .foot .meta { font-size: 14px; color: var(--ink-3); }

/* Claim rows: the five debate questions, each with its documented positions. */
.claim-rows { border-top: 1px solid var(--grid); margin: 16px 0 24px; }
.claim-row { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 16px 48px;
  align-items: center; padding: 20px 0; border-bottom: 1px solid var(--grid);
  color: var(--ink-1); text-decoration: none; }
.claim-row .claim-text { display: block; min-width: 0; }
.claim-row .label { margin-bottom: 4px; }
.claim-row .q { display: block; font-size: 16px; font-weight: 600; line-height: 1.35; }
.claim-row .a { display: block; font-size: 14px; color: var(--ink-2); margin-top: 4px;
  max-width: var(--measure); }
.claim-row:hover .q { color: var(--accent); text-decoration: underline; }
@media (max-width: 720px) { .claim-row { grid-template-columns: 1fr; gap: 12px; } }

.controls { display: flex; gap: 8px; flex-wrap: wrap; align-items: center;
  margin: 24px 0 16px; }
.controls input[type=search] { flex: 1 1 100%; min-width: 180px; }
.controls select { flex: 0 1 auto; max-width: 100%; }
.controls #source { max-width: 18em; }
.controls label.chk { font-size: 14px; color: var(--ink-1); display: inline-flex;
  align-items: center; gap: 8px; min-height: var(--control-h); cursor: pointer; }
.count-line { font-size: 14px; color: var(--ink-2); margin: 0 0 12px; }

table.db { width: 100%; border-collapse: collapse; font-size: 14px; }
table.db th { text-align: left; font-size: 12px; color: var(--ink-3);
  text-transform: uppercase; letter-spacing: 0.05em; font-weight: 600;
  padding: 8px 16px 8px 0; border-bottom: 1px solid var(--grid); white-space: nowrap; }
table.db td { padding: 12px 16px 12px 0; border-bottom: 1px solid var(--grid);
  vertical-align: top; }
table.db td.nowrap { white-space: nowrap; }
.table-scroll { overflow-x: auto; }

.badge, .badge.gray { display: inline-flex; align-items: center; font-size: 12px; line-height: 20px;
  padding: 0 8px; border: 1px solid var(--border); border-radius: var(--pill);
  background: transparent; color: var(--ink-2); white-space: nowrap; vertical-align: baseline; }

.btn { font: inherit; font-size: 14px; font-weight: 400; cursor: pointer; color: var(--accent);
  background: transparent; border: 1px solid var(--border-ghost); border-radius: var(--radius);
  height: var(--control-h); padding: 0 16px; margin: 16px 0; white-space: nowrap; }
.btn:hover { border-color: var(--accent); }

/* Lists of papers, news and people are ruled rows: a muted kicker line
   (what and when), the title, then who and a plain-text summary. */
.paper { padding: 20px 0; border-bottom: 1px solid var(--grid); margin: 0; }
.paper:first-child { border-top: 1px solid var(--grid); }
.paper .kicker { font-size: 14px; color: var(--ink-2); margin: 0 0 4px; }
.paper .t { font-weight: 600; font-size: 16px; line-height: 1.35; max-width: var(--measure); margin: 0; }
.paper .t a, a.plain { color: var(--ink-1); text-decoration: none; }
.paper .t a:hover, a.plain:hover { color: var(--accent); text-decoration: underline;
  text-decoration-color: currentColor; }
.paper .meta { font-size: 14px; color: var(--ink-2); margin: 4px 0 0; max-width: var(--measure); }
.paper .meta a { color: var(--ink-2); }
.paper .meta a:hover { color: var(--accent); }
.paper .desc { font-size: 14px; color: var(--ink-2); margin: 8px 0 0; max-width: var(--measure); }
.paper .tags { display: flex; gap: 8px; flex-wrap: wrap; align-items: center;
  margin-top: 8px; font-size: 14px; }
.paper > .stance-badge + .t, .paper > .stance-badge { margin-top: 0; }
/* Cited sources: always visible, a small numbered list. */
.cites { font-size: 14px; color: var(--ink-2); margin: 8px 0 0; max-width: var(--measure); }
.cites .label { margin: 16px 0 4px; }
.paper .cites .label { margin-top: 8px; }
.cites ol { margin: 0; padding-left: 20px; }
.cites li { margin: 2px 0; }
.cites li::marker { color: var(--ink-2); }
/* Pager: numbered pages under long lists, instead of "show more". */
.pager { display: flex; gap: 4px; flex-wrap: wrap; align-items: center; margin: 24px 0 0;
  font-size: 14px; }
.pager button { font: inherit; font-size: 14px; min-width: 40px; height: var(--control-h);
  padding: 0 12px; cursor: pointer; color: var(--accent); background: transparent;
  border: 1px solid var(--border-ghost); border-radius: var(--radius); }
.pager button:hover { border-color: var(--accent); }
.pager button[aria-current] { background: var(--accent); border-color: var(--accent);
  color: var(--on-accent); cursor: default; }
.pager .off { color: var(--ink-2); opacity: .5; padding: 0 12px; }
.pager .gap { color: var(--ink-2); padding: 0 4px; }

.md blockquote { margin: 16px 0; padding: 0 0 0 16px; border-left: 2px solid var(--accent);
  color: var(--ink-1); font-size: 16px; max-width: var(--measure); }
.md h1 { font-size: 22px; }
.md h2 { border-bottom: 1px solid var(--grid); padding-bottom: 8px; }
.md h3, .md h4 { margin: 24px 0 4px; font-size: 16px; font-weight: 600; }
.md p { margin: 8px 0; }
.md hr { border: 0; border-top: 1px solid var(--grid); margin: 24px 0; }

/* Footer: one quiet row of at most six links, no columns. */
footer { margin: 96px 0 48px; padding-top: 24px; border-top: 1px solid var(--grid);
  font-size: 14px; color: var(--ink-2); }
footer ul { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px 24px; }
footer a { color: var(--ink-2); }
footer a:hover { color: var(--accent); }

.ai-chip { display: inline-flex; align-items: center; font-size: 12px; line-height: 20px;
  padding: 0 8px; border-radius: var(--pill); border: 1px dashed var(--border-control);
  color: var(--ink-2); white-space: nowrap; text-decoration: none; vertical-align: baseline; }
.ai-chip:hover { color: var(--accent); border-color: var(--accent); }

/* Stance: firm = filled, leaning = outlined, unknown = dashed outline so it
   never reads as a position. Always labelled in words. */
.stance-badge { display: inline-flex; align-items: center; font-size: 12px; font-weight: 600;
  line-height: 20px; padding: 0 8px; border: 1px solid transparent; border-radius: var(--pill);
  white-space: nowrap; font-variant-numeric: tabular-nums; vertical-align: baseline; }
.stance-badge.agree { background: var(--agree); border-color: var(--agree); color: var(--on-stance); }
.stance-badge.disagree { background: var(--disagree); border-color: var(--disagree); color: var(--on-stance); }
.stance-badge.mixed { background: var(--mixed); border-color: var(--mixed); color: var(--on-mixed); }
.stance-badge.lean_agree { border-color: var(--agree); color: var(--agree); }
.stance-badge.lean_disagree { border-color: var(--disagree); color: var(--disagree); }
.stance-badge.unknown { border: 1px dashed var(--unknown); color: var(--ink-2); }

/* StanceBar: split bar + labelled, numbered legend. */
.stance-bar { display: grid; gap: 8px; min-width: 180px; }
.stance-bar .bar { display: flex; height: 8px; gap: 2px; }
.stance-bar .bar span { display: block; border-radius: 1px; }
.stance-bar .legend { display: flex; column-gap: 12px; flex-wrap: wrap; font-size: 14px;
  line-height: 1.5; color: var(--ink-2); font-variant-numeric: tabular-nums; }
.stance-bar .legend > span { display: inline-flex; align-items: center; gap: 6px; }
.stance-bar .legend i { width: 8px; height: 8px; border-radius: 1px; }
.stance-bar .legend b { color: var(--ink-1); font-weight: 600; }
.stance-bar .legend .of { color: var(--ink-3); }
.stance-bar .agree { background: var(--agree); }
.stance-bar .mixed { background: var(--mixed); }
.stance-bar .disagree { background: var(--disagree); }

/* KeyFact: a number on a plain rule. */
.keyfacts { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 24px; margin: 16px 0 24px; }
.keyfact { border-top: 1px solid var(--grid); padding: 12px 0 0; }
.keyfact .num { font-size: 22px; font-weight: 300; letter-spacing: -0.02em; line-height: 1.03;
  font-variant-numeric: tabular-nums; }
.keyfact .what { font-size: 14px; color: var(--ink-2); margin-top: 4px; text-wrap: pretty; }

.path-step { display: grid; grid-template-columns: 32px 1fr; gap: 16px; padding: 16px 0;
  border-bottom: 1px solid var(--grid); margin: 0; }
.path-step .n { width: 32px; height: 32px; border-radius: var(--radius);
  border: 1px solid var(--border-ghost); color: var(--accent); font-weight: 400;
  display: flex; align-items: center; justify-content: center; font-size: 14px;
  font-variant-numeric: tabular-nums; }
.path-step > div:last-child { min-width: 0; }
.path-step .t { font-weight: 600; }
.path-step .why { font-size: 14px; color: var(--ink-2); margin-top: 4px; max-width: var(--measure); }
.path-step .min { font-size: 14px; color: var(--ink-3); margin-top: 4px; }

.storyboard .path-step { border-bottom: 0; }
.storyboard .connector { width: 1px; height: 12px; margin-left: 16px; background: var(--grid); }
/* Note: a Mist band for asides. */
.venue-note { font-size: 14px; color: var(--ink-2); background: var(--band);
  border: 1px solid var(--border); border-radius: var(--radius); padding: 16px;
  margin: 16px 0; max-width: var(--measure); }
.facts { display: grid; grid-template-columns: max-content 1fr; gap: 0 24px; margin: 16px 0;
  font-size: 14px; max-width: var(--measure); border-top: 1px solid var(--grid); }
.facts dt, .facts dd { margin: 0; padding: 8px 0; border-bottom: 1px solid var(--grid); }
.facts dt { color: var(--ink-2); }
.actions { display: flex; gap: 16px; align-items: center; flex-wrap: wrap; margin: 24px 0 0; }
.actions .ux-primary { margin: 0; }
.svg-chart { display: block; width: 100%; height: auto; margin: 8px 0 2px;
  color: var(--ink-2); }
"""

# The one header script: the mobile "Menu" toggle. Dark mode follows
# prefers-color-scheme only (the theme button was cut on 2026-10-24).
NAV_JS = """
window.__toggleNav = function (btn) {
  var open = btn.closest('.site-nav').classList.toggle('open');
  btn.setAttribute('aria-expanded', open ? 'true' : 'false');
};
"""

# Activity tracking, sent straight to PostHog's capture API by this inline
# script (no posthog-js, no CDN). Events follow the Activity Schema
# (activityschema.com): one stream of {entity, activity, ts, feature_json,
# link, activity_occurrence} per anonymous visitor. The event name is the
# activity, except viewed_page/left_page, which use PostHog's $pageview and
# $pageleave so its web analytics dashboards work; every event also carries
# the `activity` property. Anonymous by design: a random id in localStorage,
# no cookies, no person profiles, no email or form contents, and nothing at
# all when the browser sends Do Not Track or Global Privacy Control.
# Page code can log its own activities with window.__track(activity, features).
ANALYTICS_JS = r"""
(function () {
  var C = %s, N = navigator;
  window.__track = function () {};
  if (N.doNotTrack === '1' || window.doNotTrack === '1' || N.globalPrivacyControl) return;
  var LS = null; try { LS = window.localStorage; } catch (e) {}
  function get(k) { try { return LS && LS.getItem(k); } catch (e) { return null; } }
  function put(k, v) { try { LS && LS.setItem(k, v); } catch (e) {} }
  function rid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
      var r = Math.random() * 16 | 0; return (c === 'x' ? r : (r & 3 | 8)).toString(16); });
  }
  var aid = get('aie_aid') || rid(); put('aie_aid', aid);
  var now = Date.now(), sid = get('aie_sid');
  if (!sid || now - (+get('aie_seen') || 0) > 30 * 60 * 1000) { sid = rid(); put('aie_sid', sid); }
  var counts = {}; try { counts = JSON.parse(get('aie_n') || '{}') || {}; } catch (e) {}
  var queue = [], timer = null;
  var RENAME = {viewed_page: '$pageview', left_page: '$pageleave'};
  // activities that usually unload the page: sent at once, as a beacon
  var LEAVING = {clicked_link: 1, clicked_search_result: 1, clicked_outbound_link: 1,
    downloaded_file: 1, submitted_site_search: 1, submitted_form: 1};
  function cut(s, n) { s = String(s == null ? '' : s).replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n) : s; }
  // text/plain keeps these simple CORS requests (no preflight), and lets the
  // final flush go out as a beacon that survives the page unloading
  function flush(final) {
    clearTimeout(timer); timer = null;
    if (!queue.length) return;
    var url = C.host + '/batch/', body = JSON.stringify({api_key: C.key, batch: queue}); queue = [];
    try {
      if (final && N.sendBeacon && N.sendBeacon(url, new Blob([body], {type: 'text/plain'}))) return;
      fetch(url, {method: 'POST', keepalive: true, body: body,
        headers: {'Content-Type': 'text/plain'}}).catch(function () {});
    } catch (e) {}
  }
  function track(activity, features, link) {
    features = features || {};
    var ts = new Date().toISOString(), ref = document.referrer, refHost = '';
    try { refHost = ref ? new URL(ref).host : ''; } catch (e) {}
    counts[activity] = (counts[activity] || 0) + 1; put('aie_n', JSON.stringify(counts));
    put('aie_seen', String(Date.now()));
    var p = {
      entity: 'visitor', activity: activity, ts: ts, anonymous_customer_id: aid,
      feature_json: features, link: link || location.href,
      activity_occurrence: counts[activity],
      section: document.body ? document.body.getAttribute('data-section') || '' : '',
      page_title: document.title,
      $session_id: sid, $current_url: location.href, $host: location.host,
      $pathname: location.pathname, $referrer: ref || '$direct',
      $referring_domain: refHost || '$direct',
      $screen_width: screen.width, $screen_height: screen.height,
      $viewport_width: innerWidth, $viewport_height: innerHeight,
      $lib: 'activity-schema-web', $process_person_profile: false
    };
    for (var k in features) if (!(k in p)) p[k] = features[k];
    queue.push({event: RENAME[activity] || activity, distinct_id: aid, timestamp: ts, properties: p});
    if (LEAVING[activity] || queue.length >= 20) flush(true);
    else if (!timer) timer = setTimeout(flush, 1500);
  }
  window.__track = track;

  // ---- page lifecycle: viewed_page, left_page (engaged time, scroll depth)
  var shown = Date.now(), engaged = 0, depth = 0, left = false;
  function scrolled() {
    var h = document.documentElement, max = h.scrollHeight - innerHeight;
    depth = Math.max(depth, max > 0 ? Math.round(100 * scrollY / max) : 100);
  }
  addEventListener('scroll', scrolled, {passive: true});
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden') { engaged += Date.now() - shown; flush(true); }
    else shown = Date.now();
  });
  addEventListener('pagehide', function () {
    if (left) return; left = true;
    if (document.visibilityState !== 'hidden') engaged += Date.now() - shown;
    scrolled();
    track('left_page', {engaged_seconds: Math.round(engaged / 1000), max_scroll_pct: depth});
    flush(true);
  });
  addEventListener('pageshow', function (e) { if (e.persisted) { left = false; shown = Date.now(); track('viewed_page', {restored: true}); } });
  // the script runs in <head>; wait for <body> so data-section is readable
  if (document.body) track('viewed_page', {});
  else document.addEventListener('DOMContentLoaded', function () { track('viewed_page', {}); });

  // ---- everything people do: links, downloads, buttons, filters, forms, copies
  var FILE = /\.(csv|jsonl?|zip|pdf|bib|ris|xlsx?|txt|md)(\?|#|$)/i;
  function area(el) {
    return el.closest('nav') ? 'nav' : el.closest('footer') ? 'footer' : el.closest('#results') ? 'search_results' : 'content';
  }
  document.addEventListener('click', function (e) {
    var t = e.target && e.target.closest ? e.target : null; if (!t) return;
    var a = t.closest('a[href]');
    if (a) {
      var u; try { u = new URL(a.getAttribute('href'), location.href); } catch (x) { return; }
      var f = {text: cut(a.textContent || a.getAttribute('aria-label'), 120), area: area(a)};
      if (a.closest('#results')) {
        var li = a.closest('li'), k = li && li.querySelector('.kind');
        f.position = li ? [].indexOf.call(li.parentNode.children, li) + 1 : null;
        f.result_type = k ? cut(k.textContent, 30) : '';
        f.query = cut((document.querySelector('#sf input[name=q]') || {}).value, 200);
        return track('clicked_search_result', f, u.href);
      }
      if (u.protocol === 'mailto:') return track('clicked_email_link', {area: f.area}, '');
      if (a.hasAttribute('download') || FILE.test(u.pathname)) {
        f.file = u.pathname.split('/').pop(); return track('downloaded_file', f, u.href);
      }
      if (u.host !== location.host) { f.domain = u.host; return track('clicked_outbound_link', f, u.href); }
      if (u.pathname === location.pathname && u.hash) { f.anchor = u.hash; return track('clicked_anchor', f, u.href); }
      f.target_path = u.pathname; return track('clicked_link', f, u.href);
    }
    var b = t.closest('button, [role=button], summary');
    if (b) {
      if (b.type === 'submit' && b.form) return;   // logged as submitted_form
      var lbl = cut(b.getAttribute('aria-label') || b.getAttribute('title') || b.textContent, 80);
      if (b.tagName === 'SUMMARY')
        return track('toggled_details', {label: lbl, open: !b.parentNode.open});
      return track('clicked_button', {label: lbl, id: b.id || '', area: area(b)});
    }
  }, true);
  document.addEventListener('change', function (e) {
    var el = e.target; if (!el || !el.name && !el.id) return;
    if (el.type === 'email' || el.type === 'password' || el.type === 'hidden' || el.type === 'text' || el.type === 'search') return;
    track('changed_filter', {field: el.name || el.id, value: cut(el.value, 100),
      checked: el.type === 'checkbox' || el.type === 'radio' ? el.checked : null});
  }, true);
  var typing = null;
  document.addEventListener('input', function (e) {
    var el = e.target;
    if (!el || (el.type !== 'search' && el.type !== 'text') || el.closest('#sf, .nav-search, .signup')) return;
    clearTimeout(typing);
    typing = setTimeout(function () {
      if (el.value.trim()) track('filtered_list', {field: el.name || el.id || '', query: cut(el.value, 200)});
    }, 1200);
  }, true);
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (f.closest('.signup')) return track('requested_newsletter_signup', {});
    if (f.classList.contains('nav-search'))
      return track('submitted_site_search', {query: cut(f.q && f.q.value, 200)});
    if (f.id === 'sf') return;   // the search page logs `searched` with its results
    track('submitted_form', {form: f.id || f.className || '', action: cut(f.getAttribute('action'), 200)});
  }, true);
  document.addEventListener('copy', function () {
    var s = String(getSelection() || '');
    if (s) track('copied_text', {chars: s.length});
  });
  addEventListener('beforeprint', function () { track('printed_page', {}); });
})();
"""


# Five named places plus the header search (design brief, 2026-10-24). The
# URLs stay as they were; only "Authors" is relabelled "Researchers".
NAV_ITEMS = [
    ("Questions", "index.html#h-questions", "debate"),
    ("Research", "research/", "research"),
    ("News", "news/", "news"),
    ("Researchers", "authors/", "authors"),
    ("About", "about/", "about"),
]


def nav_html(active, root):
    items = []
    for label, href, key in NAV_ITEMS:
        on = key == active
        items.append(f'<a class="item{" on" if on else ""}" href="{root}/{href}"'
                     f'{" aria-current=" + chr(34) + "page" + chr(34) if on else ""}>{label}</a>')
    return (
        '<nav class="site-nav"><div class="row">'
        f'<a class="brand" href="{root}/index.html" title="AI &amp; the Economy — a field guide">✊ AI &amp; the Economy</a>'
        f'<div class="items" id="site-menu">{"".join(items)}{search_form_html(root)}</div>'
        f'<a class="nav-mobile-search" href="{root}/search/">Search</a>'
        '<button class="nav-toggle" aria-expanded="false" aria-controls="site-menu" '
        'onclick="__toggleNav(this)">Menu</button>'
        '<noscript><style>.site-nav .items{display:flex!important}'
        '.site-nav .nav-toggle{display:none!important}</style></noscript>'
        "</div></nav>"
    )


def search_form_html(root):
    return (f'<form class="nav-search" role="search" action="{root}/search/">'
            '<input type="search" name="q" placeholder="Search the guide" '
            'aria-label="Search the guide" autocomplete="off"></form>')


def signup_html(heading="Get the weekly briefing"):
    """Newsletter signup (double opt-in, handled by the Convex backend).
    Works without JS as a plain form post; with JS it answers inline."""
    if not BACKEND_URL:
        return ""
    return f"""<section class="signup" id="newsletter">
<h2>{esc(heading)}</h2>
<p>One email a week: the new research, news and coded positions, with a short
AI-written overview. Confirm by email; unsubscribe in one click.</p>
<form method="post" action="{BACKEND_URL}/newsletter/subscribe" onsubmit="return __subscribe(this)">
<input type="email" name="email" required placeholder="you@example.org" aria-label="Email address">
<input type="text" name="website" tabindex="-1" autocomplete="off" class="hp" aria-hidden="true">
<button type="submit">Subscribe</button>
<span class="msg small" role="status"></span>
</form>
<script>
function __subscribe(f){{
  var m=f.querySelector('.msg'),b=f.querySelector('button');b.disabled=true;m.textContent='Sending…';
  fetch(f.action,{{method:'POST',headers:{{'Content-Type':'application/json'}},
    body:JSON.stringify({{email:f.email.value,website:f.website.value}})}})
  .then(function(r){{return r.json()}}).then(function(r){{
    m.textContent=r.ok?'Check your inbox for a confirmation link.':
      (r.error==='rate_limited'?'Too many attempts; try again later.':'Please enter a valid email address.');
    if(r.ok)f.email.value='';
  }}).catch(function(){{m.textContent='Something went wrong; try again later.'}})
  .finally(function(){{b.disabled=false}});
  return false;
}}
</script>
</section>"""


def analytics_html():
    if not POSTHOG_KEY:
        return ""
    cfg = embed_json({"key": POSTHOG_KEY, "host": POSTHOG_HOST})
    return f"\n<script>{ANALYTICS_JS % cfg}</script>"


def analytics_about_html():
    if not POSTHOG_KEY:
        return ""
    return """
<h2 id="analytics">Usage statistics</h2>
<p>To learn which pages and sources people use, the site logs anonymous
activity (pages viewed, links and buttons clicked, searches, downloads) with
<a href="https://posthog.com">PostHog</a>. There are no cookies and no profiles: your browser
gets a random id, and nothing you type into a form is recorded except search words. If your
browser sends Do Not Track or Global Privacy Control, nothing is logged at all.</p>
"""


def footer_html(root):
    """One quiet row of at most six links (design brief, 2026-10-24). The
    weekly email and the RSS feed are served by the backend, so only with it."""
    links = [(f"{root}/about/#ai-labels", "AI-written summaries are labelled"),
             (f"{root}/about/", "How this guide works")]
    if BACKEND_URL:
        links += [(f"{root}/index.html#newsletter", "Weekly email"), (esc(feed_url()), "RSS")]
    links.append(("https://github.com/bob-rietveld/wemustactnow", "Source code"))
    return ('<footer><ul>' + "".join(f'<li><a href="{h}">{t}</a></li>' for h, t in links)
            + '</ul></footer>')


def page(title, active, body, root=".."):
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<link rel="icon" href="{FAVICON}">{f'{chr(10)}<link rel="alternate" type="application/rss+xml" title="AI &amp; the Economy" href="{esc(feed_url())}">' if BACKEND_URL else ""}
<style id="site-style">{BASE_CSS}
{(Path(__file__).parent / "ux.css").read_text()}</style>
<script>{NAV_JS}</script>{analytics_html()}
<body data-section="{esc(active or '')}">
<a class="ux-skip" href="#main">Skip to content</a>
{nav_html(active, root)}
<div class="wrap">
<main id="main" tabindex="-1">
{body}
</main>
{footer_html(root)}
</div>
{ux.scripts(root)}
</body>
</html>
"""


# ------------------------------------------------------------- markdown ---

INLINE_RULES = [
    (re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)"), r'<a href="\2">\1</a>'),
    (re.compile(r"\*\*([^*]+)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)"), r"<em>\1</em>"),
]


def md_inline(text):
    out = esc(text)
    for rx, repl in INLINE_RULES:
        out = rx.sub(repl, out)
    return out


def md_to_html(text):
    """Small converter for the markdown subset the digests use:
    #/##/####-headings, blockquotes, lists, hr, bold/italic/links."""
    lines = text.split("\n")
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        m = re.match(r"(#{1,6})\s+(.*)", stripped)
        if m:
            level = len(m.group(1))
            out.append(f"<h{level}>{md_inline(m.group(2))}</h{level}>")
            i += 1
            continue
        if stripped in ("---", "***"):
            out.append("<hr>")
            i += 1
            continue
        if stripped.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            out.append("<blockquote><p>" + md_inline(" ".join(quote)) + "</p></blockquote>")
            continue
        if re.match(r"[-*]\s+", stripped):
            items = []
            while i < len(lines) and re.match(r"[-*]\s+", lines[i].strip()):
                items.append("<li>" + md_inline(re.sub(r"^[-*]\s+", "", lines[i].strip())) + "</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not re.match(r"(#{1,6}\s|>|[-*]\s|---$)", lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        out.append("<p>" + md_inline(" ".join(para)) + "</p>")
    return "\n".join(out)


# ------------------------------------------------------------- sections ---


def publication_meta(p):
    vt, _, _ = venue_type(p.get("source"), p.get("venue"))
    labels = {"working-paper": "Working paper", "preprint": "Preprint", "lab-research": "Institute report or article",
              "industry-report": "Report or commentary", "journal": "Journal publication",
              "conference": "Conference publication", "book": "Book", "registry": "Registry", "unknown": "Publication type unknown"}
    review = "Not peer reviewed" if vt in ("working-paper", "preprint", "lab-research") else "Peer-review status not verified"
    return labels.get(vt, "Publication"), review


def build_research(papers, slugs):
    questions = item_questions()
    records = []
    for p in sorted(papers, key=lambda p: -(p.get("score") or 0)):
        publication, review = publication_meta(p)
        records.append({"id": p["key"], "title": p.get("title") or "", "href": "p/" + slugs[p["key"]] + "/",
                        "authors": ", ".join(a.get("name", "") for a in (p.get("authors") or [])[:3]),
                        "date": p.get("date") or "", "source": source_name(paper_source(p), venue=True),
                        "theme": p.get("theme") or "Other", "questions": questions.get(("paper", p["key"]), []),
                        "summary": p.get("summary") or "", "abstract": p.get("abstract") or "",
                        "citations": p.get("cited_by") or 0, "publication": publication, "review": review})
    d = OUT / "research"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(page("Research · AI & the Economy", "research",
        discovery.browser(records, "paper", LIST_JS)), encoding="utf-8")


# Static "how to read this kind of study" copy per explainer method type —
# editorial framing owned by the builder, not the AI-authored records.
METHOD_NOTES = {
    "theory": "A theoretical model — its value is the mechanism it isolates; "
              "ask whether the assumptions fit the real economy.",
    "experiment": "Measures a causal effect in a controlled or randomized "
                  "setting — strong internal validity; ask how far it generalizes.",
    "observational": "Analysis of real-world firm, worker, or market data — "
                     "realistic settings; causal claims depend on the identification strategy.",
    "macro-projection": "A model-based scenario, not a measurement — "
                        "assumptions drive the range; compare against other projections.",
    "survey": "Self-reported data from firms or individuals — good for "
              "perceptions and adoption; answers can differ from behavior.",
    "review": "A synthesis of existing studies — breadth over novelty; "
              "quality depends on what it includes and excludes.",
    "policy-analysis": "Analysis of policy options or impacts — check the "
                       "stated assumptions; normative choices can shape conclusions.",
    "dataset-or-tool": "Introduces data or methods others build on — its "
                       "impact shows up in the studies that use it.",
    "commentary": "An argued position by researchers — informed opinion "
                  "rather than new evidence.",
    "other": "Doesn't fit the standard method categories — see the abstract "
             "for how the study works.",
}


def _ordinal(n):
    n = int(n)
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _citation_strip_svg(cited, cohort):
    """This paper's citations vs its same-year cohort in this collection.
    sqrt scale so the long tail doesn't crush the low end."""
    mx = max(cohort) or 1

    def x(v):
        return 30 + 540 * ((v / mx) ** 0.5)

    med = _median(cohort) or 0
    med_mark = ""
    if med > 0:  # at zero it would just overlap the axis origin label
        med_mark = (f'<line x1="{x(med):.0f}" y1="24" x2="{x(med):.0f}" y2="44" '
                    'stroke="currentColor" stroke-width="1.5"/>'
                    f'<text x="{x(med):.0f}" y="59" font-size="11" fill="currentColor" '
                    f'text-anchor="middle">median {med:g}</text>')
    plural = "" if cited == 1 else "s"
    return f"""<svg class="svg-chart" viewBox="0 0 600 62" role="img"
  aria-label="{cited} citation{plural}, cohort median {med:g}">
  <line x1="30" y1="34" x2="570" y2="34" stroke="var(--grid)" stroke-width="2"/>
  {med_mark}
  <circle cx="{x(cited):.0f}" cy="34" r="6" fill="var(--accent)"/>
  <text x="{x(cited):.0f}" y="14" font-size="11.5" font-weight="600" fill="var(--accent)"
    text-anchor="middle">this paper: {cited}</text>
  <text x="30" y="59" font-size="11" fill="currentColor">0</text>
  <text x="570" y="59" font-size="11" fill="currentColor" text-anchor="end">{mx}</text>
</svg>"""


def _timeline_svg(pub_year, collected_year, now_year):
    y0 = min(pub_year, now_year - 6)
    span = (now_year - y0) or 1

    def x(y):
        return 30 + 540 * ((y - y0) / span)

    ticks = []
    step = 1 if span <= 10 else 2
    for y in range(y0, now_year + 1, step):
        ticks.append(f'<line x1="{x(y):.0f}" y1="30" x2="{x(y):.0f}" y2="36" '
                     'stroke="var(--grid)" stroke-width="1"/>'
                     f'<text x="{x(y):.0f}" y="52" font-size="11" fill="currentColor" '
                     f'text-anchor="middle">{y}</text>')
    collected = ""
    if collected_year and collected_year != pub_year:
        collected = (f'<rect x="{x(collected_year) - 4:.0f}" y="29" width="8" height="8" '
                     'fill="none" stroke="currentColor" stroke-width="1.5"/>')
    return f"""<svg class="svg-chart" viewBox="0 0 600 56" role="img"
  aria-label="published {pub_year}">
  <line x1="30" y1="33" x2="570" y2="33" stroke="var(--grid)" stroke-width="2"/>
  {''.join(ticks)}
  {collected}
  <circle cx="{x(pub_year):.0f}" cy="33" r="6" fill="var(--accent)"/>
  <text x="{x(pub_year):.0f}" y="16" font-size="11.5" font-weight="600" fill="var(--accent)"
    text-anchor="middle">published</text>
</svg>"""


def build_paper_pages(papers, slugs, paper_explainers, project_refs):
    """One self-contained overview page per paper: a ~3-minute read built
    from data the store already holds (tier 0), upgraded with the
    AI-authored structured explainer when one exists (tier 1)."""
    root = "../../.."
    now_year = date.today().year
    today = date.today()

    # same-publication-year citation cohorts, openalex only (the one source
    # with citation counts)
    cohorts = {}
    for p in papers:
        if p.get("source") == "openalex":
            y = paper_year(p.get("date"))
            if y:
                cohorts.setdefault(y, []).append(p.get("cited_by") or 0)

    by_theme = {}
    for p in papers:
        by_theme.setdefault(p.get("theme") or "Other", []).append(p)

    for p in papers:
        key = p.get("key")
        slug = slugs.get(key)
        if not slug:
            continue
        title = p.get("title") or key
        url = p.get("url") or ""
        vt, vt_label, vt_note = venue_type(p.get("source"), p.get("venue"))
        year = paper_year(p.get("date"))

        authors = []
        for a in (p.get("authors") or [])[:10]:
            name = a.get("name") or ""
            author_label = esc(name)
            author_path = ux.author_path(name)
            authors.append(f'<a href="{root}/{author_path}">{author_label}</a>' if author_path else author_label)
        more_authors = max(len(p.get("authors") or []) - 10, 0)
        author_line = ", ".join(authors) + (f" +{more_authors} more" if more_authors else "")

        # --- at a glance -----------------------------------------------
        age = ""
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(p.get("date") or ""))
        if m:
            months = max((today - date(*map(int, m.groups()))).days // 30, 0)
            age = f"{months} months ago" if months >= 2 else "recently"
        elif year:
            age = f"in {year}"
        cited = p.get("cited_by") or 0
        # type and theme are already said in words; these two add to them
        facts = [
            ("Published", f"{year or 'unknown'}" + (f" ({age})" if age and age != f"in {year}" else "")),
            ("Citations", f"{cited} (OpenAlex)" if p.get("source") == "openalex"
             else "Not recorded for this source"),
        ]
        facts_html = '<dl class="facts">' + "".join(
            f'<dt>{esc(k)}</dt><dd>{esc(v)}</dd>' for k, v in facts) + "</dl>"

        # --- tier 1: structured explainer ------------------------------
        ex = paper_explainers.get(key)
        if ex:
            steps = [("1", "The question", ex.get("question") or ""),
                     ("2", "The approach", ex.get("approach") or ""),
                     ("3", "The findings", ex.get("findings") or "")]
            step_html = f'<div class="connector"></div>'.join(
                f'<div class="path-step"><div class="n">{n}</div><div>'
                f'<div class="t">{t}</div><div class="why">{esc(txt)}</div></div></div>'
                for n, t, txt in steps)
            mt = ex.get("method_type") or "other"
            explainer_html = f"""
<h2>The paper in three steps {ai_chip(root)}</h2>
<p class="small muted">Written by an AI agent from the paper's abstract, which is the
primary source and is quoted below.</p>
<div class="storyboard">{step_html}</div>
<p class="small muted lede">How to read it: {esc(mt)}.
{esc(METHOD_NOTES.get(mt, METHOD_NOTES["other"]))}</p>
<h2>Limitations and counterpoints {ai_chip(root)}</h2>
<p class="lede">{esc(ex.get("limitations") or "")}</p>
"""
        else:
            explainer_html = ""

        # --- citations in context --------------------------------------
        cites_html = ""
        if p.get("source") == "openalex" and year:
            cohort = cohorts.get(year) or []
            if len(cohort) >= 8 and cited > 0:
                pct = 100.0 * sum(1 for c in cohort if c <= cited) / len(cohort)
                cites_html = f"""
<h2>Citations in context</h2>
{_citation_strip_svg(cited, cohort)}
<p class="small muted">{cited} citation{'' if cited == 1 else 's'} — {_ordinal(round(pct))}
percentile among the {len(cohort)} indexed papers from {year} in this collection.
Citation counts favor older papers; this compares only same-year papers here,
not the whole literature.</p>"""
            else:
                cites_html = (f'<p class="small muted">{cited} citation'
                              f'{"" if cited == 1 else "s"} recorded by OpenAlex — too few '
                              f'{year} papers in this collection for a fair comparison.</p>')
        elif p.get("source") in ("arxiv", "nber", "lab"):
            cites_html = ('<p class="small muted">Citation counts come from OpenAlex; '
                          'none are recorded for this source — absence of a count is '
                          'not absence of citations.</p>')

        timeline_html = ""
        if year:
            collected_year = paper_year(p.get("collected"))
            timeline_html = _timeline_svg(year, collected_year, now_year)
            if collected_year and collected_year != year:
                timeline_html += (f'<p class="small muted">□ added to this collection '
                                  f'in {collected_year}.</p>')

        # --- debate relevance ------------------------------------------
        claim_html = ""
        claim = THEME_CLAIM.get(p.get("theme"))
        if claim:
            claim_html = (f'<p class="lede">Explore the related question: '
                          f'<a href="{root}/debate/{claim}/">{esc(CLAIM_QUESTIONS[claim])}</a></p>')

        seed_html = ""
        if p.get("seed_authors") or p.get("seed_institutions"):
            bits = []
            if p.get("seed_authors"):
                bits.append(esc(", ".join(p["seed_authors"])) +
                            " signed the wemustactnow.ai letter")
            if p.get("seed_institutions"):
                bits.append("author affiliation matches seed institution"
                            + ("s" if len(p["seed_institutions"]) > 1 else "")
                            + " " + esc(", ".join(p["seed_institutions"])))
            seed_html = ('<p class="small muted">' + " · ".join(bits) +
                         ' — part of why this paper is in the collection.</p>')

        refs_html = ""
        refs = project_refs.get(key) or []
        if refs:
            items = "".join(f'<li><a href="{root}/{href}">{esc(label)}</a></li>'
                            for label, href in refs)
            refs_html = (f'<h2>Cited elsewhere in this guide</h2>'
                         f'<ul class="latest">{items}</ul>')

        related = [r for r in by_theme.get(p.get("theme") or "Other", [])
                   if r.get("key") != key]
        related.sort(key=lambda r: -(r.get("score") or 0))
        rel_items = "".join(
            f'<li><a href="../{slugs[r["key"]]}/">{esc(r.get("title") or "")}</a><br>'
            f'<span class="small muted">{esc(paper_source(r))}'
            f'{" · " + str(paper_year(r.get("date"))) if paper_year(r.get("date")) else ""}</span></li>'
            for r in related[:4] if r.get("key") in slugs)
        related_html = (f'<h2>More on this topic</h2><p class="small muted">Related by theme, not necessarily by method or conclusion.</p>'
                        f'<ul class="latest">{rel_items}</ul>') if rel_items else ""

        summary_html = ""
        if p.get("summary"):
            summary_html = (f'<h2>Key takeaway {ai_chip(root)}</h2>'
                            f'<p>{esc(p["summary"])}</p>')
        abstract_html = ""
        if p.get("abstract"):
            abstract_label = 'Source excerpt' if p.get('source') in ('lab', 'manual') else 'Abstract'
            abstract_html = f'<h2>{abstract_label}</h2><p class="lede">{esc(p["abstract"])}</p>'

        flags = [x for x in ("Open access" if p.get("open_access") else "",
                             "Not peer reviewed" if vt == "lab-research" else "") if x]
        flags_html = "".join(f'<span class="small muted">{f}</span>' for f in flags)
        read_link = (f'<p class="actions"><a class="ux-primary" href="{esc(url)}" '
                     f'target="_blank" rel="noopener">Read original source</a>{flags_html}</p>'
                     if url else (f'<p class="actions">{flags_html}</p>' if flags else ""))

        body = f"""
<p class="back"><a href="../../">Research</a></p>
<h1>{esc(title)}</h1>
<p class="sub">{' · '.join(x for x in (author_line, esc(p.get('venue') or ''), esc(fmt_date(p.get('date')))) if x)}</p>
{read_link}
{claim_html}
{summary_html}
{explainer_html}
{abstract_html}
<h2>About this publication</h2>
<p class="lede"><strong>{esc(vt_label)}.</strong> {esc(vt_note)}</p>
{facts_html}{cites_html}{timeline_html}{seed_html}
{refs_html}
{related_html}
<p class="small muted">Overview assembled automatically from collected metadata.
<a href="{root}/about/">How this site is built</a>.</p>
"""
        pd = OUT / "research" / "p" / slug
        pd.mkdir(parents=True, exist_ok=True)
        (pd / "index.html").write_text(
            page(f"{title} · AI & the Economy", "research", body, root=root),
            encoding="utf-8")


def build_news(articles):
    questions = item_questions()
    records = []
    for a in sorted(articles, key=lambda a: -(a.get("score") or 0)):
        records.append({"id": a["key"], "title": a.get("title") or "", "href": a.get("url") or "",
                        "source": source_name(a.get("show") or a.get("outlet")), "date": a.get("date") or "",
                        "questions": questions.get(("news", a["key"]), []), "summary": a.get("summary") or "",
                        "abstract": a.get("description") or "", "region": {"us":"US", "eu":"EU", "global":"Global"}.get(a.get("region"), "Global"),
                        "kind": "Podcast" if a.get("kind") == "podcast" else "Article"})
    d = OUT / "news"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(page("News · AI & the Economy", "news",
        discovery.browser(records, "news", LIST_JS)), encoding="utf-8")


# Display names for publishers whose raw outlet/venue strings are domains,
# lowercase, or long-winded. Keys are casefolded raw strings (or prefixes,
# see source_name); anything not listed is title-cased if all-lowercase.
SOURCE_ALIASES = {
    "theguardian.com": "The Guardian", "theverge.com": "The Verge",
    "techcrunch.com": "TechCrunch", "politico.eu": "Politico Europe",
    "bloomberg.com": "Bloomberg", "euronews.com": "Euronews", "pymnts.com": "PYMNTS",
    "aol.com": "AOL", "investing.com": "Investing.com", "asktraders.com": "AskTraders",
    "blackengineer.com": "Black Engineer", "eu.36kr.com": "36Kr Europe",
    "farms.com": "Farms.com", "thecurrentga.org": "The Current (Georgia)",
    "cnbc": "CNBC", "cnbc tv18": "CNBC-TV18", "cnn": "CNN", "cio": "CIO", "iapp": "IAPP",
    "wpec": "WPEC", "ktnv las vegas": "KTNV Las Vegas", "hr news": "HR News",
    "it pro": "IT Pro", "ms now": "MS NOW", "ein presswire": "EIN Presswire",
    "ppc land": "PPC Land", "cfo dive": "CFO Dive", "fbc news": "FBC News",
    "ct mirror": "CT Mirror", "odi: think change": "ODI", "chinadailyhk": "China Daily",
    "china daily global edition": "China Daily", "chosunbiz": "ChosunBiz",
    "dailynewsegypt": "Daily News Egypt", "koreatechdesk": "KoreaTechDesk",
    "fedscoop": "FedScoop", "siliconindia": "SiliconIndia", "opentools": "OpenTools",
    "informationweek": "InformationWeek", "indexbox": "IndexBox", "tradingview": "TradingView",
    "stocktwits": "Stocktwits", "lawsites": "LawSites", "mediapost": "MediaPost",
    "abc news & headlines – australian broadcasting corporation": "ABC News (Australia)",
    "the world economic forum": "World Economic Forum", "time magazine": "TIME",
    "u.s. news - money": "U.S. News & World Report",
    "the journal news | lohud.com": "The Journal News",
    "federal reserve bank of st. louis": "Federal Reserve Bank of St. Louis",
    "odd lots": "Odd Lots",
    # research venues
    "arxiv (cornell university)": "arXiv", "nber working papers": "NBER",
    "national bureau of economic research": "NBER",
    "ssrn electronic journal": "SSRN", "oecd artificial intelligence papers": "OECD",
    "working paper (federal reserve bank of san francisco conference)":
        "Federal Reserve Bank of San Francisco",
    "goldman sachs global economics analyst": "Goldman Sachs",
}
# Venue prefixes that name the publisher (the rest is the series or issue).
SOURCE_PREFIXES = {"nber working paper": "NBER", "oecd ": "OECD", "imf ": "IMF", "ecb ": "European Central Bank",
                   "zenodo": "Zenodo", "doaj": "DOAJ"}
SMALL_WORDS = {"a", "an", "and", "of", "the", "for", "in", "on", "to", "at", "&"}


def source_name(raw, venue=False):
    """Normalise an outlet/venue/lab string to one display name, so
    'anthropic' (news) and 'Anthropic' (lab paper) land under one source."""
    raw = re.sub(r"\s+", " ", (raw or "").strip())
    if not raw:
        return ""
    if re.match(r"(?i)https?://", raw):  # an outlet recorded as its URL
        raw = re.sub(r"(?i)^https?://(www\.)?", "", raw).split("/")[0]
    key = raw.casefold().removeprefix("www.")
    if key in SOURCE_ALIASES:
        return SOURCE_ALIASES[key]
    if venue:
        for pre, name in SOURCE_PREFIXES.items():
            if key.startswith(pre):
                return name
        # "Marginal Revolution (blog)" → "Marginal Revolution"
        raw = re.sub(r"\s*\([^)]*\)\s*$", "", raw) or raw
    if raw == raw.lower() and re.search(r"[a-z]", raw):
        words = raw.split(" ")
        raw = " ".join(w if (i and w in SMALL_WORDS) else w[:1].upper() + w[1:]
                       for i, w in enumerate(words))
    return raw


def paper_source(p):
    if p.get("lab"):
        return source_name(p["lab"])
    src = p.get("source")
    if src == "arxiv":
        return "arXiv"
    if src == "nber":
        return "NBER"
    return source_name(p.get("venue"), venue=True) or "Venue not recorded"


# Source categories (the keys item_sources emits). The sync sends each
# published record's source, category and debate questions to Convex
# (scripts/convex_sync.py), so the RSS feeds (convex/feeds.ts) filter on them.
# The /sources/ pages that showed them were cut on 2026-10-24 (redirects).
SOURCE_CATEGORIES = {
    "labs": "AI labs",
    "research": "Journals and working papers",
    "news": "News outlets",
    "newsletters": "Newsletters",
    "podcasts": "Podcasts",
}


def source_slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or "source"


def news_source(a):
    return source_name(a.get("show") or a.get("outlet")) or "Outlet not recorded"


def item_sources(papers, news):
    """{("paper" | "news", key): (source name, slug, category)} for every item.
    A source sits in one category: AI labs whenever it publishes lab research
    here (its news coverage files under it too), else its items' usual kind."""
    raw = {}
    for p in papers:
        raw[("paper", p.get("key"))] = (paper_source(p), "labs" if p.get("lab") else "research")
    for a in news:
        sid = str(a.get("source_id") or "")
        cat = ("podcasts" if a.get("kind") == "podcast"
               else "newsletters" if sid.startswith("rss:substack-") else "news")
        raw[("news", a.get("key"))] = (news_source(a), cat)
    counts, names = defaultdict(lambda: defaultdict(int)), {}
    for name, cat in raw.values():
        counts[name.casefold()][cat] += 1
        names.setdefault(name.casefold(), name)
    cats = {k: "labs" if c.get("labs") else max(c, key=lambda x: (c[x], x == "research"))
            for k, c in counts.items()}
    slugs, used = {}, set()
    for k in sorted(names, key=lambda k: (-sum(counts[k].values()), k)):
        s = base = source_slug(names[k])
        i = 2
        while s in used or s == "rss":
            s, i = f"{base}-{i}", i + 1
        used.add(s)
        slugs[k] = s
    return {item: (names[n.casefold()], slugs[n.casefold()], cats[n.casefold()])
            for item, (n, _) in raw.items()}


def item_questions():
    """{("paper" | "news", key): [debate question keys]} from the latest
    debate-scoped Claude screen, or Jev's where Claude has none (benchmarks and
    cited papers publish without a screen)."""
    import debate
    out = {}
    for kind, mod in (("paper", assess), ("news", news_assess)):
        claude = debate.latest_scoped(load_optional_jsonl(mod.SCREENS))
        jev = debate.latest_scoped(load_optional_jsonl(mod.JEV_SCREENS))
        for key in set(claude) | set(jev):
            qs = (claude.get(key) or {}).get("questions") or (jev.get(key) or {}).get("questions") or []
            out[(kind, key)] = [q for q in debate.QUESTIONS if q in qs]
    # Cited benchmark papers can publish without a scoped screen. Include
    # their explicit editorial question links, never a theme-derived stance.
    notes = latest_by(load_optional_jsonl(ROOT / "content/data/claim_notes.jsonl"), "claim")
    for question, note in notes.items():
        if question not in CLAIM_QUESTIONS:
            continue
        for ref in note.get("sources") or []:
            key = ref.get("paper_key")
            if key:
                values = out.setdefault(("paper", key), [])
                if question not in values:
                    values.append(question)
    return out


def feed_url(**params):
    q = urllib.parse.urlencode({k: v for k, v in params.items() if v})
    return f"{BACKEND_URL}/rss" + (f"?{q}" if q else "")


def removed_source_paths(papers, news):
    """Every /sources/<slug>/ page the old build_sources wrote (one per source,
    plus its NBER/OECD issue aliases), so redirect stubs overwrite them on a
    static host that keeps old files (Render does)."""
    slugs = {slug for _, slug, _ in item_sources(papers, news).values()}
    for paper in papers:
        raw = paper.get("venue") or ""
        if re.match(r"(?i)^(nber working paper \d|oecd )", raw):
            slugs.add(source_slug(raw))
    return sorted(f"sources/{s}" for s in slugs)


# Raw store copies an older build published under data/ (with internal
# scores). A static host keeps serving files an earlier deploy wrote (Render
# does), so every build overwrites them with empty files.
STALE_DATA_FILES = [
    "signatures.jsonl", "signatures.json", "signatures.csv", "history.csv",
    "papers.jsonl", "papers.json", "paper_explainers.jsonl", "articles.jsonl",
    "graph.json", "works.jsonl", "stances.jsonl", "people.jsonl",
    "glossary.jsonl", "explainers.jsonl", "paths.jsonl", "claim_notes.jsonl",
    "resources.jsonl",
]


def build_data():
    """data/ holds only the coded evidence table (the productivity charts cite
    it) and empty overwrites of stale raw stores; /data/ itself redirects."""
    d = OUT / "data"
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "research" / "paper" / "evidence_table.csv", d / "evidence_table.csv")
    for name in STALE_DATA_FILES:
        (d / name).write_text("", encoding="utf-8")


# ------------------------------------------------- field-guide sections ---
# Editorial stores (content/data/*.jsonl, network/data/people.jsonl) are
# append-only: the last record per key wins. Every page below renders fine
# when a store is missing or part-filled — the daily sessions fill them in.

CLAIMS_ORDER = ["productivity", "jobs", "inequality", "regulation", "pace"]

CLAIM_QUESTIONS = {
    "productivity": "Will AI actually boost productivity and growth?",
    "jobs": "Will AI destroy more jobs than it creates?",
    "inequality": "Will AI widen inequality?",
    "regulation": "Should governments act on AI now?",
    "pace": "How fast will the impact arrive?",
}

CLAIM_THEME = {
    "productivity": "Productivity & Firms",
    "jobs": "Labor & Work",
    "inequality": "Inequality & Society",
    "regulation": "Policy & Governance",
    "pace": "Growth & Macro",
}
THEME_CLAIM = {v: k for k, v in CLAIM_THEME.items()}

STANCE_ORDER = ["agree", "lean_agree", "mixed", "lean_disagree", "disagree"]
STANCE_LABELS = {
    "agree": "agrees", "lean_agree": "leans agree", "mixed": "it's complicated",
    "lean_disagree": "leans disagree", "disagree": "disagrees", "unknown": "unknown",
}


def stance_bar(counts, total=None):
    """Design-system StanceBar: a split bar (agree / it's complicated /
    disagree, leaning positions folded into their side) with a numbered,
    labelled legend. `counts` maps stance -> number; `total` adds the
    "of N" denominator."""
    agree = counts.get("agree", 0) + counts.get("lean_agree", 0)
    mixed = counts.get("mixed", 0)
    disagree = counts.get("disagree", 0) + counts.get("lean_disagree", 0)
    coded = agree + mixed + disagree
    if not coded:
        return '<p class="small muted">No positions coded yet.</p>'
    segs = [("agree", agree, "agree"), ("mixed", mixed, "it's complicated"),
            ("disagree", disagree, "disagree")]
    bar = "".join(f'<span class="{k}" style="flex:{n}"></span>' for k, n, _ in segs if n)
    legend = "".join(f'<span><i class="{k}"></i><b>{n}</b> {lbl}</span>' for k, n, lbl in segs)
    if total is not None:
        legend += f'<span class="of">{coded} of {total} coded</span>'
    label = f"{agree} agree, {mixed} it's complicated, {disagree} disagree"
    return (f'<div class="stance-bar"><div class="bar" role="img" aria-label="{label}">{bar}</div>'
            f'<div class="legend">{legend}</div></div>')


STRAND_LABELS = {
    "theory-foundational": "Theory",
    "micro-experimental": "Lab & field experiments",
    "micro-observational": "Firm & worker data",
    "macro-projection": "Macro projections",
}


def load_optional_jsonl(path):
    return load_jsonl(path)


def latest_by(records, *keys):
    """Append-only stores: the last record per key wins.
    Single key → plain-keyed dict; multiple keys → tuple-keyed."""
    out = {}
    for r in records:
        k = r.get(keys[0]) if len(keys) == 1 else tuple(r.get(k) for k in keys)
        out[k] = r
    return out


CUT_SECTIONS = ("start", "learn", "resources", "briefing", "digests", "letter",
                "dashboard", "signatures", "network", "authors/network", "paper",
                "sources", "agents", "data/api")


def root_links(html_text, root):
    """Editorial markdown writes internal links site-root-relative
    (e.g. debate/jobs/ or people/<id>/); resolve them for the rendering
    page's depth. Links into sections the site no longer has are unwrapped
    to plain text. External, anchor, and already-relative links pass
    through untouched."""
    html_text = re.sub(
        r'<a href="(?:%s)(?:/[^"]*)?">(.*?)</a>' % "|".join(CUT_SECTIONS), r"\1", html_text)
    def fix(m):
        url = m.group(1)
        # profiles moved from people/ to authors/
        url = re.sub(r"^people/", "authors/", url)
        if url.startswith(("http://", "https://", "#", "mailto:", "../", "./", "/", "data:")):
            return m.group(0)
        return f'href="{root}/{url}"'
    return re.sub(r'href="([^"]*)"', fix, html_text)


def emd(text, root):
    """Editorial markdown block → HTML with root-resolved internal links."""
    return root_links(md_to_html(text or ""), root)


def einline(text, root):
    """Editorial inline markdown → HTML with root-resolved internal links."""
    return root_links(md_inline(text or ""), root)


def ai_chip(root=".."):
    return (f'<a class="ai-chip" href="{root}/about/" '
            'title="Written by an AI agent, evidence-cited — see about &amp; methods">AI-written</a>')


def render_sources(sources, papers_by_key, heading="Sources"):
    items = []
    for s in sources or []:
        if not isinstance(s, dict):
            continue
        if "paper_key" in s:
            p = papers_by_key.get(s["paper_key"])
            if p:
                url = p.get("url") or ""
                title = p.get("title") or s["paper_key"]
                items.append(f'<li><a href="{esc(url)}">{esc(title)}</a></li>' if url
                             else f"<li>{esc(title)}</li>")
            else:
                items.append(f"<li>{esc(s['paper_key'])}</li>")
        elif "quote" in s:
            quote, url = s.get("quote") or "", s.get("url") or ""
            link = f' — <a href="{esc(url)}">source</a>' if url else ""
            items.append(f"<li>“{esc(quote)}”{link}</li>")
        elif "url" in s:
            items.append(f'<li><a href="{esc(s["url"])}">{esc(s.get("title") or s["url"])}</a></li>')
    if not items:
        return ""
    return (f'<div class="cites" data-cited-sources><p class="label">{esc(heading)}</p>'
            f'<ol>{"".join(items)}</ol></div>')


def load_evidence_rows():
    path = ROOT / "research" / "paper" / "evidence_table.csv"
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        # withdrawn studies stay in the living paper's table for the record
        # but are never shown as evidence
        return [r for r in csv.DictReader(f) if r.get("publication_status") != "withdrawn"]


def build_project_refs(claim_notes, stance_latest, graph):
    """Reverse index {paper_key: [(label, site-root-relative href)]} of every
    place this guide cites a paper — shown on its overview page."""
    refs = {}
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}

    def add(source, label, href):
        if not isinstance(source, list):
            return
        for s in source:
            if isinstance(s, dict) and s.get("paper_key"):
                entry = (label, href)
                if entry not in refs.setdefault(s["paper_key"], []):
                    refs[s["paper_key"]].append(entry)

    for c, note in claim_notes.items():
        if c in CLAIM_QUESTIONS:
            add(note.get("sources"), f"State of the debate: {CLAIM_QUESTIONS[c]}",
                f"debate/{c}/")
    for (aid, c), r in stance_latest.items():
        if c in CLAIM_QUESTIONS:
            name = (nodes.get(aid) or {}).get("name") or aid
            add(r.get("evidence"), f"Evidence for {name}'s position on "
                f"“{CLAIM_QUESTIONS[c]}”", f"debate/{c}/")
    return refs


def _median(vals):
    s = sorted(vals)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _floats(rows, field):
    out = []
    for r in rows:
        try:
            out.append(float(r.get(field) or ""))
        except ValueError:
            pass
    return out


def reuse_about_html():
    """One short paragraph for the few who reuse the data (the Downloads and
    API & MCP pages were cut on 2026-10-24 and redirect here)."""
    if not BACKEND_URL:
        return ""
    return f"""
<h2 id="reuse">Reuse the data</h2>
<p>Everything published here can be followed or read by software, with the same AI-written
labels and source links: an <a href="{esc(feed_url())}">RSS feed</a> of every new paper and
news item, a read-only server for AI assistants at <code>{BACKEND_URL}/mcp</code>, and a
plain-text overview at <a href="../llms.txt">llms.txt</a>. No key needed.</p>

<h2>Newsletter and privacy</h2>
<p>The weekly briefing is sent with <a href="https://resend.com">Resend</a>. We
store only your email address, its confirmation status and dates, use it for nothing but the
briefing, and never share or publish it. Every email has a one-click unsubscribe link, and
unsubscribing stops all mail at once.</p>
{signup_html("Subscribe")}
"""


def build_about(sigs):
    d = OUT / "about"
    d.mkdir(parents=True, exist_ok=True)
    md_path = ROOT / "content" / "letter.md"
    letter = (md_to_html(md_path.read_text(encoding="utf-8")) if md_path.exists()
              else '<p class="muted">Letter text not collected yet.</p>')
    letter = re.sub(r"<h1>.*?</h1>", "", letter, count=1)
    active = [x for x in sigs if x.get("active", True)]
    countries = {x.get("country") for x in active if x.get("country") and x.get("country") != "Unknown"}
    body = f"""
<h1>About this site</h1>
<p class="sub">A neutral guide to the evidence on AI's economic impact, grown out of
tracking the <a href="https://wemustactnow.ai">wemustactnow.ai</a> open letter. Not
affiliated with the letter's organizers. It takes no position on whether any claim is right.</p>

<h2>The letter</h2>
<p class="small muted">{len(active):,} signatures from {len(countries)} countries, tracked
daily. Its signatories' universities and names seed the research collection.</p>
<div class="md">{letter}</div>

<h2>Where the data comes from</h2>
<p>Papers are collected daily from OpenAlex, arXiv, NBER, and the economic
reports and blog posts of AI labs and research institutes (such as Anthropic, OpenAI,
Google, Ai2 and Stanford HAI). Lab and institute items are not peer reviewed and are
labeled that way on every listing; news from geo-targeted news search and public RSS feeds. Each paper
and article is evaluated before it is published here, so the site shows a curated subset
of what is collected. Researcher positions are coded from the co-authorship network around
the letter's signatories.</p>

<h2 id="ai-labels">How the AI is used — and labeled</h2>
<p>Collection scripts never call AI models. A scheduled AI agent (a Claude
session) runs the pipeline: it summarizes papers and news, codes researcher positions, and
writes the claim notes, profiles, and per-paper explainers. Everything it writes passes a
validating merge script before it can appear here, and is marked with an
<span class="ai-chip">AI-written</span> chip.</p>

<h2>Editorial rules</h2>
<ul>
<li><strong>Evidence-cited.</strong> Editorial records without sources are rejected at merge time.</li>
<li><strong>Documented positions only.</strong> A researcher's stance is coded solely from what
they have published or publicly said, always with a citation — never inferred from their
signature alone, and never a judgment about them as a person.</li>
<li><strong>Unknown by default.</strong> Absence of a coded position means we found no documented
evidence — it is not neutrality, and it is not agreement. Every stance display shows its
denominator.</li>
<li><strong>Append-only.</strong> Records are never silently rewritten; revisions append a new
dated record, so every change is in the <a
href="https://github.com/bob-rietveld/wemustactnow">public git history</a>.</li>
</ul>

{reuse_about_html()}
{analytics_about_html()}
<h2>Corrections</h2>
<p>If something about you or your work is wrong, please
<a href="https://github.com/bob-rietveld/wemustactnow/issues">open an issue</a> — corrections
are applied as new dated records, and the history stays auditable.</p>
"""
    (d / "index.html").write_text(
        page("About · AI & the Economy", "about", body), encoding="utf-8")


def claim_rows(root, claim_notes, stance_latest, graph):
    """The five debate claims as ruled rows: question, the note's first answer
    sentence, and the documented positions with their denominator. Shared by
    the home page and /debate/ so the claims look the same everywhere."""
    n_nodes = (graph or {}).get("stats", {}).get("nodes", 0)
    claim_texts = (graph or {}).get("claims", {})
    rows = []
    for c in CLAIMS_ORDER:
        note = claim_notes.get(c) or {}
        sentences = re.split(r"(?<=[.?!])\s+", note.get("summary_md") or "")
        lead = next((x for x in sentences if not x.endswith("?")), "")
        lead = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", lead).replace("**", "").replace("*", "")
        tally = {}
        for (aid, cl), r in stance_latest.items():
            if cl == c and r.get("stance") in STANCE_ORDER:
                tally[r["stance"]] = tally.get(r["stance"], 0) + 1
        rows.append(
            f'<a class="claim-row" href="{root}/debate/{c}/">'
            f'<span class="claim-text"><span class="label">{esc(c.title())}</span>'
            f'<span class="q">{esc(CLAIM_QUESTIONS[c])}</span>'
            f'<span class="a">{esc(lead or claim_texts.get(c, ""))}</span></span>'
            f'{stance_bar(tally, n_nodes or None)}</a>')
    return f'<div class="claim-rows">{"".join(rows)}</div>'


def build_debate(claim_notes, stance_latest, graph, papers, papers_by_key, evidence_rows, slugs,
                 datapoints=None, paper_stances=None):
    d = OUT / "debate"
    d.mkdir(parents=True, exist_ok=True)
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
    n_nodes = (graph or {}).get("stats", {}).get("nodes", len(nodes))
    claim_texts = (graph or {}).get("claims", {})

    def stances_for(claim):
        out = {s: [] for s in STANCE_ORDER}
        for (aid, cl), r in stance_latest.items():
            if cl == claim and r.get("stance") in out:
                out[r["stance"]].append((aid, r))
        return out

    # ---- per-claim pages
    for c in CLAIMS_ORDER:
        cd = d / c
        cd.mkdir(parents=True, exist_ok=True)
        note = claim_notes.get(c)
        groups = stances_for(c)
        coded = sum(len(v) for v in groups.values())

        note_html = ""
        if note:
            parts = []
            if note.get("agree_md"):
                parts.append(f'<h2 id="arguments">Why researchers support the claim</h2>'
                             f'<div class="md">{emd(note["agree_md"], "../..")}</div>')
            if note.get("disagree_md"):
                parts.append(f'<h2>Where views differ</h2>'
                             f'<div class="md">{emd(note["disagree_md"], "../..")}</div>')
            if note.get("open_questions_md"):
                parts.append(f'<h2>Open questions</h2>'
                             f'<div class="md">{emd(note["open_questions_md"], "../..")}</div>')
            parts.append(render_sources(note.get("sources"), papers_by_key))
            note_html = "".join(parts)

        vp_css, vp_charts, vp_sides = viewpoints.section(
            c, datapoints or {}, papers, paper_stances or {}, "../..", slugs, stance_bar, fmt_date,
            ai_chip("../.."))

        # who stands where
        # grouped by side (leaning positions with their side), firm first
        sides = [("Agree", ["agree", "lean_agree"]), ("It's complicated", ["mixed"]),
                 ("Disagree", ["disagree", "lean_disagree"])]
        who = []
        for side, keys in sides:
            members = [(st, aid, r) for st in keys
                       for aid, r in sorted(groups[st], key=lambda x: (nodes.get(x[0]) or {}).get("name") or x[0])]
            if not members:
                continue
            rows_ = []
            for st, aid, r in members:
                node = nodes.get(aid) or {}
                name = node.get("name") or aid
                person_dir = OUT / "authors" / aid
                name_html = (f'<a href="../../authors/{aid}/">{esc(name)}</a>'
                             if person_dir.exists() else esc(name))
                ev = render_sources(r.get("evidence"), papers_by_key, heading="Evidence")
                rows_.append(
                    f'<div class="paper"><p class="t">{name_html} '
                    f'<span class="stance-badge {st}">{STANCE_LABELS[st]}</span></p>'
                    f'<p class="meta">{esc(node.get("inst") or "")}</p>'
                    f'<p class="desc">{esc(r.get("rationale") or "")}</p>{ev}</div>')
            who.append(f'<h3>{side} <span class="muted">({len(members)})</span></h3>{"".join(rows_)}')
        who_html = "".join(who) or '<p class="muted">No positions coded for this claim yet.</p>'

        summary = emd((note or {}).get("summary_md"), "../..") or '<p>No synthesis is available yet. Explore the cited evidence below.</p>'
        starters = []
        published_by_key = {p["key"]: p for p in papers}
        for ref in (note or {}).get("sources") or []:
            key = ref.get("paper_key")
            paper = published_by_key.get(key)
            if not paper and ref.get("url"):
                paper = next((p for p in papers if p.get("url") == ref["url"]), None)
            if paper and paper["key"] not in {p["key"] for p in starters}:
                starters.append(paper)
        starting = ''.join(f'<li><a href="../../research/p/{slugs[p["key"]]}/">{esc(p.get("title") or "")}</a>'
                           f'<p class="small muted">Cited in this overview · {esc(paper_source(p))} · {esc(fmt_date(p.get("date")))}</p></li>' for p in starters[:3])
        reading = ('<section class="question-reading"><h2>Start with the cited research</h2><ul class="latest">' + starting + '</ul></section>') if starting else ''
        body = f"""
<p class="back"><a href="../../index.html#h-questions">All five questions</a></p>
<h1>{esc(CLAIM_QUESTIONS[c])}</h1>
<p class="sub">The claim, as coded: <em>“{esc(claim_texts.get(c, c))}”</em></p>
<style>{vp_css}</style>
<section class="question-answer"><h2>The short answer {ai_chip("../..")}</h2>{summary}
<p class="small muted">A synthesis of the cited research, not a prediction or a representative consensus.</p></section>
<p class="actions"><a class="ux-primary" href="../../research/?question={c}">Explore the research</a><a href="../../news/?question={c}">Follow the news</a></p>
<nav class="ux-jumps" aria-label="Debate sections"><a href="#overview">Agreement &amp; uncertainty</a><a href="#papers">Papers</a><a href="#viewpoints">The numbers</a><a href="#researchers">Researchers</a></nav>
{reading}
<section id="overview" class="ux-reading">{note_html}</section>
<section id="viewpoints" class="vp-section"><h2>What the studies estimate</h2>{vp_charts}</section>
<section id="papers" class="vp-section"><h2>Where the papers point</h2>{vp_sides or '<p class="muted">No papers coded for this question yet.</p>'}</section>
<h2 id="researchers">Researchers behind the positions</h2>
<p class="small muted">Documented positions only, coded with cited evidence by an AI agent —
{coded} of {n_nodes} mapped researchers so far. Everyone else is <em>unknown</em>: no reviewed
evidence, which is neither agreement nor neutrality.</p>
{stance_bar({s: len(v) for s, v in groups.items()}, n_nodes)}
{who_html}
"""
        (cd / "index.html").write_text(
            page(f"{CLAIM_QUESTIONS[c]} · AI & the Economy", "debate", body, root="../.."),
            encoding="utf-8")


AUTHORS_CSS = """
.au-search { margin: 18px 0 8px; }
.au-search input[type=search] { font-size: 16px; height: 48px; flex: 1 1 320px; }
.au-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(260px, 100%), 1fr));
  gap: 12px; margin: 8px 0 16px; }
.au-card { display: grid; gap: 4px; align-content: start; background: var(--surface-1);
  border: 1px solid var(--border); border-radius: var(--radius); padding: 16px;
  color: var(--ink-1); text-decoration: none; }
a.au-card:hover { border-color: var(--accent); }
a.au-card:hover .n { color: var(--accent); }
.au-card[hidden] { display: none; }
.au-card .n { font-weight: 600; font-size: 16px; }
.au-card .r { font-size: 14px; color: var(--ink-2); }
.au-card .b { font-size: 14px; color: var(--ink-2); margin-top: 4px; }
@media (max-width: 600px) { .au-search input[type=search] { flex-basis: 100%; } }
"""

AUTHORS_JS = r"""
(function () {
  var cards = Array.prototype.slice.call(document.querySelectorAll('.au-card'));
  var q = document.getElementById('aq'), prof = document.getElementById('aprof'),
      question = document.getElementById('question'), sig = document.getElementById('asig'), pager = document.getElementById('apager'),
      count = document.getElementById('acount'), grid = document.querySelector('.au-grid');
  var PER = 48, page = urlPage(), total = cards.length, hits = cards;
  function norm(s) {
    return (s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  }
  cards.forEach(function (c) { c._s = norm(c.dataset.s); });
  function apply() {
    var terms = norm(q.value).split(/\s+/).filter(Boolean);
    hits = cards.filter(function (c) {
      if (prof.checked && c.dataset.p !== '1') return false;
      if (sig.checked && c.dataset.g !== '1') return false;
      if (question.value && !c.dataset.questions.split(' ').includes(question.value)) return false;
      return terms.every(function (t) { return c._s.indexOf(t) !== -1; });
    });
    show();
  }
  function show() {
    var pages = Math.max(1, Math.ceil(hits.length / PER));
    if (page > pages) page = pages;
    var keep = {};
    hits.slice((page - 1) * PER, page * PER).forEach(function (c) { keep[c.dataset.id] = 1; });
    cards.forEach(function (c) { c.hidden = !keep[c.dataset.id]; });
    var filtered = norm(q.value).trim() || prof.checked || sig.checked || question.value;
    var range = hits.length > PER
      ? ' · showing ' + ((page - 1) * PER + 1) + '–' + Math.min(page * PER, hits.length) : '';
    count.textContent = (filtered
      ? hits.length + ' of ' + total + ' researchers match'
      : total + ' researchers · ' + document.querySelectorAll('.au-card[data-p="1"]').length +
        ' with a full profile') + range;
    pager.innerHTML = pagerHtml(hits.length, page, PER);
  }
  [q, prof, sig, question].forEach(function (el) {
    el.addEventListener('input', function (e) { if (e.isTrusted) { page = 1; setUrlPage(1); } apply(); });
  });
  bindPager(pager, count, function (p) { page = p; show(); });
  apply();
})();
"""


def _plain(text):
    return re.sub(r"[*_`#>\[\]()]", " ", text or "")


def build_authors(people, graph, stance_latest, papers, papers_by_key, news=()):
    """The researchers section: a searchable directory of every researcher on
    the co-authorship map and one profile page per profiled researcher at
    authors/<id>/. (The network map was cut on 2026-10-24; it redirects here.)"""
    d = OUT / "authors"
    d.mkdir(parents=True, exist_ok=True)
    heard_on = defaultdict(list)  # author_id -> published podcast episodes naming them
    for a in news:
        if a.get("kind") == "podcast":
            for aid in a.get("people") or []:
                heard_on[aid].append(a)
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
    coauthors = defaultdict(list)  # author_id -> [(papers together, other id)]
    for l in (graph or {}).get("links", []):
        coauthors[l["a"]].append((l.get("w") or 1, l["b"]))
        coauthors[l["b"]].append((l.get("w") or 1, l["a"]))
    profiled = [p for p in people.values() if p.get("author_id") in nodes]
    profiled.sort(key=lambda p: (p.get("name") or "").lower())
    profiled_ids = {p["author_id"] for p in profiled}

    def n_coded(aid):
        return sum(1 for c in CLAIMS_ORDER
                   if (stance_latest.get((aid, c)) or {}).get("stance") not in (None, "unknown"))

    for p in profiled:
        aid = p["author_id"]
        node = nodes.get(aid) or {}
        pd = d / aid
        pd.mkdir(parents=True, exist_ok=True)
        facts = [x for x in (
            "Signed the letter" if node.get("sig") else "",
            node.get("sector") or "",
            node.get("country") if node.get("country") != "Unknown" else "") if x]
        links = " · ".join(
            f'<a href="{esc(l.get("url") or "")}">{esc(l.get("kind") or "link")}</a>'
            for l in p.get("links") or [] if l.get("url"))
        links_html = f'<p class="small">{links}</p>' if links else ""

        stances_html = []
        for c in CLAIMS_ORDER:
            r = stance_latest.get((aid, c))
            s = (r or {}).get("stance") or "unknown"
            if r and s != "unknown":
                ev = render_sources(r.get("evidence"), papers_by_key, heading="Evidence")
                why = esc(r.get("rationale") or "")
                stances_html.append(
                    f'<div class="paper"><p class="t"><a href="../../debate/{c}/">{esc(CLAIM_QUESTIONS[c])}</a> '
                    f'<span class="stance-badge {esc(s)}">{STANCE_LABELS.get(s, s)}</span></p>'
                    f'<p class="desc">{why}</p>{ev}</div>')
            else:
                stances_html.append(
                    f'<div class="paper"><p class="t"><a href="../../debate/{c}/">{esc(CLAIM_QUESTIONS[c])}</a> '
                    f'<span class="stance-badge unknown">unknown</span></p>'
                    f'<p class="desc">No documented evidence reviewed yet.</p></div>')

        works = []
        for w in p.get("notable_works") or []:
            if "paper_key" in w:
                wp = papers_by_key.get(w["paper_key"])
                if wp:
                    url = wp.get("url") or ""
                    t = f'<a href="{esc(url)}">{esc(wp.get("title") or "")}</a>' if url else esc(wp.get("title") or "")
                    works.append(f"<li>{t}</li>")
            elif w.get("title"):
                url = w.get("url") or ""
                t = f'<a href="{esc(url)}">{esc(w["title"])}</a>' if url else esc(w["title"])
                works.append(f"<li>{t}</li>")
        recent = [pp for pp in papers if (p.get("name") or "") in (pp.get("seed_authors") or [])]
        recent.sort(key=lambda pp: -(pp.get("score") or 0))
        for pp in recent[:4]:
            url = pp.get("url") or ""
            t = f'<a href="{esc(url)}">{esc(pp.get("title") or "")}</a>' if url else esc(pp.get("title") or "")
            works.append(f'<li>{t} <br><span class="muted small">In the research collection</span></li>')
        works_html = f'<h2>Selected work</h2><ul class="latest">{"".join(works)}</ul>' if works else ""

        meta = []
        if node.get("works"):
            meta.append(f'{node["works"]} works in the co-authorship map')
        if node.get("cites"):
            meta.append(f'{node["cites"]:,} citations across them')
        meta_html = f'<p class="small muted">{" · ".join(meta)}</p>' if meta else ""

        co = sorted(coauthors.get(aid, []), key=lambda x: (-x[0], (nodes[x[1]].get("name") or "")))
        co_items = []
        for w, oid in co[:12]:
            oname = esc(nodes[oid].get("name") or oid)
            name_html = f'<a href="../{oid}/">{oname}</a>' if oid in profiled_ids else oname
            co_items.append(f'{name_html} <span class="muted">({w})</span>')
        co_html = ""
        if co_items:
            co_html = (f'<h2>Writes with</h2><p class="small">{", ".join(co_items)}</p>'
                       f'<p class="small muted">Co-authors on the map, by papers written together '
                       f'({len(co_items)} of {len(co)} shown).</p>')

        eps = sorted(heard_on.get(aid, []), key=lambda a: a.get("date") or "", reverse=True)
        heard_html = ""
        if eps:
            items = "".join(
                f'<li><a href="{esc(a.get("url") or "")}">{esc(a.get("title") or "")}</a> '
                f'<br><span class="muted small">{esc(source_name(a.get("show")) or "")} · {esc(fmt_date(a.get("date")))}</span></li>'
                for a in eps[:5])
            heard_html = (f'<h2>Heard on</h2><p class="small muted">Podcast episodes that name '
                          f'{esc(p.get("name") or aid)} in their title or description '
                          f'({min(len(eps), 5)} of {len(eps)} shown).</p><ul class="latest">{items}</ul>')

        body = f"""
<p class="back"><a href="../">Researchers</a></p>
<h1>{esc(p.get("name") or aid)}</h1>
<p class="sub">{esc(p.get("role_line") or node.get("inst") or "")}{"<br>" + esc(" · ".join(facts)) if facts else ""}</p>
{links_html}
<div class="md">{emd(p.get("bio_md"), "../..")}</div>
<p class="small muted">{ai_chip("../..")} Documented facts only, from the sources below.</p>
{meta_html}
{render_sources(p.get("sources"), papers_by_key)}
<h2>Documented positions</h2>
{"".join(stances_html)}
{works_html}
{co_html}
{heard_html}
<p><span class="small muted">Something wrong? <a
href="https://github.com/bob-rietveld/wemustactnow/issues">Request a correction</a>.</span></p>
"""
        (pd / "index.html").write_text(
            page(f'{p.get("name") or aid} · AI & the Economy', "authors", body, root="../.."),
            encoding="utf-8")
        # the profiles used to live at people/<id>/
        old = OUT / "people" / aid
        old.mkdir(parents=True, exist_ok=True)
        target = f"../../authors/{aid}/"
        (old / "index.html").write_text(
            f'<!doctype html><meta charset="utf-8"><title>Moved</title>'
            f'<meta http-equiv="refresh" content="0; url={target}">'
            f'<link rel="canonical" href="{target}">'
            f'<p>This page has moved: <a href="{target}">continue</a>.</p>',
            encoding="utf-8")

    # directory: every researcher on the map, profiled ones first
    people_by_id = {p["author_id"]: p for p in profiled}
    order = sorted(nodes.values(), key=lambda n: (n["id"] not in profiled_ids,
                                                  (n.get("name") or "").lower()))
    cards = []
    for n in order:
        aid = n["id"]
        p = people_by_id.get(aid)
        role = (p or {}).get("role_line") or n.get("inst") or ""
        bits = []
        if p:
            bits.append(f"{n_coded(aid)} of 5 positions")
        else:
            bits.append("On the map")
        if n.get("sig"):
            bits.append("Signatory")
        if n.get("country") and n.get("country") != "Unknown":
            bits.append(esc(n["country"]))
        search = " ".join(filter(None, [
            n.get("name"), n.get("inst"), role, n.get("sector"), n.get("country"),
            _plain((p or {}).get("bio_md")), "signatory" if n.get("sig") else ""]))
        # only profiled researchers have a page; the rest are listed unlinked
        tag, href = ("a", f' href="{aid}/"') if p else ("div", "")
        cards.append(
            f'<{tag} class="au-card"{href} data-id="{esc(aid)}" data-p="{1 if p else 0}" '
            f'data-g="{1 if n.get("sig") else 0}" data-questions="{esc(" ".join(c for c in CLAIMS_ORDER if (stance_latest.get((aid, c)) or {}).get("stance") in STANCE_ORDER))}" data-s="{esc(search)}">'
            f'<div class="n">{esc(n.get("name") or aid)}</div>'
            f'<div class="r">{esc(role)}</div>'
            f'<div class="b">{" · ".join(bits)}</div></{tag}>')

    body = f"""
<h1>Researchers</h1>
<p class="sub">The researchers behind the debate: who they are, who they write with, and
where they stand on the five claims. {len(profiled)} of {len(nodes)} mapped researchers
have a full profile so far; profiles are {ai_chip()}, built from cited sources only.</p>

<div class="controls au-search">
  <input type="search" id="aq" placeholder="Search by name, institution, country or topic…"
    aria-label="Search authors">
  {discovery.question_control()}
  <label class="chk"><input type="checkbox" id="aprof"> with a profile</label>
  <label class="chk"><input type="checkbox" id="asig"> signatories only</label>
</div>
<p class="small muted">Question filters show researchers with a documented position, not everyone who studies the topic.</p>
<p class="count-line" id="acount">{len(nodes)} researchers</p>
<div class="au-grid">{"".join(cards)}</div>
<nav class="pager" id="apager" aria-label="Pages of researchers"></nav>
<script>{LIST_JS}{AUTHORS_JS}</script>
"""
    (d / "index.html").write_text(
        page("Researchers · AI & the Economy", "authors", body)
        .replace('<style id="site-style">', '<style id="site-style">' + AUTHORS_CSS, 1),
        encoding="utf-8")


def _latest_list(items, href_of, meta_of, n=5):
    rows = []
    for it in items[:n]:
        url = href_of(it)
        t = esc(it.get("title") or "")
        t = f'<a href="{esc(url)}">{t}</a>' if url else t
        rows.append(f'<li>{t}<br><span class="small muted">{esc(meta_of(it))}</span></li>')
    return f'<ul class="latest">{"".join(rows)}</ul>' if rows else '<p class="muted">Nothing yet.</p>'


def build_index(papers, news, graph, claim_notes, stance_latest, slugs):
    def newest(rows):
        return sorted(rows, key=lambda r: (r.get("collected") or r.get("date") or "")[:10],
                      reverse=True)

    def paper_href(p):
        slug = slugs.get(p.get("key"))
        return f"research/p/{slug}/" if slug else p.get("url")

    latest_papers = _latest_list(
        newest(papers), paper_href, n=4, meta_of=
        lambda p: " · ".join(x for x in (paper_source(p), fmt_date(p.get("date"))) if x))
    latest_news = _latest_list(
        newest(news), lambda a: a.get("url"),
        lambda a: " · ".join(x for x in (source_name(a.get("show") or a.get("outlet")),
                                          fmt_date((a.get("date") or "")[:10])) if x),
        n=4)

    def section(key, label, heading, intro, content):
        return (f'<section class="home-sec" aria-labelledby="h-{key}">'
                f'<header class="home-head"><span class="label">{label}</span>'
                f'<h2 id="h-{key}">{heading}</h2><p class="sub">{intro}</p></header>'
                f'{content}</section>')

    # Calm by design (Bob, 2026-10-20): a few clearly separated sections,
    # each with one label, one heading and one line of context.
    questions = section(
        "questions", "The debate", "Five questions",
        "Where researchers agree and disagree about AI's economic impact. "
        "Each question has its own page with the evidence and the positions behind it.",
        claim_rows(".", claim_notes, stance_latest, graph)
        + '<p class="small muted home-note">Counts are researchers with a documented, cited '
          'position, out of everyone on the co-authorship map: a curated network, not a '
          'representative survey.</p>')
    latest = section(
        "latest", "Latest", "New in the guide",
        "Collected and screened daily. Summaries are "
        '<a href="about/">AI-written and evidence-cited</a>.',
        f'''<div class="cols">
  <div><h3>Research</h3>{latest_papers}
    <p class="small"><a href="research/">All {len(papers):,} papers</a></p></div>
  <div><h3>News</h3>{latest_news}
    <p class="small"><a href="news/">All news</a></p></div>
</div>''')
    body = f"""
{ux.search_html(hero=True, quiet=True)}
{questions}
{latest}
{signup_html()}
"""
    (OUT / "index.html").write_text(
        page("AI & the Economy", "", body, root="."),
        encoding="utf-8",
    )


# Old section URLs → where that content lives now, so inbound links keep
# working. Keys may be nested paths; a static host keeps serving files an
# earlier deploy wrote (Render does), so each stub overwrites the old page.
REDIRECTS = {
    "start": "", "learn": "", "resources": "", "briefing": "",
    "digests": "research/", "letter": "about/", "dashboard": "about/",
    "signatures": "about/", "network": "authors/", "people": "authors/",
    # The five questions live on the home page (Bob, 2026-10-20); the
    # question pages stay at /debate/<question>/. Runs after build_debate,
    # so it replaces the old /debate/ index.
    "debate": "",
    # cut on 2026-10-24 (design brief "a plain, calm guide"); the per-source
    # pages under sources/<slug>/ are added in main() (removed_source_paths)
    "sources": "research/", "sources/rss": "about/",
    "data": "about/", "data/api": "about/", "agents": "about/",
    "authors/network": "authors/",
    "paper": "debate/productivity/",
}


def build_held_paper_stubs(slugs, published):
    """Held papers get no page, but a static host can keep serving a page an
    earlier deploy wrote (Render does), so overwrite those URLs with a
    noindex redirect to the research list instead of leaving stale copies."""
    for key, slug in slugs.items():
        if key in published:
            continue
        d = OUT / "research" / "p" / slug
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(
            '<!doctype html><meta charset="utf-8"><title>Not in the guide</title>'
            '<meta name="robots" content="noindex">'
            '<meta http-equiv="refresh" content="0; url=../../">'
            '<p>This paper is not part of the guide: <a href="../../">see the research '
            'list</a>.</p>', encoding="utf-8")


def build_redirects(extra=()):
    """Write a redirect stub for every REDIRECTS entry, plus `extra` paths
    that redirect to the research list."""
    for old, new in [*REDIRECTS.items(), *((p, "research/") for p in extra)]:
        d = OUT / old
        d.mkdir(parents=True, exist_ok=True)
        target = "../" * (old.count("/") + 1) + new
        (d / "index.html").write_text(
            f'<!doctype html><meta charset="utf-8"><title>Moved</title>'
            f'<meta name="robots" content="noindex">'
            f'<meta http-equiv="refresh" content="0; url={target}">'
            f'<link rel="canonical" href="{target}">'
            f'<p>This page has moved: <a href="{target}">continue</a>.</p>',
            encoding="utf-8")


SEARCH_JS = r"""
(function(){
  const API=%s, f=document.getElementById('sf'), out=document.getElementById('results'), st=document.getElementById('st');
  const kinds={paper:'Research',news:'News & podcasts',author:'Researchers',claim:'Questions'};
  let seq=0, cursor=null, accumulated=[], timer;
  const more=document.createElement('button');more.type='button';more.className='ux-filter';more.textContent='Next results';more.hidden=true;out.after(more);
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const local=url=>{try{const u=new URL(url);if(!/^https?:$/.test(u.protocol))return '';const i=u.pathname.search(/\/(research|authors|debate)\//);return i>=0?'..'+u.pathname.slice(i):u.href;}catch(_){return '';}};
  const types=()=>[...f.querySelectorAll('input[name=t]:checked')].map(x=>x.value);
  function restore(){const p=new URLSearchParams(location.search);f.q.value=p.get('q')||'';const t=p.get('type');f.querySelectorAll('input[name=t]').forEach(x=>x.checked=t===null||t.split(',').includes(x.value));run(false);}
  async function run(push,append=false){
    if(f.getAttribute('data-mode')==='ask')return;
    const q=f.q.value.trim(),t=types(),mine=++seq,qs=new URLSearchParams({q,type:t.join(',')});
    if(push)history.replaceState(null,'','?'+qs);
    if(!append){cursor=null;accumulated=[];out.innerHTML='';}more.hidden=true;
    if(!q){st.textContent='Enter a topic, title or researcher’s name.';return;}
    if(!t.length){st.textContent='Choose at least one result type.';return;}
    if(append&&cursor)qs.set('cursor',cursor);
    st.textContent='Searching…';
    try{
      const response=await fetch(API+'/api/search?'+qs+'&limit=50&src=site');if(!response.ok)throw new Error('Search failed');
      const data=await response.json();if(mine!==seq)return;
      const results=data.results||[];cursor=data.nextCursor||null;accumulated=append?accumulated.concat(results):results;
      const ordered=[...accumulated].sort((a,b)=>(a.type==='claim'?-1:0)-(b.type==='claim'?-1:0));
      st.textContent=ordered.length?'Showing '+ordered.length+' results'+(cursor?' · more available':results.length===50?' · select one type to explore further':''):'No matches. Try fewer words or a different result type.';
      out.innerHTML=ordered.map(r=>{
        const href=local(r.url);if(!href)return '';
        const meta=[kinds[r.type],(r.authors||[]).slice(0,3).join(', '),r.venue||r.outlet,r.date?fmtDate(r.date):r.year].filter(Boolean).map(esc).join(' · ');
        return '<li class="paper'+(r.type==='claim'?' search-question':'')+'"><h2><a href="'+esc(href)+'">'+esc(r.title)+'</a></h2>'
          +(r.snippet?'<p class="snip">'+esc(r.snippet)+'</p>':'')+'<p class="meta">'+meta+'</p></li>';
      }).join('');
      more.hidden=!cursor;
      if(results.length===50&&!cursor){const route=t.length===1&&t[0]==='news'?'news':t.length===1&&t[0]==='author'?'authors':'research';out.insertAdjacentHTML('beforeend','<li><a href="../'+route+'/?'+(route==='authors'?'aq':'q')+'='+encodeURIComponent(q)+'">Browse the full '+route+' collection with these keywords</a></li>');}
    }catch(_){if(mine===seq){st.textContent='Search is unavailable. Try again, or browse Research and Questions from the menu.';more.hidden=!cursor;}}
  }
  f.addEventListener('submit',e=>{e.preventDefault();clearTimeout(timer);run(true);});
  f.q.addEventListener('input',()=>{++seq;clearTimeout(timer);timer=setTimeout(()=>run(true),250);});
  f.querySelectorAll('input[name=t]').forEach(x=>x.addEventListener('change',()=>{clearTimeout(timer);run(true);}));
  more.addEventListener('click',()=>run(false,true));window.addEventListener('popstate',restore);restore();
})();
"""


# Ask the guide: posts the question to the backend's /api/ask and renders the
# streamed answer (newline-delimited JSON events, convex/ask.ts). Citations
# arrive as [n] after the server has checked them; sources are ruled rows.
ASK_JS = r"""
(function(){
  var API = %s;  // the backend URL, filled in by build.py
  if (!API || !window.fetch || !window.TextDecoder) return;
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"']/g, function(c){
    return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
  function local(url, root){
    try { var u = new URL(url), i = u.pathname.search(/\/(research|authors|debate)\//);
      return i >= 0 ? root + u.pathname.slice(i) : url; } catch (e) { return url; }
  }
  function track(a, f){ window.__track && window.__track(a, f); }
  // the answer's blocks: paragraphs, small Markdown tables, and [F1] markers
  // where a figure goes (figures not placed in the text follow it)
  function blocks(t, figs, sup){
    var used = {};
    var html = t.split(/\n\s*\n/).map(function(b){
      b = b.trim(); if (!b) return '';
      var m = b.match(/^\[(F\d)\]$/);
      if (m) { if (figs && figs[m[1]]) { used[m[1]] = 1; return figs[m[1]]; } return ''; }
      var lines = b.split('\n');
      if (lines.length >= 2 && lines.every(function(l){ return /^\s*\|.*\|\s*$/.test(l); })) return table(lines, sup);
      return '<p>' + sup(esc(b)) + '</p>';
    }).join('');
    for (var k in (figs || {})) if (!used[k]) html += figs[k];
    return html;
  }
  function table(lines, sup){
    var rows = lines.filter(function(l){ return !/^\s*\|[\s:|-]+\|\s*$/.test(l); }).map(function(l){
      return l.trim().replace(/^\||\|$/g, '').split('|').map(function(c){ return sup(esc(c.trim())); }); });
    if (!rows.length) return '';
    var head = rows.shift();
    return '<div class="ask-tablewrap"><table><thead><tr>' + head.map(function(c){ return '<th>' + c + '</th>'; }).join('')
      + '</tr></thead><tbody>' + rows.map(function(r){ return '<tr>' + r.map(function(c){ return '<td>' + c + '</td>'; }).join('') + '</tr>'; }).join('')
      + '</tbody></table></div>';
  }
  // numbers as on the question pages (site/viewpoints.py: fmt_value)
  var SUF = {pp_per_year: ' pp a year', pct_level: '%', pct_change: '%', share_pct: '%', sd: ' SD', multiple: '×', year: ''};
  function num(x){ var a = Math.abs(x), s = a >= 100 ? Math.round(x).toLocaleString('en') : String(+x.toPrecision(a >= 10 ? 3 : (a < 1 ? 2 : 3)));
    return s.replace('-', '−'); }
  function val(p){
    var signed = {pp_per_year: 1, pct_level: 1, pct_change: 1}[p.unit] && p.value > 0 ? '+' : '';
    var v = signed + num(p.value) + (SUF[p.unit] == null ? '' : SUF[p.unit]);
    if (p.low != null && p.high != null && p.low !== p.high) v += ' (' + num(p.low) + ' to ' + num(p.high) + ')';
    return v;
  }
  function figure(f, tag){
    var note = 'Each number as its source states it; hover or tap for the sentence it comes from.';
    var body;
    if (f.kind === 'chart') {
      var vals = [];
      f.points.forEach(function(p){ vals.push(p.value); if (p.low != null) vals.push(p.low); if (p.high != null) vals.push(p.high); });
      var yr = f.unit === 'year', lo = Math.min.apply(null, yr ? vals : vals.concat(0)), hi = Math.max.apply(null, yr ? vals : vals.concat(0));
      if (hi === lo) { hi = lo + 1; }
      var step = Math.pow(10, Math.floor(Math.log10(hi - lo))) / 2;
      lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
      var pos = function(x){ return ((x - lo) / (hi - lo) * 100).toFixed(1); };
      var pts = f.points.slice().sort(function(a, b){ return a.value - b.value; });
      body = '<div class="ask-chart">' + pts.map(function(p){
        var d = p.direction || '', rng = '';
        if (p.low != null && p.high != null && p.low !== p.high) {
          var a = +pos(Math.min(p.low, p.high)), b = +pos(Math.max(p.low, p.high));
          rng = '<span class="rng ' + d + '" style="left:' + a + '%;width:' + (b - a).toFixed(1) + '%"></span>';
        }
        return '<div class="r" title="' + esc(p.who + ': “' + p.quote + '”') + '"><div class="t">' + esc(p.label)
          + '<span>' + esc(p.who) + tag(p.n) + ' · <span class="v ' + d + '">' + esc(val(p)) + '</span>'
          + (p.horizon ? ' · ' + esc(p.horizon) : '') + '</span></div>'
          + '<div class="trk" role="img" aria-label="' + esc(val(p)) + '"><span class="base"></span>'
          + (yr ? '' : '<span class="zero" style="left:' + pos(0) + '%"></span>') + rng
          + '<span class="dot ' + d + '" style="left:' + pos(p.value) + '%"></span></div></div>'; }).join('')
        + '<div class="r"><div></div><div class="scale"><span>' + esc(num(lo) + (yr ? '' : SUF[f.unit] || ''))
        + '</span><span>' + esc(num(hi) + (yr ? '' : SUF[f.unit] || '')) + '</span></div></div></div>';
      if (pts.some(function(p){ return p.direction; })) note += ' Green: a productivity gain (time saved included); red: none, or a loss.';
    } else {
      body = '<div class="ask-tablewrap"><table><thead><tr><th>Estimate</th><th>Number</th><th>Source</th></tr></thead><tbody>'
        + f.points.map(function(p){
          var ctx = [p.horizon, p.region].filter(Boolean).join(' · ');
          return '<tr title="' + esc('“' + p.quote + '”') + '"><td>' + esc(p.label) + (ctx ? '<span>' + esc(ctx) + '</span>' : '')
            + '</td><td class="num">' + esc(val(p)) + '</td><td>' + esc(p.who) + tag(p.n) + '</td></tr>'; }).join('')
        + '</tbody></table></div>';
    }
    return '<figure class="ask-fig"><figcaption>' + esc(f.title) + '</figcaption>' + body + '<p class="note">' + note + '</p></figure>';
  }
  var KIND = {paper: 'Research', news: 'News', claim: 'Debate'};
  var boxes = document.querySelectorAll('.ask');
  if (!boxes.length) return;
  fetch(API + '/api/ask/status').then(function(r){ return r.json(); }).then(function(d){
    if (d && d.enabled) boxes.forEach(setup);
  }).catch(function(){});

  function setup(box){
    var root = box.getAttribute('data-root') || '..', page = box.getAttribute('data-page') || '';
    var modes = document.querySelector('[data-ask-modes]');
    box.hidden = false;
    // /search/: one box, two clearly named modes. Search lists matching records;
    // Ask writes a cited answer. The mode sets the button, placeholder and help line.
    if (modes) setupModes(modes);

    function setupModes(modes){
      var sf = document.getElementById(modes.getAttribute('data-ask-modes')),
          q = sf.querySelector('input[name=q]'), go = sf.querySelector('button[type=submit]'),
          help = document.getElementById('mode-help'), hide = document.querySelectorAll('[data-search-only]');
      var TEXT = {
        search: {go: 'Search', ph: 'Keywords, e.g. productivity call centers',
          help: 'Search across the published collection.'},
        ask: {go: 'Ask', ph: 'A full question, e.g. Does AI raise wages for low-paid workers?',
          help: 'Ask gives a short AI-written answer that cites the papers and news it used. It covers the five debate questions only.'}
      };
      modes.hidden = false;
      var sub = document.querySelector('.search-page .sub');
      if (sub) sub.textContent = 'Search finds the published papers, news, researchers and debates by keyword. '
        + 'Ask the guide answers a question in a few paragraphs, citing what it used.';
      function set(mode, user){
        sf.setAttribute('data-mode', mode);
        modes.querySelectorAll('button').forEach(function(b){ b.setAttribute('aria-pressed', String(b.getAttribute('data-mode') === mode)); });
        go.textContent = TEXT[mode].go; q.placeholder = TEXT[mode].ph; help.textContent = TEXT[mode].help;
        q.setAttribute('aria-label', mode === 'ask' ? 'Ask a question' : 'Search');
        hide.forEach(function(el){ el.hidden = mode === 'ask'; });
        box.querySelector('.ask-out').hidden = mode !== 'ask';
        var u = new URL(location.href);
        if (mode === 'ask') u.searchParams.set('mode', 'ask'); else u.searchParams.delete('mode');
        history.replaceState(null, '', u);
        if (user) { track('switched_search_mode', {mode: mode}); q.focus(); }
      }
      modes.addEventListener('click', function(e){ var b = e.target.closest('button[data-mode]'); if (b) set(b.getAttribute('data-mode'), true); });
      sf.addEventListener('submit', function(e){
        if (sf.getAttribute('data-mode') !== 'ask') return;
        e.preventDefault(); var v = q.value.trim(); if (v.length >= 3) ask(v, null);
      });
      set(new URLSearchParams(location.search).get('mode') === 'ask' ? 'ask' : 'search', false);
    }

    function ask(question, thread){
      var turn = document.createElement('section');
      turn.className = 'ask-turn';
      turn.innerHTML = '<h2 class="ask-q"></h2><p class="small muted ask-status" role="status">Reading the guide…</p>'
        + '<div class="ask-answer" aria-live="polite"></div>';
      turn.querySelector('.ask-q').textContent = question;
      var out = box.querySelector('.ask-out');
      if (!thread) out.innerHTML = '';
      out.appendChild(turn);
      var status = turn.querySelector('.ask-status'), ans = turn.querySelector('.ask-answer'), raw = '';
      var body = {question: question, page: page}; if (thread) body.thread = thread;
      fetch(API + '/api/ask', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body)}).then(function(r){
        if (r.status === 429) { status.textContent = 'You have asked several questions in a short time. Please wait a few minutes and try again.'; return; }
        if (!r.ok || !r.body) { status.textContent = 'Asking is not available right now. The search results still work.'; return; }
        var reader = r.body.getReader(), dec = new TextDecoder(), buf = '';
        function pump(){ return reader.read().then(function(x){
          if (x.done) return;
          buf += dec.decode(x.value, {stream: true});
          var lines = buf.split('\n'); buf = lines.pop();
          lines.forEach(function(l){ if (l.trim()) handle(JSON.parse(l)); });
          return pump(); }); }
        return pump();
      }).catch(function(){ status.textContent = 'The answer was interrupted. Please try again.'; });

      function handle(e){
        if (e.type === 'status') status.textContent = e.text;
        else if (e.type === 'text') {
          raw += e.text; status.textContent = 'Writing…';
          ans.innerHTML = blocks(raw.replace(/\[[PND]-[a-z0-9,; PND-]*\]?/g, ''), null, function(x){ return x; });
        } else if (e.type === 'done') done(e);
      }
      function done(e){
        var srcs = e.sources || [];
        var tag = function(n){ return '<sup><a href="#ask-' + (e.ask || 'x') + '-' + n + '" data-n="' + n + '">' + n + '</a></sup>'; };
        var sup = function(h){ return h.replace(/\[(\d+)\]/g, function(_, n){ return tag(n); }); };
        var figs = {};
        (e.figures || []).forEach(function(f){ figs[f.id] = figure(f, tag); });
        ans.innerHTML = blocks(e.answer, figs, sup);
        if (e.outcome !== 'answered') { status.textContent = ''; status.hidden = true; return; }
        var np = srcs.filter(function(s){ return s.type === 'paper'; }).length,
            nn = srcs.filter(function(s){ return s.type === 'news'; }).length;
        status.innerHTML = '<a class="ai-chip" href="' + root + '/about/">AI-written</a> answer from '
          + np + (np === 1 ? ' paper' : ' papers') + ' and ' + nn + ' news ' + (nn === 1 ? 'item' : 'items')
          + ' in this guide. Check the sources.';
        var list = document.createElement('ol'); list.className = 'ask-sources';
        list.innerHTML = srcs.map(function(s, i){
          var href = s.type === 'news' ? s.url : local(s.url, root);
          return '<li id="ask-' + (e.ask || 'x') + '-' + (i + 1) + '"><span class="n">' + (i + 1) + '</span>'
            + '<span class="kind">' + KIND[s.type] + '</span> <a href="' + esc(href) + '" data-pos="' + (i + 1)
            + '" data-type="' + s.type + '"' + (s.type === 'news' ? ' rel="noopener"' : '') + '>' + esc(s.title) + '</a>'
            + (s.meta ? ' <span class="muted">' + esc(s.meta) + '</span>' : '') + '</li>'; }).join('');
        list.addEventListener('click', function(ev){ var a = ev.target.closest('a[data-pos]');
          if (a) track('clicked_answer_citation', {position: +a.getAttribute('data-pos'), type: a.getAttribute('data-type'), page: page}); });
        turn.appendChild(list);
        if (e.ask) {
          var rate = document.createElement('p'); rate.className = 'ask-rate';
          rate.innerHTML = 'Was this useful? <button type="button" class="btn" data-h="1">Yes</button><button type="button" class="btn" data-h="0">No</button>';
          rate.addEventListener('click', function(ev){ var b = ev.target.closest('button'); if (!b) return;
            var helpful = b.getAttribute('data-h') === '1';
            fetch(API + '/api/ask/rate', {method: 'POST', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({ask: e.ask, helpful: helpful})}).catch(function(){});
            track('rated_answer', {helpful: helpful, page: page});
            rate.textContent = 'Thanks for the feedback.'; });
          turn.appendChild(rate);
        }
        if (e.thread && e.turnsLeft > 0) {
          var f = document.createElement('form'); f.className = 'ask-follow';
          f.innerHTML = '<input type="text" maxlength="400" aria-label="Ask a follow-up question" placeholder="Ask a follow-up ('
            + e.turnsLeft + ' left)"><button type="submit" class="btn">Ask</button>';
          f.addEventListener('submit', function(ev){ ev.preventDefault(); var q = f.querySelector('input').value.trim();
            if (q.length >= 3) { f.remove(); ask(q, e.thread); } });
          turn.appendChild(f);
        }
      }
    }
  }
})();
"""


def ask_html(root):
    """The Ask the guide box, only on /search/ (2026-10-24), where it is the
    search form's second mode: hidden until the backend reports it's enabled,
    so the page reads the same with it switched off or without JavaScript."""
    if not BACKEND_URL:
        return ""
    return (f'<section class="ask" id="ask" hidden data-root="{root}" data-page="search">'
            f'<div class="ask-out"></div></section>'
            f'<script>{ASK_JS.replace("%s", json.dumps(BACKEND_URL), 1)}</script>')


def build_search():
    """/search/: one box over papers, news, authors and the debate, answered
    live by the Convex backend's full-text index (published content only)."""
    if not BACKEND_URL:
        d = OUT / "search"
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(page("Search · AI & the Economy", "", '<h1>Search the guide</h1>' + ux.search_html() + '<p><a href="../research/">Browse research</a> · <a href="../authors/">Browse researchers</a></p>'), encoding="utf-8")
        return
    d = OUT / "search"
    d.mkdir(parents=True, exist_ok=True)
    boxes = "".join(
        f'<label><input type="checkbox" name="t" value="{v}" checked> {lbl}</label>'
        for v, lbl in (("paper", "Research"), ("news", "News &amp; podcasts"),
                       ("author", "Researchers"), ("claim", "Questions")))
    body = f"""<div class="search-page">
<h1>Search</h1>
<p class="sub">Every published paper, news item, podcast episode, researcher profile and debate
claim on the site.</p>
<div class="modes" data-ask-modes="sf" role="group" aria-label="Search or ask" hidden>
<button type="button" data-mode="search" aria-pressed="true">Search</button>
<button type="button" data-mode="ask" aria-pressed="false">Ask the guide</button>
</div>
<form id="sf" role="search" action="./">
<label for="guide-search">Search the guide</label><input id="guide-search" type="search" name="q" aria-label="Search" placeholder="Keywords, e.g. productivity call centers">
<button type="submit">Search</button>
<p class="small muted mode-help" id="mode-help">Search across the published collection.</p>
<div class="filters" data-search-only>{boxes}</div>
</form>
{ask_html("..")}
<p class="small muted" id="st" role="status" data-search-only></p>
<ol id="results" data-search-only></ol>
<noscript><p>Search needs JavaScript. Browse <a href="../research/">research</a>,
<a href="../news/">news</a> and <a href="../authors/">researchers</a> instead.</p></noscript>
</div>
<script>{LIST_JS}{SEARCH_JS % json.dumps(BACKEND_URL)}</script>"""
    (d / "index.html").write_text(page("Search · AI & the Economy", "search", body),
                                  encoding="utf-8")


def build_llms():
    """/llms.txt: a plain-text map of the site and its agent interfaces."""
    if not BACKEND_URL:
        return
    site = _url_env("SITE_URL", "https://bob-rietveld.github.io/wemustactnow")
    (OUT / "llms.txt").write_text(f"""# AI & the Economy: a field guide

> A neutral, evidence-cited learning resource about the debate on AI's economic impact,
> around the wemustactnow.ai open letter. Neutral on the debate itself, opinionated only
> about curation. Summaries, explainers, claim notes and researcher bios are AI-written
> and labeled; researcher positions are documented positions with citations. When you
> quote this content, keep its source links, say where it is AI-written, and report
> stance counts with their denominator.

## Agent interfaces (read-only, no key)

- MCP server (streamable HTTP, stateless; lists its own tools): {BACKEND_URL}/mcp
  Claude Code: claude mcp add --transport http ai-economy {BACKEND_URL}/mcp
- JSON API: {BACKEND_URL}/api/openapi.json (search: {BACKEND_URL}/api/search?q=productivity)
- Downloads, rebuilt daily (published records only): {BACKEND_URL}/export/
- RSS feed of every new paper and news item: {feed_url()}

## Pages

- [Home]({site}/): the five debate questions (productivity, jobs, inequality, regulation, pace), each with its own page under {site}/debate/<question>/
- [Research]({site}/research/): the curated paper library, one overview page per paper
- [News]({site}/news/): curated news and podcast episodes
- [Researchers]({site}/authors/): researcher profiles with their documented positions
- [About]({site}/about/): the letter, methods and AI-labeling rules
""", encoding="utf-8")


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    (OUT / ".nojekyll").write_text("")

    sigs = load_jsonl(ROOT / "data" / "signatures.jsonl")
    papers = load_jsonl(ROOT / "research" / "data" / "papers.jsonl")
    if not papers:
        sys.exit("build: the paper store is empty (wrong Convex deploy key?); "
                 "refusing to build an empty site")
    news = load_jsonl(ROOT / "news" / "data" / "articles.jsonl")
    news_published = news_assess.published_keys(news)
    news = [a for a in news if a.get("key") in news_published]
    graph = datastore.read_json(ROOT / "network" / "graph.json")

    # papers_by_key resolves {"paper_key": ...} citations from both stores
    works = load_optional_jsonl(ROOT / "network" / "data" / "works.jsonl")
    papers_by_key = {w.get("key"): w for w in works if w.get("key")}
    papers_by_key.update({p.get("key"): p for p in papers if p.get("key")})

    cdata = ROOT / "content" / "data"
    claim_notes = latest_by(load_optional_jsonl(cdata / "claim_notes.jsonl"), "claim")
    people = latest_by(load_optional_jsonl(ROOT / "network" / "data" / "people.jsonl"), "author_id")
    stance_latest = latest_by(
        load_optional_jsonl(ROOT / "network" / "data" / "stances.jsonl"), "author_id", "claim")
    evidence_rows = load_evidence_rows()
    paper_explainers = latest_by(
        load_optional_jsonl(ROOT / "research" / "data" / "paper_explainers.jsonl"), "key")
    slugs = paper_slugs(papers)  # from the full store, so URLs never move
    published = assess.published_keys(papers)
    # per-paper chart numbers (session-coded, else Clairic's validated ones) and
    # Jev's coding of each paper's finding on the five claims
    import datapoints as datapoints_mod
    datapoint_records = datapoints_mod.all_records(papers)
    paper_stances = latest_by(
        load_optional_jsonl(ROOT / "research" / "data" / "paper_stances.jsonl"), "key")
    papers = [p for p in papers if p.get("key") in published]
    project_refs = build_project_refs(claim_notes, stance_latest, graph)

    ux.configure(papers, news, graph, people, stance_latest, claim_notes, paper_explainers, slugs, papers_by_key, evidence_rows, CLAIM_QUESTIONS, api=BACKEND_URL)
    build_research(papers, slugs)
    if news:
        build_news(news)
    build_about(sigs)
    build_authors(people, graph, stance_latest, papers, papers_by_key, news)
    build_debate(claim_notes, stance_latest, graph, papers, papers_by_key, evidence_rows, slugs,
                 datapoint_records, paper_stances)
    build_paper_pages(papers, slugs, paper_explainers, project_refs)
    build_held_paper_stubs(slugs, published)
    build_data()
    build_index(papers, news, graph, claim_notes, stance_latest, slugs)
    build_search()
    build_llms()
    build_redirects(removed_source_paths(papers, news))

    n_files = sum(1 for _ in OUT.rglob("*") if _.is_file())
    total = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    for f in sorted(OUT.rglob("*.html")):
        mb = f.stat().st_size / 1024 / 1024
        if mb > 1.5:
            print(f"warning: {f.relative_to(OUT)} is {mb:.1f} MB — keep pages self-contained but slim")
    print(f"built _site/ — {n_files} files, {total / 1024 / 1024:.1f} MB "
          f"({len(sigs)} signatures, {len(papers)} papers "
          f"({len(paper_explainers)} with explainers), {len(news)} news articles, "
          f"{len(people)} profiles)")


if __name__ == "__main__":
    main()
