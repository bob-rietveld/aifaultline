#!/usr/bin/env python3
"""Build the GitHub Pages site into _site/.

Stdlib only — no dependencies. Reads the data stores (signatures, papers,
news, network graph, editorial content) and emits a static field-guide site:

  _site/
    index.html            landing page: the five debate claims + what's new
    debate/               one page per debate claim + state of the debate
    research/             evidence library (+ research/p/<slug>/ paper pages)
    news/                 curated news feed
    authors/              the researcher directory ("Researchers"), the
                          co-authorship map at authors/network/ and
                          authors/<id>/ researcher profiles
    about/                the letter, methods, AI-labeling and editorial rules
    search/               search (and Ask the guide) through the Convex backend
    data/                 only the coded evidence table the charts cite

Sections cut in the simplification passes (start/, learn/, resources/,
briefing/, digests/, letter/, dashboard/, signatures/; on 2026-10-24 also
sources/, data/ and data/api/, agents/ and paper/) get a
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
sys.path.insert(0, str(ROOT / "network" / "scripts"))
import graph_stats  # noqa: E402  (network statistics, recomputed every build)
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
    m = re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?", str(date_str or "")) or \
        re.fullmatch(r"(\d{4})-(\d{2})()", sort_date(date_str))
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


_PREPRINT_HINTS = ("ssrn", "preprint", "research square", "zenodo", "osf", "rxiv", "arxiv")


def venue_type(source, venue):
    """The paper's outlet type (mirrored in research/scripts/assess.py)."""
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
    return vt


# ---------------------------------------------------------------- chrome ---

FAVICON = (
    "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' "
    "viewBox='0 0 100 100'><text y='.9em' font-size='90'>✊</text></svg>"
)

BASE_CSS = """
/* Design system rev. 5, "a plain, calm guide" (design brief, 2026-10-24):
   the Stripe palette (white canvas, Midnight Ink, Frost hairlines, one Indigo
   accent for links and the page's single filled button) under Rams's rules.
   One column; four type sizes (14 meta, 16 body, 22 section headings, 32 page
   titles; 12 only for chart ticks inside an SVG); two weights (400, 600);
   spacing from 8 / 16 / 24 / 32 / 48 / 56; 4px radius; no shadows, gradients,
   pills, cards or uppercase labels. White space and one hairline separate
   things. Stance colours appear only in stance bars and badges, always next
   to a word. Every text colour passes WCAG AA; dark mode follows the device. */
:root {
  color-scheme: light;
  --page:#ffffff; --surface-1:#ffffff; --band:#f8fafd;
  --ink-1:#061b31; --ink-2:#50617a;
  --grid:#e5edf5; --border:#e5edf5; --border-control:#8792a2; --border-ghost:#b9b9f9;
  --accent:#533afd; --accent-hover:#4330e0; --accent-soft:#e8e9ff; --on-accent:#ffffff;
  --agree:#0570de; --mixed:#c97f00; --disagree:#df1b41; --unknown:#64748d;
  --gain:#16803c; --loss:#df1b41;
  --on-stance:#ffffff; --on-mixed:#061b31;
  --radius:4px; --control-h:40px; --measure:68ch;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    color-scheme: dark;
    --page:#061b31; --surface-1:#0b2440; --band:#0b2440;
    --ink-1:#ffffff; --ink-2:#c4d0dc;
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
  --ink-1:#ffffff; --ink-2:#c4d0dc;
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
.wrap { max-width: 960px; margin: 0 auto; padding: 0 16px; }
a { color: var(--accent); text-decoration: underline; text-decoration-thickness: 1px;
  text-underline-offset: 3px; text-decoration-color: var(--border-ghost); }
a:hover { text-decoration-color: currentColor; }
a, code { overflow-wrap: anywhere; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
p { margin: 0 0 16px; text-wrap: pretty; }
.md, .paper, table.db td { overflow-wrap: break-word; }
h1, h2 { font-weight: 400; text-wrap: balance; }
h1 { font-size: 32px; line-height: 1.25; margin: 48px 0 16px; max-width: 24em; }
h2 { font-size: 22px; line-height: 1.3; margin: 56px 0 16px; }
h3 { font-size: 16px; line-height: 1.4; font-weight: 600; margin: 32px 0 8px; }
.back { font-size: 14px; margin: 48px 0 -32px; }
.back a { color: var(--ink-2); text-decoration: none; }
.back a:hover { color: var(--accent); }
.label { display: block; font-size: 14px; color: var(--ink-2); margin: 0 0 8px; }
.lead, .sub { color: var(--ink-2); max-width: var(--measure); margin: 0 0 32px; }
.lede { max-width: var(--measure); }
.md p, .md li, main > p, main > ul, main > ol, section > p { max-width: var(--measure); }
main li + li { margin-top: 8px; }
.muted { color: var(--ink-2); }
.small, .meta { font-size: 14px; }
.meta { color: var(--ink-2); }

/* Header: one row, at most 56px, sticky, one hairline. */
.site-nav { border-bottom: 1px solid var(--grid); background: var(--page);
  position: sticky; top: 0; z-index: 10; }
.site-nav .row { max-width: 960px; margin: 0 auto; padding: 0 16px; min-height: 55px;
  display: flex; align-items: center; gap: 24px; }
.site-nav .brand { font-weight: 600; color: var(--ink-1); font-size: 16px;
  text-decoration: none; white-space: nowrap; }
.site-nav .items { display: flex; align-items: stretch; align-self: stretch; gap: 24px;
  flex: 1 1 auto; min-width: 0; }
.site-nav a.item { display: flex; align-items: center; align-self: stretch;
  color: var(--ink-1); font-size: 14px; text-decoration: none; white-space: nowrap;
  border-bottom: 2px solid transparent; }
.site-nav a.item:hover { color: var(--accent); }
.site-nav a.item.on { color: var(--accent); border-bottom-color: var(--accent); }
.site-nav .nav-search { margin-left: auto; display: flex; align-items: center; min-width: 0; }
.site-nav .nav-toggle { font: inherit; font-size: 14px; cursor: pointer;
  border: 1px solid var(--border-ghost); background: transparent; color: var(--accent);
  border-radius: var(--radius); height: 32px; padding: 0 8px; white-space: nowrap;
  flex: none; display: none; }
.site-nav .nav-toggle:hover { border-color: var(--accent); }
.site-nav .nav-mobile-search { display: none; font-size: 14px; white-space: nowrap; margin-left: auto; }
@media (max-width: 860px) {
  .site-nav .row { gap: 16px; padding: 8px 16px; flex-wrap: wrap; }
  .site-nav .nav-toggle, .site-nav .nav-mobile-search { display: inline-block; }
  .site-nav .items { display: none; flex: 1 0 100%; align-self: auto;
    flex-direction: column; gap: 0; padding: 8px 0; border-top: 1px solid var(--grid); }
  .site-nav.open .items { display: flex; }
  .site-nav .items a.item { padding: 8px; font-size: 16px; border-bottom: 0; }
  .site-nav .items a.item.on { border-left: 2px solid var(--accent); }
  .site-nav .nav-search { margin: 8px 0 0; }
  .site-nav .nav-search input { width: 100%; font-size: 16px; height: var(--control-h); }
}
input[type=search], input[type=email], input[type=text]:not(.hp), input:not([type]), select {
  font: inherit; font-size: 16px; color: var(--ink-1); background: var(--surface-1);
  border: 1px solid var(--border-control); border-radius: var(--radius);
  height: var(--control-h); padding: 0 8px; }
input[type=checkbox] { accent-color: var(--accent); width: 16px; height: 16px; margin: 0; }
.nav-search input { width: 14em; max-width: 100%; height: 32px; font-size: 14px; }
input:focus, select:focus { outline: 2px solid var(--accent); outline-offset: 0;
  border-color: var(--accent); }

/* Buttons: one filled button per page, everything else a ghost or a link. */
.signup button, .search-page #sf button, .btn.primary { display: inline-flex; align-items: center;
  font: inherit; font-size: 16px; font-weight: 400; cursor: pointer; border: 1px solid transparent;
  background: var(--accent); color: var(--on-accent); border-radius: var(--radius);
  height: var(--control-h); padding: 0 16px; white-space: nowrap; text-decoration: none; }
.signup button:hover, .search-page #sf button:hover, .btn.primary:hover { background: var(--accent-hover);
  color: var(--on-accent); }
/* the signup ends pages that already have their one filled button */
.signup button { background: transparent; color: var(--accent); border-color: var(--border-ghost); }
.signup button:hover { background: transparent; color: var(--accent); border-color: var(--accent); }
.signup button:disabled, .btn:disabled { opacity: .5; cursor: not-allowed; }
.btn { font: inherit; font-size: 14px; font-weight: 400; cursor: pointer; color: var(--accent);
  background: transparent; border: 1px solid var(--border-ghost); border-radius: var(--radius);
  height: var(--control-h); padding: 0 16px; margin: 16px 0; white-space: nowrap; }
.btn:hover { border-color: var(--accent); }
.actions { display: flex; gap: 16px; align-items: center; flex-wrap: wrap; margin: 0 0 32px; }
.actions .btn, .actions .ux-primary { margin: 0; }

/* Weekly email: the one block that ends home and About. */
.signup { margin: 56px 0 0; padding-top: 24px; border-top: 1px solid var(--grid); }
.signup h2 { margin: 0 0 8px; }
.signup p { color: var(--ink-2); margin: 0 0 16px; max-width: var(--measure); }
.signup form { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.signup input[type=email] { flex: 1 1 16em; max-width: 24em; }
.signup .msg { color: var(--ink-2); flex-basis: 100%; font-size: 14px; }
.signup .hp { position: absolute; left: -9999px; width: 1px; height: 1px; }

/* One list pattern for papers, news, researchers and search results: a
   ruled row with a title link, one plain sentence and one grey meta line. */
.rows, .search-page ol { list-style: none; padding: 0; margin: 0 0 24px; max-width: var(--measure); }
.rows > li, .search-page ol > li { padding: 16px 0; border-top: 1px solid var(--grid); margin: 0; }
.rows > li:last-child, .search-page ol > li:last-child { border-bottom: 1px solid var(--grid); }
.rows > li[hidden] { display: none; }
.rows .t, .paper .t, .search-page ol .t { font-size: 16px; font-weight: 600; line-height: 1.4;
  margin: 0; color: var(--ink-1); }
.rows a.t, .paper .t a, .search-page ol a.t { color: var(--ink-1); text-decoration: underline;
  text-decoration-color: var(--border-ghost); }
a.plain { color: var(--ink-1); text-decoration: none; }
.rows a.t:hover, .paper .t a:hover, .search-page ol a.t:hover, a.plain:hover { color: var(--accent);
  text-decoration: underline; text-decoration-color: currentColor; }
.rows .s, .search-page ol .s { margin: 8px 0 0; }
.rows .meta, .paper .meta, .search-page ol .meta { margin: 8px 0 0; color: var(--ink-2); font-size: 14px; }
.paper { padding: 16px 0; border-bottom: 1px solid var(--grid); margin: 0; }
.paper:first-child { border-top: 1px solid var(--grid); }
.paper .meta a { color: var(--ink-2); }
.paper .desc { font-size: 14px; color: var(--ink-2); margin: 8px 0 0; max-width: var(--measure); }
ul.latest { list-style: none; padding: 0; margin: 0; border-top: 1px solid var(--grid); }
ul.latest li { padding: 16px 0; border-bottom: 1px solid var(--grid); margin: 0; }
.list-controls { display: flex; gap: 16px; flex-wrap: wrap; align-items: flex-end; margin: 0 0 24px;
  max-width: var(--measure); }
.list-controls[hidden] { display: none; }
.field { display: flex; flex-direction: column; gap: 8px; font-size: 14px; color: var(--ink-2); min-width: 0; }
.field.grow { flex: 1 1 16em; }
.field input { width: 100%; }
/* Pager: "Newer" / "Older" links under a list; the page lives in ?page=. */
.pager { display: flex; gap: 24px; flex-wrap: wrap; align-items: baseline; margin: 0 0 24px; font-size: 16px; }
.pager span { color: var(--ink-2); font-size: 14px; }

/* Home: the five questions, numbered like a contents list. */
.questions { list-style: none; padding: 0; margin: 0 0 16px; max-width: var(--measure); }
.questions > li { display: grid; grid-template-columns: 32px minmax(0, 1fr); gap: 0 8px;
  padding: 16px 0; border-top: 1px solid var(--grid); margin: 0; }
.questions > li:last-child { border-bottom: 1px solid var(--grid); }
.questions .qnum { color: var(--ink-2); line-height: 1.4; font-variant-numeric: tabular-nums; }
.questions .t { font-weight: 600; line-height: 1.4; color: var(--ink-1); text-decoration: none; }
.questions .t:hover { color: var(--accent); text-decoration: underline; }
.questions .s { margin: 8px 0; }
.questions .meta { margin: 8px 0 0; }

/* Search and Ask the guide (/search/ only). */
.search-page form { display: flex; gap: 8px; flex-wrap: wrap; align-items: flex-end; margin: 0 0 16px; }
.search-page input[type=search] { flex: 1; min-width: 0; height: 48px; }
.search-page #results h2 { margin: 32px 0 8px; }
.search-page .ask { margin: 24px 0 0; }
.search-page .ask-form .btn { margin: 0; }
.search-page .ask-form .field { flex: 1 1 16em; }
.search-page .ask-form input[type=text] { flex: none; width: 100%; height: 48px; }
.visually-hidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0);
  white-space: nowrap; }
.ask[hidden], .ask [hidden] { display: none !important; }
.ask { margin: 24px 0 32px; max-width: var(--measure); }
.ask form { display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0 0; }
.ask input[type=text] { flex: 1 1 16em; height: 48px; }
.ask .ask-q { font-size: 22px; font-weight: 400; margin: 24px 0 8px; }
.ask .ask-answer p { margin: 0 0 16px; }
.ask .ask-answer sup a { text-decoration: none; padding: 0 1px; }
.ask .ask-sources { list-style: none; padding: 0; margin: 16px 0;
  border-top: 1px solid var(--grid); counter-reset: src; }
.ask .ask-sources li { padding: 8px 0; border-bottom: 1px solid var(--grid); font-size: 14px; }
.ask .ask-sources .n { display: inline-block; min-width: 2em; color: var(--ink-2); }
.ask .kind { font-size: 14px; color: var(--ink-2); margin-right: 8px; }
.ask .ask-rate { display: flex; gap: 8px; align-items: center; font-size: 14px; color: var(--ink-2); }
/* Tables and charts in an answer: ruled, no boxes; a chart is a dot per
   number on one scale. Every number is a source's own, with its quote. */
.ask .ask-fig { margin: 16px 0 24px; border-top: 1px solid var(--grid); padding-top: 16px; }
.ask .ask-fig figcaption { font-size: 14px; color: var(--ink-2); margin: 0 0 8px; }
.ask .ask-fig .note { font-size: 14px; color: var(--ink-2); margin: 8px 0 0; }
.ask .ask-tablewrap { overflow-x: auto; }
.ask .ask-answer table { width: 100%; border-collapse: collapse; font-size: 14px; margin: 0 0 16px; }
.ask .ask-answer th { text-align: left; font-weight: 400; font-size: 14px; color: var(--ink-2);
  border-bottom: 1px solid var(--border-control); padding: 8px 16px 8px 0; vertical-align: bottom; }
.ask .ask-answer td { border-bottom: 1px solid var(--grid); padding: 8px 16px 8px 0; vertical-align: top;
  line-height: 1.4; }
.ask .ask-answer td.num { white-space: nowrap; font-variant-numeric: tabular-nums; }
.ask .ask-answer td span { display: block; color: var(--ink-2); font-size: 14px; }
.ask .ask-chart { display: grid; gap: 8px; }
.ask .ask-chart .r { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); gap: 8px 16px;
  align-items: center; }
.ask .ask-chart .t { font-size: 14px; line-height: 1.4; }
.ask .ask-chart .t span { display: block; color: var(--ink-2); font-size: 14px; }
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
.ask .ask-chart .scale { display: flex; justify-content: space-between; font-size: 14px; color: var(--ink-2); }
@media (max-width: 640px) { .ask .ask-chart .r { grid-template-columns: 1fr; } }

table.db { width: 100%; border-collapse: collapse; font-size: 14px; }
table.db th { text-align: left; font-size: 14px; color: var(--ink-2); font-weight: 600;
  padding: 8px 16px 8px 0; border-bottom: 1px solid var(--grid); white-space: nowrap; }
table.db td { padding: 8px 16px 8px 0; border-bottom: 1px solid var(--grid); vertical-align: top; }
table.db td.nowrap { white-space: nowrap; }
.table-scroll { max-width: 100%; overflow-x: auto; }

/* Cited sources: always visible, a small numbered list. */
.cites { font-size: 14px; color: var(--ink-2); margin: 8px 0 0; max-width: var(--measure); }
.cites .label { margin: 16px 0 8px; }
.paper .cites .label { margin-top: 8px; }
.cites ol { margin: 0; padding-left: 24px; }
.cites li { margin: 0; }
.cites li::marker { color: var(--ink-2); }

.md blockquote { margin: 16px 0; padding: 0 0 0 16px; border-left: 2px solid var(--accent);
  color: var(--ink-1); max-width: var(--measure); }
.md h1 { font-size: 22px; }
.md h2 { border-bottom: 1px solid var(--grid); padding-bottom: 8px; }
.md h3, .md h4 { margin: 24px 0 8px; font-size: 16px; font-weight: 600; }
.md p { margin: 8px 0; }
.md hr { border: 0; border-top: 1px solid var(--grid); margin: 24px 0; }

/* Footer: four quiet columns and a one-line note (Bob, 2026-10-28). */
footer { margin: 56px 0 48px; padding-top: 24px; border-top: 1px solid var(--grid);
  font-size: 14px; color: var(--ink-2); }
.foot-cols { display: grid; grid-template-columns: 2fr 1fr 1fr 1fr; gap: 32px 24px; }
footer h2 { margin: 0 0 8px; font-size: 14px; font-weight: 600; color: var(--ink-1); }
footer ul { list-style: none; margin: 0; padding: 0; }
footer li { margin: 0 0 8px; }
footer a { color: var(--ink-2); }
footer a:hover { color: var(--accent); }
footer .rss { margin-left: 8px; }
.foot-note { margin: 32px 0 0; max-width: var(--measure); }
@media (max-width: 720px) { .foot-cols { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .foot-cols > div:first-child { grid-column: 1 / -1; } }

/* Researchers: People | Network, the section's two views. */
.au-tabs { display: flex; gap: 24px; border-bottom: 1px solid var(--grid); margin: 0 0 32px; }
.au-tabs a { display: flex; align-items: center; height: 40px; color: var(--ink-2); text-decoration: none;
  border-bottom: 2px solid transparent; margin-bottom: -1px; }
.au-tabs a.on { color: var(--ink-1); border-bottom-color: var(--accent); }
.au-tabs a:hover { color: var(--accent); }

/* The AI label: the same plain words everywhere, linked to /about/. */
.ai-chip { font-size: 14px; font-weight: 400; color: var(--ink-2); white-space: nowrap;
  vertical-align: baseline; }
h1 .ai-chip, h2 .ai-chip, h3 .ai-chip { margin-left: 8px; }
.ai-chip:hover { color: var(--accent); }

/* Stance: firm = filled, leaning = outlined, unknown = dashed outline so it
   never reads as a position. Always labelled in words. */
.stance-badge { display: inline-flex; align-items: center; font-size: 14px; font-weight: 600;
  line-height: 24px; padding: 0 8px; border: 1px solid transparent; border-radius: var(--radius);
  white-space: nowrap; font-variant-numeric: tabular-nums; vertical-align: baseline; }
.stance-badge.agree { background: var(--agree); border-color: var(--agree); color: var(--on-stance); }
.stance-badge.disagree { background: var(--disagree); border-color: var(--disagree); color: var(--on-stance); }
.stance-badge.mixed { background: var(--mixed); border-color: var(--mixed); color: var(--on-mixed); }
.stance-badge.lean_agree { border-color: var(--agree); color: var(--agree); }
.stance-badge.lean_disagree { border-color: var(--disagree); color: var(--disagree); }
.stance-badge.unknown { border: 1px dashed var(--unknown); color: var(--ink-2); }

/* StanceBar: split bar + labelled, numbered legend. */
.stance-bar { display: grid; gap: 8px; min-width: 180px; max-width: var(--measure); }
.stance-bar .bar { display: flex; height: 8px; gap: 2px; }
.stance-bar .bar span { display: block; border-radius: 1px; }
.stance-bar .legend { display: flex; column-gap: 16px; flex-wrap: wrap; font-size: 14px;
  line-height: 1.5; color: var(--ink-2); font-variant-numeric: tabular-nums; }
.stance-bar .legend > span { display: inline-flex; align-items: center; gap: 8px; }
.stance-bar .legend i { width: 8px; height: 8px; border-radius: 1px; }
.stance-bar .legend b { color: var(--ink-1); font-weight: 600; }
.stance-bar .agree { background: var(--agree); }
.stance-bar .mixed { background: var(--mixed); }
.stance-bar .disagree { background: var(--disagree); }

/* Paper pages: the explainer steps and the facts list. */
.path-step { display: grid; grid-template-columns: 32px 1fr; gap: 16px; padding: 16px 0;
  border-bottom: 1px solid var(--grid); margin: 0; }
.path-step .n { width: 32px; height: 32px; border-radius: var(--radius);
  border: 1px solid var(--border-ghost); color: var(--accent);
  display: flex; align-items: center; justify-content: center; font-size: 14px;
  font-variant-numeric: tabular-nums; }
.path-step > div:last-child { min-width: 0; }
.path-step .t { font-weight: 600; }
.path-step .why { font-size: 14px; color: var(--ink-2); margin-top: 8px; max-width: var(--measure); }
.storyboard .path-step { border-bottom: 0; }
.storyboard .connector { width: 1px; height: 16px; margin-left: 16px; background: var(--grid); }
.facts { display: grid; grid-template-columns: max-content 1fr; gap: 0 24px; margin: 16px 0;
  font-size: 14px; max-width: var(--measure); border-top: 1px solid var(--grid); }
.facts dt, .facts dd { margin: 0; padding: 8px 0; border-bottom: 1px solid var(--grid); }
.facts dt { color: var(--ink-2); }
.svg-chart { display: block; width: 100%; height: auto; margin: 8px 0;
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
        # the toggle comes before the menu it opens, so Tab reaches the links next
        f'<a class="nav-mobile-search" href="{root}/search/">Search</a>'
        '<button class="nav-toggle" aria-expanded="false" aria-controls="site-menu" '
        'onclick="__toggleNav(this)">Menu</button>'
        f'<div class="items" id="site-menu">{"".join(items)}{search_form_html(root)}</div>'
        '<noscript><style>.site-nav .items{display:flex!important}'
        '.site-nav .nav-toggle{display:none!important}</style></noscript>'
        "</div></nav>"
    )


def search_form_html(root):
    return (f'<form class="nav-search" role="search" action="{root}/search/">'
            '<input type="search" name="q" placeholder="Search the guide" '
            'aria-label="Search the guide" autocomplete="off"></form>')


def signup_html(heading="Weekly email"):
    """Newsletter signup (double opt-in, handled by the Convex backend).
    Works without JS as a plain form post; with JS it answers inline."""
    if not BACKEND_URL:
        return ""
    return f"""<section class="signup" id="newsletter">
<h2>{esc(heading)}</h2>
<p>One email a week with the new research, news and researchers' published positions,
and a short AI-written overview. Confirm by email; unsubscribe in one click.</p>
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
activity (pages viewed, links and buttons clicked, searches) with
<a href="https://posthog.com">PostHog</a>. There are no cookies and no profiles: your browser
gets a random id, and nothing you type into a form is recorded except search words. If your
browser sends Do Not Track or Global Privacy Control, nothing is logged at all.</p>
"""


def footer_html(root):
    """Four quiet columns (the five questions, each with its RSS feed;
    explore; data; subscribe) and a one-line note: the expanded footer of
    2026-10-21, back at Bob's request on 2026-10-28, linking only to places
    the site still has. Feeds, downloads and the newsletter are served by the
    backend, so only with it."""
    def li(href, label, extra=""):
        return f'<li><a href="{href}">{label}</a>{extra}</li>'
    questions = "".join(
        li(f"{root}/debate/{k}/", esc(v),
           f' <a class="rss" href="{esc(feed_url(question=k))}" '
           f'aria-label="RSS feed: {esc(v)}">RSS</a>' if BACKEND_URL else "")
        for k, v in CLAIM_QUESTIONS.items())
    explore = "".join(li(f"{root}/{h}", l) for h, l in [
        ("research/", "Research"), ("news/", "News"), ("authors/", "Researchers"),
        ("authors/network/", "Researcher network"), ("search/", "Search"), ("about/", "About")])
    data = ""
    if BACKEND_URL:
        data += (li(f"{BACKEND_URL}/export/papers.csv", "Papers (CSV)")
                 + li(f"{BACKEND_URL}/export/authors.csv", "Researchers (CSV)")
                 + li(f"{root}/llms.txt", "For AI assistants"))
    data += li("https://github.com/bob-rietveld/wemustactnow", "Source code")
    subscribe = ""
    if BACKEND_URL:
        subscribe = ('<div><h2>Subscribe</h2><ul>'
                     + li(f"{root}/index.html#newsletter", "Weekly email")
                     + li(esc(feed_url()), "RSS: everything") + "</ul></div>")
    return f"""<footer>
<div class="foot-cols">
<div><h2>The five questions</h2><ul>{questions}</ul></div>
<div><h2>Explore</h2><ul>{explore}</ul></div>
<div><h2>Data</h2><ul>{data}</ul></div>
{subscribe}
</div>
<p class="foot-note">An unofficial field guide to the debate around the
<a href="https://wemustactnow.ai">wemustactnow.ai</a> open letter, updated daily.
Summaries and profiles are <a href="{root}/about/#ai-labels">AI-written and labelled</a>.
<a href="{root}/about/">How this guide works</a></p>
</footer>"""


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


# The short type word in a paper row's meta line ("Working paper · NBER · 16
# Oct 2026"). AI labs' own research keeps its "not peer reviewed" label.
ROW_TYPES = {"working-paper": "Working paper", "preprint": "Preprint",
             "lab-research": "Lab report, not peer reviewed", "industry-report": "Report",
             "journal": "Journal article", "conference": "Conference paper", "book": "Book",
             "registry": "Study registration", "unknown": ""}


MONTH_NUMBERS = {m.lower(): i for i, m in enumerate(MONTHS, 1)}


def sort_date(date_str):
    """A sortable 'YYYY-MM-DD' / 'YYYY-MM' / 'YYYY' from an ISO date or the
    month-only dates some sources give ('September 2026', 'Sep 2026')."""
    d = str(date_str or "").strip()
    if re.match(r"\d{4}-\d{2}", d):
        return d[:10]
    m = re.fullmatch(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", d)
    if m and m.group(1).lower() in MONTH_NUMBERS:
        return f"{m.group(2)}-{MONTH_NUMBERS[m.group(1).lower()]:02d}"
    m = re.search(r"\d{4}", d)
    return m.group() if m else ""


def newest_first(items):
    return sorted(items, key=lambda r: (sort_date(r.get("date")), r.get("collected") or ""),
                  reverse=True)


def linkable_news(articles):
    """News items whose link names the outlet: Google News redirect links
    (news.google.com/rss/...) hide where a story is from, so they are left
    out of the lists."""
    return [a for a in articles if "news.google.com" not in (a.get("url") or "")]


def paper_row_meta(p, date=None):
    vt = venue_type(p.get("source"), p.get("venue"))
    return " · ".join(x for x in (ROW_TYPES.get(vt, ""), source_name(paper_source(p), venue=True),
                                  date if date is not None else fmt_date(p.get("date"))) if x)


def news_row_meta(a, date=None):
    return " · ".join(x for x in ("Podcast" if a.get("kind") == "podcast" else "",
                                  source_name(a.get("show") or a.get("outlet")),
                                  date if date is not None else fmt_date((a.get("date") or "")[:10])) if x)


def reroot(body, prefix):
    """Prefix every relative href in a body (written for one level) so it
    works from a page `prefix` deeper."""
    return re.sub(r'href="(?![a-z]+:|#|/)', 'href="' + prefix, body)


def write_list(d, title, active, h1, lead, rows, noun, **kw):
    """A list page plus its static pages 2..n at page/<n>/ for readers
    without JavaScript."""
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(page(title, active, discovery.list_page(h1, lead, rows, noun, **kw)),
                                  encoding="utf-8")
    pk = {k: v for k, v in kw.items() if k in ("prev", "next_")}
    for n, body in discovery.list_subpages(h1, lead, rows, **pk):
        sub = d / "page" / str(n)
        sub.mkdir(parents=True, exist_ok=True)
        (sub / "index.html").write_text(
            page(f"{h1}, page {n} · AI & the Economy", active, reroot(body, "../../"), root="../../.."),
            encoding="utf-8")


def build_research(papers, slugs):
    questions = item_questions()
    rows = [discovery.row(
        p.get("title") or "", "p/" + slugs[p["key"]] + "/",
        discovery.summary_sentence(p.get("summary") or p.get("abstract") or ""),
        paper_row_meta(p), questions.get(("paper", p["key"]), []),
        search=", ".join(a.get("name", "") for a in (p.get("authors") or [])[:6]))
        for p in newest_first(papers)]
    write_list(OUT / "research", "Research · AI & the Economy", "research",
               "Research", 'Studies and reports on AI and the economy, newest first. Summaries are '
               '<a href="../about/#ai-labels">AI-written</a>.', rows, "research",
               placeholder="Title, author or keyword")


# The meta line's type word on a paper page: working papers and preprints say
# they are not peer reviewed, as AI labs' own reports already do.
PAGE_TYPES = dict(ROW_TYPES, **{"working-paper": "Working paper, not peer reviewed",
                                "preprint": "Preprint, not peer reviewed"})


def build_paper_pages(papers, slugs, paper_explainers):
    """One page per published paper (design brief section 3): the question it
    informs, the title, one meta line, the one filled button, the AI-written
    plain-words summary and explainer, and the abstract."""
    root = "../../.."
    questions = item_questions()
    for p in papers:
        key = p.get("key")
        slug = slugs.get(key)
        if not slug:
            continue
        title = discovery.display_title(p.get("title") or key)
        url = p.get("url") or ""
        vt = venue_type(p.get("source"), p.get("venue"))
        year = paper_year(p.get("date"))

        names = [a.get("name") or "" for a in (p.get("authors") or []) if a.get("name")]
        authors = []
        for name in names[:3]:
            path = ux.author_path(name)
            authors.append(f'<a href="{root}/{path}">{esc(name)}</a>' if path else esc(name))
        author_line = ", ".join(authors) + (" et al." if len(names) > 3 else "")
        meta = " · ".join(x for x in (author_line, esc(source_name(paper_source(p), venue=True)),
                                      str(year or ""), esc(PAGE_TYPES.get(vt, ""))) if x)

        qs = questions.get(("paper", key)) or []
        q = qs[0] if qs else None
        back = (f'<p class="back"><a href="{root}/debate/{q}/">{esc(CLAIM_QUESTIONS[q])}</a></p>' if q
                else f'<p class="back"><a href="../../">Research</a></p>')
        end = (f'<p class="next">Back to: <a href="{root}/debate/{q}/">{esc(CLAIM_QUESTIONS[q])}</a></p>' if q
               else f'<p class="next">Back to: <a href="../../">all research</a></p>')

        ai = ai_chip(root)
        summary = discovery.strip_label(html.unescape(p.get("summary") or "").strip())
        parts = []
        if summary:
            parts.append(f'<h2>In plain words {ai}</h2><p>{esc(summary)}</p>')
        ex = paper_explainers.get(key) or {}
        for field, heading in (("question", "What they asked"), ("approach", "How they did it"),
                               ("findings", "What they found"), ("limitations", "Limits")):
            if ex.get(field):
                parts.append(f'<h2>{heading} {ai}</h2><p>{esc(html.unescape(ex[field]))}</p>')
        abstract = discovery.strip_label(html.unescape(p.get("abstract") or "").strip())
        if abstract and abstract != summary:
            heading = "From the source" if p.get("source") in ("lab", "manual") else "Abstract"
            parts.append(f'<h2>{heading}</h2><p>{esc(abstract)}</p>')

        read = (f'<p class="actions"><a class="btn primary" href="{esc(url)}" rel="noopener">'
                f'Read the paper</a></p>' if url else "")
        body = f"""
{back}
<h1>{esc(title)}</h1>
<p class="lead">{meta}</p>
{read}
{"".join(parts)}
{end}
"""
        pd = OUT / "research" / "p" / slug
        pd.mkdir(parents=True, exist_ok=True)
        (pd / "index.html").write_text(
            page(f"{title} · AI & the Economy", "research", body, root=root),
            encoding="utf-8")


def build_news(articles):
    questions = item_questions()
    rows = []
    for a in newest_first(linkable_news(articles)):
        src = source_name(a.get("show") or a.get("outlet"))
        rows.append(discovery.row(
            a.get("title") or "", a.get("url") or "",
            discovery.summary_sentence(a.get("summary") or a.get("description") or "", source=src),
            news_row_meta(a), questions.get(("news", a["key"]), []), external=True))
    write_list(OUT / "news", "News · AI & the Economy", "news",
               "News", "Coverage of AI's effect on jobs, the economy and rules, newest first. Summaries are "
               '<a href="../about/#ai-labels">AI-written</a>.', rows, "news",
               placeholder="Title, outlet or keyword")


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
    "mecep.org": "MECEP", "rúv.is": "RÚV", "ruv.is": "RÚV", "euobserver.com": "EUobserver",
    "ua.news": "UA.News", "layoffs.fyi": "Layoffs.fyi", "economy.ac": "Economy.ac",
    "ceoworld magazine": "CEOWORLD magazine", "techcrunch": "TechCrunch", "techradar": "TechRadar",
    "smartcompany": "SmartCompany", "wowt": "WOWT", "the next web": "The Next Web",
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
    # a bare domain ("example.org") shows as its name
    m = re.fullmatch(r"([\w-]+)\.(?:com|org|net|co\.uk)", raw, re.I)
    if m:
        raw = m.group(1)
    if raw == raw.lower() and re.search(r"[a-z]", raw):
        words = raw.split(" ")
        raw = " ".join(w if (i and w in SMALL_WORDS) else w[:1].upper() + w[1:]
                       for i, w in enumerate(words))
    # broadcasters and institutions known by their letters ("Bbc" → "BBC")
    return re.sub(r"[\w&]+", lambda w: w.group().upper()
                  if w.group().casefold() in OUTLET_ACRONYMS else w.group(), raw)


OUTLET_ACRONYMS = {"bbc", "cbo", "oecd", "imf", "wef", "npr", "cnn", "cnbc", "wsj", "nyt", "abc", "cbs",
                   "nbc", "pbs", "afp", "edb", "ilo", "nber", "hbr", "kpmg", "bcg", "iza", "cepr",
                   "ecb", "rsa"}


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

STANCE_ORDER = ["agree", "lean_agree", "mixed", "lean_disagree", "disagree"]
STANCE_LABELS = {
    "agree": "agrees", "lean_agree": "leans agree", "mixed": "it's complicated",
    "lean_disagree": "leans disagree", "disagree": "disagrees", "unknown": "unknown",
}


def stance_bar(counts, total=None):
    """Design-system StanceBar: a split bar (agree / it's complicated /
    disagree, leaning positions folded into their side) with a numbered,
    labelled legend. `counts` maps stance -> number; `total` adds the
    denominator in words."""
    agree = counts.get("agree", 0) + counts.get("lean_agree", 0)
    mixed = counts.get("mixed", 0)
    disagree = counts.get("disagree", 0) + counts.get("lean_disagree", 0)
    coded = agree + mixed + disagree
    if not coded:
        return '<p class="meta">No published positions yet.</p>'
    segs = [("agree", agree, "agree"), ("mixed", mixed, "it's complicated"),
            ("disagree", disagree, "disagree")]
    bar = "".join(f'<span class="{k}" style="flex:{n}"></span>' for k, n, _ in segs if n)
    legend = "".join(f'<span><i class="{k}"></i><b>{n}</b> {lbl}</span>' for k, n, lbl in segs)
    if total is not None:
        legend += f'<span class="of">{coded} of the {total} researchers we follow have a position</span>'
    label = f"{agree} agree, {mixed} it's complicated, {disagree} disagree"
    return (f'<div class="stance-bar"><div class="bar" role="img" aria-label="{label}">{bar}</div>'
            f'<div class="legend">{legend}</div></div>')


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
                "dashboard", "signatures", "network", "paper",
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


def ai_chip(root=".."):
    return (f'<a class="ai-chip" href="{root}/about/" '
            'title="Written by an AI agent, evidence-cited — see about &amp; methods">AI-written</a>')


def load_evidence_rows():
    path = ROOT / "research" / "paper" / "evidence_table.csv"
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        # withdrawn studies stay in the living paper's table for the record
        # but are never shown as evidence
        return [r for r in csv.DictReader(f) if r.get("publication_status") != "withdrawn"]


def reuse_about_html():
    """One sentence for the few who reuse the data (the Downloads and API &
    MCP pages were cut on 2026-10-24 and redirect here)."""
    if not BACKEND_URL:
        return ""
    return (f'<p id="reuse">To reuse what is published here, follow the <a href="{esc(feed_url())}">RSS feed</a> '
            f'of new papers and news, connect an AI assistant to <code>{BACKEND_URL}/mcp</code>, or read the '
            f'plain-text overview at <a href="../llms.txt">llms.txt</a>; no key is needed.</p>')


def build_about(sigs, n_researchers=400):
    """About (design brief section 3): prose only. The letter with its
    labelled summary, how the guide works, usage statistics, the weekly email."""
    d = OUT / "about"
    d.mkdir(parents=True, exist_ok=True)
    md_path = ROOT / "content" / "letter.md"
    letter = (md_to_html(md_path.read_text(encoding="utf-8")) if md_path.exists()
              else '<p class="muted">Letter text not collected yet.</p>')
    letter = re.sub(r"<h1>.*?</h1>", "", letter, count=1)
    # the letter's own sections sit under this page's "The letter"
    letter = re.sub(r"<h2>(.*?)</h2>", r"<h3>\1</h3>", letter)
    letter = re.sub(r"<p><em>This summary is AI-written\.</em></p>\s*", "", letter)
    letter = re.sub(r"(<h3>What it says, in plain language)</h3>", r"\1 " + ai_chip("..") + "</h3>", letter)
    active = [x for x in sigs if x.get("active", True)]
    countries = {x.get("country") for x in active if x.get("country") and x.get("country") != "Unknown"}
    newsletter = ""
    if BACKEND_URL:
        newsletter = f"""{signup_html()}
<p class="meta">The weekly email is sent with <a href="https://resend.com">Resend</a>. We store only your
email address, its confirmation status and dates, use it for nothing but the email, and never share or
publish it. Every email has a one-click unsubscribe link.</p>"""
    body = f"""
<h1>About this guide</h1>
<p class="lead">An independent guide to the debate around the We Must Act Now open letter.</p>
<p>It takes no side on whether AI will raise productivity, destroy jobs, widen inequality, need rules now
or arrive fast. It shows what the research says and where researchers stand, with sources. It is not
affiliated with the letter's organisers.</p>

<h2>The letter</h2>
<p class="meta">{len(active):,} people from {len(countries)} countries have signed
<a href="https://wemustactnow.ai">the letter</a> so far; we check the list every day.</p>
<div class="md">{letter}</div>

<h2 id="ai-labels">How this guide works</h2>
<p>Every day, new papers are found in OpenAlex, arXiv and NBER, in the economic research AI labs and
institutes publish themselves, and in papers saved by the editor. Each one is read for whether it bears
on one of the five questions, and only those that do appear here. Reports from AI labs have not been
peer reviewed, and say so wherever they are listed. News comes from news search and public feeds,
checked the same way.</p>
<p>An AI model (Claude) writes the summaries, the short answers, the researcher profiles and the
explanations of each paper, always from cited sources. Everything it writes is marked
<a class="ai-chip" href="#ai-labels">AI-written</a>, in the same words everywhere.</p>
<p>The researchers are a curated group, not a survey: {n_researchers} economists and scientists around the
letter's signatories and their co-authors. A researcher's position on a question is recorded only from
what they have published or said in public, always with a source, and never from their signature
alone. No position on record means we found no source, not that they are neutral.</p>
<p>Records are never silently rewritten: a correction is added as a new, dated record. The data lives in
the guide's database; the code that builds this site is public on
<a href="https://github.com/bob-rietveld/wemustactnow">GitHub</a>. If something about you or your
work is wrong, please <a href="https://github.com/bob-rietveld/wemustactnow/issues">ask for a
correction</a>.</p>
{reuse_about_html()}
{analytics_about_html()}
{newsletter}
"""
    (d / "index.html").write_text(
        page("About · AI & the Economy", "about", body), encoding="utf-8")


def claim_rows(root, claim_notes, stance_latest, graph):
    """The five questions as numbered rows: the question, the note's first
    answer sentence, the published positions, and the denominator in words."""
    n_nodes = (graph or {}).get("stats", {}).get("nodes", 0) or len((graph or {}).get("nodes", []))
    claim_texts = (graph or {}).get("claims", {})
    rows = []
    for i, c in enumerate(CLAIMS_ORDER, 1):
        note = claim_notes.get(c) or {}
        sentences = re.split(r"(?<=[.?!])\s+", note.get("summary_md") or "")
        lead = next((x for x in sentences if not x.endswith("?")), "")
        # the notes are written for the old "claim" framing; say it in the
        # site's words (Questions, the researchers we follow)
        lead = discovery.summary_sentence(note_words(discovery.plain(lead)), 140)
        tally = {}
        for (aid, cl), r in stance_latest.items():
            if cl == c and r.get("stance") in STANCE_ORDER:
                tally[r["stance"]] = tally.get(r["stance"], 0) + 1
        n = sum(tally.values())
        rows.append(
            f'<li><span class="qnum">{i}</span><div>'
            f'<a class="t" href="{root}/debate/{c}/">{esc(CLAIM_QUESTIONS[c])}</a>'
            f'<p class="s">{esc(lead or claim_texts.get(c, ""))}</p>'
            f'{stance_bar(tally, n_nodes)}</div></li>')
    return f'<ol class="questions" id="h-questions">{"".join(rows)}</ol>'


# The claim notes were written for the old "claim" framing; the pages say it
# in the site's words (design brief section 5), and spell out the two
# acronyms the brief bans unless explained, once per block.
NOTE_WORDS = [(r"\bin our network\b", "among the researchers we follow"),
              (r"\bour network\b", "the researchers we follow"),
              (r"\bclaims\b", "questions"), (r"\bclaim\b", "question")]
SPELLED_OUT = [("AGI", "AGI (artificial general intelligence)"),
               ("TFP", "TFP (total factor productivity, output beyond what labour and capital explain)")]


def note_words(text):
    text = text or ""
    for rx, repl in NOTE_WORDS:
        text = re.sub(rx, repl, text)
    for word, full in SPELLED_OUT:
        text = re.sub(r"\b%s\b(?! \()" % word, full, text, count=1)
    return text


def short_answer(summary_md, limit=40):
    """The note's answer in 1-2 sentences of at most `limit` words, skipping
    the opening sentence when it only restates the question."""
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", note_words(summary_md).strip())
                 if x and not x.rstrip().endswith("?")]
    out = []
    for x in sentences:
        if out and len(" ".join(out + [x]).split()) > limit:
            break
        out.append(x)
        if len(out) == 2:
            break
    return " ".join(out)


def surnames(p):
    out = set()
    for a in (p.get("authors") or [])[:4]:
        name = a.get("name") if isinstance(a, dict) else str(a)
        last = (name or "").split()[-1:] or [""]
        if len(last[0]) > 2:
            out.add(last[0])
    return out


def followed_names(graph):
    """Casefolded full names and 'initial surname' keys of the researchers we follow."""
    out = set()
    for n in (graph or {}).get("nodes", []):
        parts = (n.get("name") or "").casefold().replace(".", " ").split()
        if len(parts) >= 2:
            out.add(" ".join(parts))
            out.add(parts[0][0] + " " + parts[-1])
    return out


def by_followed(p, followed):
    for a in (p.get("authors") or []):
        parts = ((a.get("name") if isinstance(a, dict) else str(a)) or "").casefold().replace(".", " ").split()
        if len(parts) >= 2 and (" ".join(parts) in followed or parts[0][0] + " " + parts[-1] in followed):
            return True
    return False


def side_papers(c, note, papers, paper_stances, stance_latest, papers_by_key=None, graph=None):
    """Up to three papers per side (agree / disagree), all chosen by the
    editorial layer, in this order: papers the question's note cites whose
    author that side's paragraph names; then the papers cited as evidence for
    researchers' positions on that side (named researchers first, firm before
    leaning; a work outside the published set links to its source); then
    note-cited papers placed by the AI reading of their finding, only when an
    author is one of the researchers we follow. Never padded; no paper appears
    on both sides."""
    by_key = {p["key"]: p for p in papers}
    by_url = {p.get("url"): p for p in papers if p.get("url")}
    texts = {"agree": (note or {}).get("agree_md") or "", "disagree": (note or {}).get("disagree_md") or ""}
    followed = followed_names(graph)
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}

    def coded(p):
        s = (((paper_stances.get(p["key"]) or {}).get("stances") or {}).get(c) or {})
        return {"supports": "agree", "contradicts": "disagree"}.get(s.get("stance"))

    def named(names, side):
        return any(re.search(r"\b%s\b" % re.escape(n), texts[side]) for n in names if n)

    out, used = {"agree": [], "disagree": []}, set()

    def add(p, side):
        if p and side and p["key"] not in used and len(out[side]) < 3:
            out[side].append(p)
            used.add(p["key"])

    cited = [by_key.get(ref.get("paper_key")) or by_url.get(ref.get("url"))
             for ref in (note or {}).get("sources") or []]
    cited = [p for p in cited if p]
    later = []
    for p in cited:
        names = surnames(p)
        in_a, in_d = named(names, "agree"), named(names, "disagree")
        if in_a != in_d:
            add(p, "agree" if in_a else "disagree")
        else:
            later.append(p)
    side_of = {"agree": "agree", "lean_agree": "agree", "disagree": "disagree", "lean_disagree": "disagree"}
    evidence = []
    for (aid, cl), r in stance_latest.items():
        side = side_of.get(r.get("stance")) if cl == c else None
        if not side:
            continue
        surname = ((nodes.get(aid) or {}).get("name") or aid.replace("-", " ")).split()[-1:]
        rank = (not named(surname, side), r.get("stance", "").startswith("lean"))
        for ev in r.get("evidence") or []:
            if isinstance(ev, dict):
                evidence.append((rank, side, ev))
    for _, side, ev in sorted(evidence, key=lambda e: e[0]):
        w = by_key.get(ev.get("paper_key")) or by_url.get(ev.get("url"))
        if not w:
            w = (papers_by_key or {}).get(ev.get("paper_key"))
            w = w if w and w.get("title") and (w.get("url") or w.get("doi")) else None
        add(w, side)
    for p in later:
        if by_followed(p, followed):
            add(p, coded(p))
    return out


# Publisher names shown for a work outside the published set only when they
# look like a real publisher or series (works records carry whatever the
# upstream index says, e.g. a blog's tagline).
KNOWN_VENUE = re.compile(
    r"(?i)\b(NBER|National Bureau|Journal|Review|Econometrica|Economica|Science|Nature|Proceedings|"
    r"Brookings|Quarterly|Letters|Annual|Handbook|University|Press|Institute|Bank|Fund|OECD|IMF|"
    r"Foundation|arXiv|SSRN|Working Papers?|Policy|Economics|Economic|Management|PNAS|Association)\b")


def work_venue(p):
    name = source_name(p.get("venue") or "", venue=True)
    return name if KNOWN_VENUE.search(name) else ""


def paper_rows(ps, slugs, root, published):
    """Key-paper rows: title, then type · publisher · year. A cited work that
    is not in the published set links to its source instead of a page here."""
    rows = []
    for p in ps:
        year = str(paper_year(p.get("date")) or p.get("year") or "")
        if p["key"] in published:
            rows.append(discovery.row(p.get("title") or "", f'{root}/research/p/{slugs[p["key"]]}/',
                                      meta=paper_row_meta(p, year)))
        else:
            url = p.get("url") or ("https://doi.org/" + p["doi"] if p.get("doi") else "")
            meta = " · ".join(x for x in (work_venue(p), year) if x)
            rows.append(discovery.row(p.get("title") or "", url, meta=meta, external=True))
    return "".join(rows)


def short_side(n):
    if n >= 3:
        return ""
    if n == 0:
        return '<p class="meta">We have not found a study that argues this side yet.</p>'
    return (f'<p class="meta">Only {n} {"study" if n == 1 else "studies"} we have found '
            f'{"argues" if n == 1 else "argue"} this side.</p>')


def profile_affiliation(role_line):
    """The institution part of a profile's role line ('Director of Research,
    Harvard Skills Lab' → 'Harvard Skills Lab'; 'Professor at MIT' → 'MIT')."""
    role = (role_line or "").strip()
    if " at " in role:
        return role.rsplit(" at ", 1)[1].strip()
    if ", " in role:
        return role.split(", ", 1)[1].strip()
    return role


def link_researchers(html_text, members, nodes, root, limit=4):
    """Link the first mention of each researcher's surname in a rendered
    paragraph to their profile: only researchers with a position on this
    question and a profile page, only surnames no two of them share, and at
    most `limit` per paragraph (the page's link budget). Text inside tags and
    existing links is left alone."""
    by_surname = defaultdict(list)
    for aid in members:
        name = (nodes.get(aid) or {}).get("name") or ""
        if name and (OUT / "authors" / aid).exists():
            by_surname[name.split()[-1]].append(aid)
    targets = {sn: ids[0] for sn, ids in by_surname.items() if len(ids) == 1 and len(sn) > 2}
    if not targets:
        return html_text
    # "Del Rio-Chanona", "van Reenen": the particle belongs to the name
    rx = re.compile(r"(?:\b(?:[Dd](?:el|e|i|a)|[Vv]an|[Vv]on) )?\b(%s)\b"
                    % "|".join(re.escape(t) for t in sorted(targets, key=len, reverse=True)))
    done, out, depth = set(), [], 0
    for part in re.split(r"(<[^>]+>)", html_text):
        if part.startswith("<"):
            depth += 1 if re.match(r"<a\b", part) else -1 if part.startswith("</a") else 0
            out.append(part)
            continue
        if depth:
            out.append(part)
            continue
        def sub(m):
            sn = m.group(1)
            if sn in done or len(done) >= limit:
                return m.group(0)
            done.add(sn)
            return f'<a href="{root}/authors/{targets[sn]}/">{m.group(0)}</a>'
        out.append(rx.sub(sub, part))
    return "".join(out)


def drop_stale_none(md, side, count):
    """Claim notes are refreshed every two weeks, positions weekly: drop a
    note's 'No researcher ... has a documented disagree position' sentence
    once the bar above shows one, so the page never contradicts itself."""
    if not md or not count:
        return md
    return re.sub(r"No researcher[^.]*?has a documented %s position[^.]*\.\s*" % side, "", md)


def build_debate(claim_notes, stance_latest, graph, papers, papers_by_key, evidence_rows, slugs,
                 datapoints=None, paper_stances=None, people=None):
    """One page per question (design brief section 3): the short answer and
    the positions bar above the fold, each side's reasons with three key
    papers, the open questions, one chart titled by its finding, a few
    researchers per side, and the way to the next question."""
    d = OUT / "debate"
    d.mkdir(parents=True, exist_ok=True)
    root = "../.."
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
    n_nodes = (graph or {}).get("stats", {}).get("nodes", len(nodes))
    questions = item_questions()
    published = {p["key"] for p in papers}
    ai = ai_chip(root)
    sides = [("agree", ["agree", "lean_agree"]), ("mixed", ["mixed"]),
             ("disagree", ["disagree", "lean_disagree"])]
    side_word = {"agree": "agree", "mixed": "it's complicated", "disagree": "disagree"}

    for idx, c in enumerate(CLAIMS_ORDER):
        cd = d / c
        cd.mkdir(parents=True, exist_ok=True)
        note = claim_notes.get(c) or {}
        tally = {}
        members = {k: [] for k, _ in sides}
        for (aid, cl), r in stance_latest.items():
            st = r.get("stance")
            if cl != c or st not in STANCE_ORDER:
                continue
            tally[st] = tally.get(st, 0) + 1
            side = next(k for k, keys in sides if st in keys)
            members[side].append((aid, st))
        coded = sum(tally.values())

        answer = short_answer(note.get("summary_md"))
        answer_html = (f'<p>{root_links(md_inline(answer), root)}</p>' if answer else
                       '<p>No short answer has been written for this question yet.</p>')
        picks = side_papers(c, note, papers, paper_stances or {}, stance_latest, papers_by_key, graph)
        coded_ids = [aid for side in members for aid, _ in members[side]]

        def block(heading, md, side):
            md = drop_stale_none(md, side, len(members[side]))
            text = link_researchers(emd(note_words(md), root), coded_ids, nodes, root) if md else ""
            return (f'<h2>{heading} {ai}</h2>' + (f'<div class="md">{text}</div>' if text else "")
                    + (f'<ul class="rows">{paper_rows(picks[side], slugs, root, published)}</ul>' if picks[side] else "")
                    + short_side(len(picks[side])))

        unknown = ""
        bullets = re.findall(r"^\s*[-*]\s+(.*)$", note.get("open_questions_md") or "", re.M)[:4]
        if bullets:
            unknown = (f'<h2>What nobody knows yet {ai}</h2><ul>'
                       + "".join(f'<li>{root_links(md_inline(note_words(b)), root)}</li>' for b in bullets)
                       + '</ul>')

        title, fig, fig_note = viewpoints.chart(c, datapoints or {}, papers, root, slugs)
        chart_html = (f'<section class="vp-section"><h2>{esc(title)}</h2>{fig}'
                      f'<p class="meta">{fig_note}</p></section>') if fig else ""

        def who_line(side):
            ms = members[side]
            if not ms:
                return ""
            ms.sort(key=lambda m: (not (OUT / "authors" / m[0]).exists(), m[1].startswith("lean_"),
                                   ((nodes.get(m[0]) or {}).get("name") or m[0]).lower()))
            names = []
            for aid, _ in ms[:3]:
                node = nodes.get(aid) or {}
                name = esc(node.get("name") or aid)
                if (OUT / "authors" / aid).exists():
                    name = f'<a href="{root}/authors/{aid}/">{name}</a>'
                prof = (people or {}).get(aid) or {}
                inst = profile_affiliation(prof.get("role_line")) or node.get("inst") or ""
                names.append(name + (f'<span class="muted">, {esc(inst)}</span>' if inst else ""))
            n = len(ms)
            return (f'<li><span class="stance-badge {side}">{side_word[side]}</span> '
                    f'{n} {"researcher" if n == 1 else "researchers"}, including {" · ".join(names)}</li>')

        who = "".join(who_line(k) for k, _ in sides)
        researchers = (f'<h2>Researchers</h2>'
                       f'<p class="meta">Each count is researchers whose published work takes a position; '
                       f'the rest have none on record.</p>'
                       + (f'<ul class="who">{who}</ul>'
                          f'<p><a href="{root}/authors/?question={c}">See all {coded} on Researchers</a></p>'
                          if who else ""))

        n_research = sum(1 for p in papers if c in questions.get(("paper", p["key"]), []))
        prev_q = CLAIMS_ORDER[idx - 1] if idx > 0 else None
        next_q = CLAIMS_ORDER[idx + 1] if idx + 1 < len(CLAIMS_ORDER) else None
        nav = "".join(
            f'<a href="../{q}/">{label}: {esc(CLAIM_QUESTIONS[q])}</a>'
            for q, label in ((prev_q, "Previous question"), (next_q, "Next question")) if q)

        body = f"""
<p class="back"><a href="{root}/index.html#h-questions">All five questions</a></p>
<h1>{esc(CLAIM_QUESTIONS[c])}</h1>
<style>{viewpoints.CSS}</style>
<h2 class="first">The short answer {ai}</h2>
{answer_html}
{stance_bar(tally)}
<p class="meta">{coded} of the {n_nodes} researchers we follow have a published position; the rest have none on record.</p>
{block("Why some researchers agree", note.get("agree_md"), "agree")}
{block("Where they disagree", note.get("disagree_md"), "disagree")}
{unknown}
{chart_html}
{researchers}
<p class="next"><a href="{root}/research/?question={c}">All research on this question ({n_research})</a></p>
<nav class="pager qnav" aria-label="Questions">{nav}</nav>
"""
        (cd / "index.html").write_text(
            page(f"{CLAIM_QUESTIONS[c]} · AI & the Economy", "debate", body, root=root),
            encoding="utf-8")


def _plain(text):
    return re.sub(r"[*_`#>\[\]()]", " ", text or "")


def build_authors(people, graph, stance_latest, papers, papers_by_key, news=(), slugs=None):
    """The researchers section: a searchable directory of every researcher on
    the co-authorship map, the map itself at authors/network/ (cut on
    2026-10-24, back as the section's Network view on 2026-10-28 at Bob's
    request), and one profile page per profiled researcher at authors/<id>/."""
    d = OUT / "authors"
    d.mkdir(parents=True, exist_ok=True)
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
    profiled = [p for p in people.values() if p.get("author_id") in nodes]
    profiled.sort(key=lambda p: (p.get("name") or "").lower())
    profiled_ids = {p["author_id"] for p in profiled}
    slugs = slugs or {}
    published = {pp["key"]: slugs[pp["key"]] for pp in papers if pp["key"] in slugs}

    def n_coded(aid):
        return sum(1 for c in CLAIMS_ORDER
                   if (stance_latest.get((aid, c)) or {}).get("stance") not in (None, "unknown"))

    side_word = {"agree": "agrees", "lean_agree": "agrees", "mixed": "it's complicated",
                 "lean_disagree": "disagrees", "disagree": "disagrees"}

    def source_link(ev_list):
        """The first cited source of a position, as one link."""
        for ev in ev_list or []:
            if not isinstance(ev, dict):
                continue
            w = papers_by_key.get(ev.get("paper_key")) if ev.get("paper_key") else None
            if w:
                if w.get("key") in published:
                    return (f'<a href="../../research/p/{published[w["key"]]}/">'
                            f'{esc(discovery.display_title(w.get("title") or ""))}</a>')
                href = html.unescape(w.get("url") or ("https://doi.org/" + w["doi"] if w.get("doi") else ""))
                t = esc(discovery.display_title(w.get("title") or "Source"))
                return f'<a href="{esc(href)}" rel="noopener">{t}</a>' if href else t
            if ev.get("url"):
                return f'<a href="{esc(ev["url"])}" rel="noopener">{esc(ev.get("title") or "Source")}</a>'
        return ""

    for p in profiled:
        aid = p["author_id"]
        node = nodes.get(aid) or {}
        pd = d / aid
        pd.mkdir(parents=True, exist_ok=True)
        # the profile's own role line names the affiliation; the co-authorship
        # map's institution (from the latest paper) only when there is none
        role = p.get("role_line") or node.get("inst") or ""
        meta = esc(role)
        own = next((l for l in p.get("links") or [] if l.get("url")), None)
        own_html = (f'<p class="meta"><a href="{esc(own["url"])}" rel="noopener">Their own page</a></p>'
                    if own else "")

        rows = []
        for c in CLAIMS_ORDER:
            r = stance_latest.get((aid, c)) or {}
            s_ = r.get("stance")
            if s_ in side_word:
                why = discovery.summary_sentence(r.get("rationale") or "", 200)
                src = source_link(r.get("evidence"))
                rows.append(
                    f'<li><a class="t" href="../../debate/{c}/">{esc(CLAIM_QUESTIONS[c])}</a>'
                    f'<p class="s"><span class="stance-badge {esc(s_)}">{side_word[s_]}</span> {esc(why)}</p>'
                    + (f'<p class="meta">Source: {src}</p>' if src else "") + '</li>')
            else:
                rows.append(
                    f'<li><a class="t" href="../../debate/{c}/">{esc(CLAIM_QUESTIONS[c])}</a>'
                    f'<p class="s"><span class="stance-badge unknown">no published position</span></p></li>')

        works = []
        for w in p.get("notable_works") or []:
            wp = papers_by_key.get(w.get("paper_key")) if "paper_key" in w else w
            if not wp or not wp.get("title"):
                continue
            if wp.get("key") in published:
                works.append(discovery.row(wp["title"], f'../../research/p/{published[wp["key"]]}/',
                                           meta=paper_row_meta(wp, str(paper_year(wp.get("date")) or ""))))
            else:
                year = str(paper_year(wp.get("date")) or wp.get("year") or "")
                works.append(discovery.row(
                    wp["title"], wp.get("url") or "", external=True,
                    meta=" · ".join(x for x in (source_name(wp.get("venue") or "", venue=True), year) if x)))
        seen = {w.get("paper_key") for w in p.get("notable_works") or []}
        for pp in sorted((pp for pp in papers if (p.get("name") or "") in (pp.get("seed_authors") or [])
                          and pp["key"] not in seen), key=lambda pp: pp.get("date") or "", reverse=True):
            works.append(discovery.row(pp.get("title") or "", f'../../research/p/{published[pp["key"]]}/',
                                       meta=paper_row_meta(pp, str(paper_year(pp.get("date")) or ""))))
        works_html = f'<h2>Selected work</h2><ul class="rows">{"".join(works[:5])}</ul>' if works else ""
        net_html = network_line(node, nodes, (graph or {}).get("netstats") or {}, aid, p.get("name") or aid)

        body = f"""
<p class="back"><a href="../">Researchers</a></p>
<h1>{esc(p.get("name") or aid)}</h1>
<p class="lead">{meta}</p>
{own_html}
<h2>Who they are {ai_chip("../..")}</h2>
<div class="md">{emd(discovery.sentences(p.get("bio_md"), 4), "../..")}</div>
<h2>Where they stand {ai_chip("../..")}</h2>
<p class="meta">From what they have published or said in public, with the source; a question without one has no position on record. An outlined label means the source leans that way without saying so outright.</p>
<ul class="rows">{"".join(rows)}</ul>
{works_html}
{net_html}
<p class="next"><a href="../">All researchers</a></p>
<p class="meta">Something wrong? <a href="https://github.com/bob-rietveld/wemustactnow/issues">Request a correction</a>.</p>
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

    # directory: the researchers with a profile or a published position,
    # alphabetical (everyone else on the map has no page and is not listed)
    listed = sorted((n for n in nodes.values()
                     if n["id"] in profiled_ids or n_coded(n["id"])),
                    key=lambda n: (n.get("name") or "").lower())
    people_by_id = {p["author_id"]: p for p in profiled}
    rows = []
    for n in listed:
        aid = n["id"]
        p = people_by_id.get(aid)
        role = (p or {}).get("role_line") or n.get("inst") or ""
        coded = [c for c in CLAIMS_ORDER
                 if (stance_latest.get((aid, c)) or {}).get("stance") in STANCE_ORDER]
        rows.append(discovery.row(
            n.get("name") or aid, f"{aid}/" if p else "",
            discovery.summary_sentence(role), positions_sentence(aid, stance_latest), coded,
            search=" ".join(filter(None, [n.get("inst"), n.get("country")]))))

    write_list(d, "Researchers · AI & the Economy", "authors",
               "Researchers", "The researchers we follow, and where each stands on the five questions.",
               rows, "researchers", verb="match", placeholder="Name, institution or country",
               prev="Previous page", next_="Next page", tabs=authors_tabs("people", "."))
    if graph:
        build_network_page(graph, profiled_ids)



def authors_tabs(active, base):
    """People | Network: the two views of the researchers section; base is
    the path to authors/ from the page."""
    tabs = [("people", "People", f"{base}/"), ("network", "Network", f"{base}/network/")]
    on = ' class="on" aria-current="page"'
    return '<nav class="au-tabs" aria-label="Researchers">' + "".join(
        f'<a href="{href}"{on if key == active else ""}>{label}</a>'
        for key, label, href in tabs) + "</nav>"


def network_line(node, nodes, netstats, aid, name):
    """A profile's place on the co-authorship map, in one plain sentence with
    a link to it (statistics from network/scripts/graph_stats.py)."""
    if not node:
        return ""
    bits = []
    deg = node.get("degree") or 0
    bits.append(f'{deg} co-author{"" if deg == 1 else "s"} on the map')
    if aid == netstats.get("centre"):
        bits.append("the most central researcher on it")
    elif node.get("steps") is not None:
        centre = nodes.get(netstats.get("centre")) or {}
        st = node["steps"]
        bits.append(f'{st} step{"" if st == 1 else "s"} from {esc(centre.get("name") or "its centre")}')
    if node.get("cluster"):
        c = next((c for c in netstats.get("clusters") or [] if c["id"] == node["cluster"]), {})
        if c.get("label"):
            bits.append(f'in the cluster "{esc(c["label"])}"')
    return (f'<h2>In the network</h2><p class="meta">{"; ".join(bits)}. '
            f'<a href="../network/#map={esc(aid)}">See {esc(name)} on the map</a></p>')


def build_network_page(graph, profiled_ids):
    """authors/network/: the co-authorship map plus network statistics
    (centrality, steps from the centre, Leiden clusters, degrees of
    separation). Statistics come precomputed in graph.json."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    ns = graph.get("netstats") or {}
    stats = graph["stats"]
    total = len(nodes)
    centre = nodes.get(ns.get("centre")) or {}
    clusters = ns.get("clusters") or []

    def who(aid):
        n = nodes.get(aid) or {}
        name = esc(n.get("name") or aid)
        if aid in profiled_ids:
            return f'<a href="../{aid}/">{name}</a>'
        return f'<a href="#map={aid}" data-focus="{esc(aid)}">{name}</a>'

    def top_list(key, n=10):
        ranked = sorted((v for v in nodes.values() if v.get("degree")),
                        key=lambda v: (v.get(key) or 10**9, v["name"]))[:n]
        return "".join(
            f'<li>{who(v["id"])} <span class="muted small">{esc(v.get("inst") or "")}</span></li>'
            for v in ranked)

    tiles = [
        (f'{total}', f'researchers, {stats["edges"]} co-author links'),
        (f'{ns.get("giant", "–")}', f'in the main web; {ns.get("components", 1) - 1} small groups apart'),
        (f'{ns.get("avg_steps", "–")}', f'co-author steps on average; the farthest pair is {ns.get("diameter", "–")} apart'),
        (f'{len(clusters)}', f'clusters of {ns.get("method", {}).get("min_cluster", 4)} or more people'),
    ]
    tiles_html = '<ul class="net-stats">' + "".join(
        f'<li><strong>{esc(v)}</strong>{esc(c)}</li>' for v, c in tiles) + "</ul>"

    def cname_of(c):
        return c.get("label") or f'Cluster {c["id"]}'

    chips = "".join(
        f'<button class="net-chip" data-cl="{c["id"]}" title="{esc(cname_of(c))}: {c["size"]} researchers">'
        f'<span class="dot" style="background:var(--cl{c["id"]})"></span>{esc(cname_of(c))}</button>'
        for c in clusters[:8])
    rows = []
    for c in clusters:
        dot = (f'<span class="dot" style="background:var(--cl{c["id"]})"></span>'
               if c["id"] <= 8 else '<span class="dot" style="background:var(--unknown)"></span>')
        rows.append(
            f'<tr id="cluster-{c["id"]}"><td>{dot} <a href="#" data-cl="{c["id"]}">'
            f'{esc(cname_of(c))}</a></td><td class="nowrap">{c["size"]}</td>'
            f'<td>{", ".join(who(t) for t in c["top"])}</td></tr>')
    in_clusters = sum(c["size"] for c in clusters)
    min_cl = ns.get("method", {}).get("min_cluster", 4)

    claim_opts = "".join(
        f'<option value="{esc(cid)}"{" selected" if cid == "productivity" else ""}>'
        f'{esc(label)}</option>'
        for cid, label in {
            "productivity": "AI boosting productivity",
            "jobs": "AI destroying more jobs than it creates",
            "inequality": "AI increasing inequality",
            "regulation": "the need to regulate AI now",
            "pace": "how fast the impact will arrive",
        }.items())
    names_dl = "".join(f'<option value="{esc(n["name"])}">' for n in
                       sorted(nodes.values(), key=lambda n: n["name"]))
    cname = esc(centre.get("name") or "")

    body = f"""
<h1>Researchers</h1>
{authors_tabs("network", "..")}
<p class="sub">Who works with whom among the researchers behind the debate. Every dot is a
researcher; a line means they have written papers together. Color the map by documented
position on a question, or by cluster: groups that write mostly with each other.</p>

<div id="netroot" class="net-root">
<div class="net-colorby">
  <span>Color by</span>
  <label><input type="radio" name="colorby" value="stance" checked> position on a question</label>
  <label><input type="radio" name="colorby" value="cluster"> cluster</label>
</div>
<div id="claimrow">
<div class="net-claim-row">
  <span class="lead">What do these researchers think about…</span>
  <select id="claim">{claim_opts}</select>
</div>
<p class="net-claimtext" id="claimtext"></p>
<div id="stories" class="net-stories"></div>
</div>

<div class="net-legend" id="legend-stance">
  <span class="it"><span class="dot" style="background:var(--agree)"></span> agrees</span>
  <span class="it"><span class="dot" style="border:2px solid var(--agree)"></span> leans agree</span>
  <span class="it"><span class="dot" style="background:var(--mixed)"></span> it's complicated</span>
  <span class="it"><span class="dot" style="border:2px solid var(--disagree)"></span> leans disagree</span>
  <span class="it"><span class="dot" style="background:var(--disagree)"></span> disagrees</span>
  <span class="it"><span class="dot" style="background:var(--unknown);opacity:.55"></span> no documented position</span>
  <span class="it"><span class="line" style="border-color:var(--agree)"></span> they agree with each other</span>
  <span class="it"><span class="line" style="border-color:var(--disagree)"></span> they disagree</span>
  <span class="it">thicker line = more papers together</span>
</div>
<div class="net-legend" id="legend-cluster" hidden>
  {chips}
  <span class="it"><span class="dot" style="background:var(--unknown)"></span> smaller clusters and unclustered</span>
  <span class="it">click a cluster to isolate it</span>
</div>

<div class="controls" id="map">
  <input type="search" id="q" list="names" placeholder="Find a researcher…" aria-label="Find a researcher on the map">
  <label class="chk"><input type="checkbox" id="sigonly"> signatories only</label>
  <label class="chk"><input type="checkbox" id="showiso"> <span id="isolabel"></span></label>
</div>

<div class="net-viewport"><div class="net-stage" id="stage">
  <canvas id="cv"></canvas>
  <div class="net-tip" id="tip"></div>
</div><div class="net-card" id="card"></div></div>
<p class="net-note">Drag to pan, scroll to zoom, click a researcher for their positions
with sources and their place in the network.</p>

{tiles_html}
<h2>Degrees of separation</h2>
<p class="small muted">The fewest co-author steps between any two researchers on the map,
with a paper for each step. The map's own "Erdős number" counts steps from
{cname}, its most central researcher by PageRank: everyone in the main web is within
{ns.get("max_steps", "–")} steps.</p>
<div class="net-pathform">
  <input id="pfrom" list="names" value="{cname}" aria-label="From researcher">
  <span class="muted">to</span>
  <input id="pto" list="names" placeholder="Pick a researcher…" aria-label="To researcher">
  <button class="btn primary" id="pgo">Find the chain</button>
  <button class="btn" id="pclear">Clear</button>
</div>
<datalist id="names">{names_dl}</datalist>
<div id="pathout"></div>

<h2>Who holds the network together</h2>
<div class="net-cols">
<div><h3>Most central <span class="muted small">PageRank</span></h3>
<p class="small muted">Linked to people who are themselves well linked; counts papers together.</p>
<ol class="net-rank">{top_list("pr_rank")}</ol></div>
<div><h3>Bridges <span class="muted small">betweenness</span></h3>
<p class="small muted">Sit on the most shortest paths between others, often joining clusters.</p>
<ol class="net-rank">{top_list("bt_rank")}</ol></div>
</div>

<h2 id="clusters">Clusters</h2>
<p class="small muted">{len(clusters)} groups of more than {min_cl - 1} people who write more with
each other than with the rest, found by the Leiden algorithm ({in_clusters} of {total} researchers;
smaller groups are not shown). Each is named after the topic of the papers its members wrote
together: an <a href="../../about/">AI-written</a> label, checked against those papers' titles, that
describes the papers, not the people. Click one to isolate it on the map.</p>
<div class="table-scroll"><table class="db net-clusters">
<thead><tr><th>Cluster</th><th>People</th><th>Most central members</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>

<h2 id="about">What these numbers mean</h2>
<div class="small">
<p><strong>They describe this map, not the field.</strong> The map starts from the letter's
signatories and their co-authors on papers found through OpenAlex and the
<a href="../../research/">research database</a>, so a researcher who mostly publishes elsewhere
looks less connected here than they are. A rank is a fact about this graph, not a verdict on
anyone's importance or influence.</p>
<p><strong>PageRank</strong> (damping {ns.get("method", {}).get("pagerank_damping", 0.85)}) scores
a researcher higher when their co-authors are themselves central, weighting each link by papers
written together. <strong>Bridges</strong> are ranked by betweenness: the share of shortest
co-author chains between other pairs that pass through someone. <strong>Steps from
{cname}</strong> is the length of the shortest co-author chain to the map's PageRank #1, in the
spirit of the Erdős number. <strong>Clusters</strong> come from the Leiden algorithm (Traag,
Waltman &amp; van Eck, 2019) maximising modularity ({ns.get("modularity", "–")} here; above 0.3
is usually read as clear structure), best of {ns.get("method", {}).get("leiden_seeds", 10)} fixed
seeds, so the result repeats on the same data. Cluster numbers can change when the weekly
rebuild adds papers.</p>
<p><strong>Positions</strong> on the color-by-question view are documented stances on the
stated question, classified by an AI agent from each researcher's papers and public
statements, always with cited evidence, and never a claim about personal relationships. Gray
means no evidence found or reviewed yet. Map updated {esc(fmt_date(graph["generated"][:10]))}.</p>
</div>
</div>

<script id="graph" type="application/json">{embed_json(graph)}</script>
<script id="profiled" type="application/json">{embed_json({i: 1 for i in sorted(profiled_ids)})}</script>
<script>{NETWORK_JS}</script>
"""
    d = OUT / "authors" / "network"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(
        page("Researcher network · AI & the Economy", "authors", body, root="../..")
        .replace('<style id="site-style">', '<style id="site-style">' + NETWORK_CSS, 1),
        encoding="utf-8")


NETWORK_CSS = """
/* authors/network/: the co-authorship map (restored 2026-10-28 at Bob's request). */
.net-root { position: relative; }
.net-root [hidden] { display: none !important; }
.net-colorby { display: flex; gap: 16px; align-items: center; flex-wrap: wrap; font-size: 14px;
  color: var(--ink-2); margin: 24px 0 8px; }
.net-colorby label { display: inline-flex; gap: 8px; align-items: center; cursor: pointer;
  color: var(--ink-1); min-height: var(--control-h); }
.net-colorby input { accent-color: var(--accent); width: 18px; height: 18px; margin: 0; }
.net-claim-row { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin: 8px 0 4px; }
.net-claim-row .lead { font-size: 16px; color: var(--ink-1); }
.net-claim-row select { max-width: 100%; min-width: 0; }
.net-claimtext { font-size: 14px; color: var(--ink-2); margin: 8px 0 16px; max-width: var(--measure); }
.net-claimtext .known { color: var(--ink-2); }
.net-stories { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(240px, 100%), 1fr));
  gap: 16px; margin: 16px 0 24px; }
.net-story { display: flex; flex-direction: column; gap: 8px; text-align: left; font: inherit;
  cursor: pointer; background: var(--surface-1); border: 1px solid var(--border);
  border-radius: var(--radius); padding: 16px; color: var(--ink-1); }
.net-story:hover { border-color: var(--accent); }
.net-story:hover .t { color: var(--accent); }
.net-story .t { font-weight: 600; font-size: 16px; line-height: 1.4; }
.net-story .d { font-size: 14px; color: var(--ink-2); }
.net-legend { display: flex; column-gap: 16px; row-gap: 4px; flex-wrap: wrap; font-size: 14px;
  line-height: 1.5; color: var(--ink-2); margin: 8px 0 16px; align-items: center; }
.net-legend .it { display: inline-flex; align-items: center; gap: 6px; }
.net-legend .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
.net-legend .line { width: 20px; height: 0; border-top: 2px solid; display: inline-block; }
.net-stage { position: relative; background: var(--surface-1); border: 1px solid var(--border);
  border-radius: var(--radius); overflow: hidden; height: min(72vh, 620px); }
.net-stage canvas { display: block; width: 100%; height: 100%; cursor: grab; touch-action: pan-y; }
.net-tip { position: absolute; pointer-events: none; background: var(--surface-1);
  border: 1px solid var(--border-control); border-radius: var(--radius); padding: 8px 12px;
  font-size: 14px; max-width: 260px; display: none; z-index: 3; }
.net-tip .n { font-weight: 600; }
.net-tip .m { color: var(--ink-2); }
.net-card { position: absolute; top: 12px; right: 12px; width: 320px; max-width: calc(100% - 24px);
  max-height: calc(100% - 24px); overflow: auto; background: var(--surface-1);
  border: 1px solid var(--border-control); border-radius: var(--radius); padding: 16px;
  font-size: 14px; z-index: 2; display: none; }
.net-card .x { float: right; cursor: pointer; border: 0; background: none; color: var(--ink-2);
  font-size: 18px; line-height: 1; padding: 0 2px; }
.net-card h3 { margin: 0 0 4px; font-size: 16px; }
.net-card .meta { color: var(--ink-2); font-size: 14px; margin-bottom: 8px; }
.net-card .st { margin: 8px 0; padding-top: 8px; border-top: 1px solid var(--grid); }
.net-card .st .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block;
  margin-right: 6px; vertical-align: -1px; box-sizing: border-box; }
.net-card .st .cl { font-weight: 600; }
.net-card .st .ph { color: var(--ink-2); }
.net-card .st .why { color: var(--ink-2); margin: 4px 0 0; }
.net-card .st .ev { margin: 4px 0 0; font-size: 12px; }
.net-card .co a { white-space: nowrap; }
@media (max-width: 720px) {
  .net-card { position: static; width: auto; max-height: 280px; margin-top: 8px; display: none; }
  .net-stage { height: min(60vh, 480px); }
}
.net-note { font-size: 14px; color: var(--ink-2); margin: 12px 0 0; }
/* Cluster colours: categorical only, never stance. */
.net-root { --cl1:#533afd; --cl2:#e5662b; --cl3:#00a67e; --cl4:#c97f00;
  --cl5:#d4508f; --cl6:#2f7d32; --cl7:#0aa0c2; --cl8:#7a5af8; }
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .net-root { --cl1:#9a8cff; --cl2:#ff8f5c;
    --cl3:#3fd1a8; --cl4:#ffb35c; --cl5:#f08cbd; --cl6:#7cc97f; --cl7:#5fd0ea; --cl8:#c2b0ff; }
}
:root[data-theme="dark"] .net-root { --cl1:#9a8cff; --cl2:#ff8f5c; --cl3:#3fd1a8;
  --cl4:#ffb35c; --cl5:#f08cbd; --cl6:#7cc97f; --cl7:#5fd0ea; --cl8:#c2b0ff; }
.net-chip { font: inherit; font-size: 14px; cursor: pointer; color: var(--ink-2);
  background: transparent; border: 1px solid var(--border); border-radius: var(--radius);
  height: 28px; padding: 0 10px 0 8px; display: inline-flex; gap: 6px; align-items: center; }
.net-chip:hover { border-color: var(--accent); }
.net-chip.on { border-color: var(--accent); color: var(--accent); }
.net-path { font-size: 14px; margin: 8px 0 0; padding-left: 20px; }
.net-path li { margin: 4px 0; }
.net-pathform { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin: 16px 0; }
.net-pathform input { flex: 1 1 200px; min-width: 0; }
.net-pathform .btn { margin: 0; }
.net-cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 32px; }
.net-rank { font-size: 14px; padding-left: 24px; margin: 8px 0; }
.net-rank li { margin: 4px 0; }
.net-clusters td .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block;
  vertical-align: -1px; }
.net-root .controls { display: flex; gap: 16px; flex-wrap: wrap; align-items: center; margin: 8px 0 16px; }
.net-root .controls input[type=search] { flex: 1 1 260px; min-width: 0; }
.net-root .chk { display: inline-flex; gap: 8px; align-items: center; font-size: 14px; color: var(--ink-1);
  min-height: var(--control-h); cursor: pointer; }
.net-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 24px;
  margin: 32px 0 0; padding: 0; list-style: none; }
.net-stats li { border-top: 1px solid var(--grid); padding-top: 8px; font-size: 14px; color: var(--ink-2); }
.net-stats strong { display: block; font-size: 22px; font-weight: 400; color: var(--ink-1); }
"""


NETWORK_JS = r"""
var G = JSON.parse(document.getElementById('graph').textContent);
var CLAIMS = G.claims;
var SHORT = {productivity:'Productivity boost', jobs:'Job losses',
  inequality:'Inequality', regulation:'Regulate now', pace:'Fast arrival'};
var PHRASE = {agree:'agrees', lean_agree:'leans agree', mixed:"it's complicated",
  lean_disagree:'leans disagree', disagree:'disagrees', unknown:'no documented position'};
var $ = function (id) { return document.getElementById(id); };
function esc(s) { return String(s == null ? '' : s)
  .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }

var byId = {};
G.nodes.forEach(function (n) { byId[n.id] = n; });
G.links.forEach(function (l) { l.na = byId[l.a]; l.nb = byId[l.b]; });
var degree = {};
G.links.forEach(function (l) {
  degree[l.a] = (degree[l.a] || 0) + 1; degree[l.b] = (degree[l.b] || 0) + 1;
});

var claim = 'productivity', sigOnly = false, showIso = false, colorBy = 'stance';
var NS = G.netstats || {}, CLUSTERS = {};
(NS.clusters || []).forEach(function (c) { CLUSTERS[c.id] = c; });
function clusterName(id) { var c = CLUSTERS[id]; return c && c.label ? c.label : 'Cluster ' + id; }
var pathEdges = null;   // {"a|b": 1} for the degrees-of-separation chain
var selected = null, hovered = null, matchSet = null;
var PROFILED = JSON.parse(document.getElementById('profiled').textContent);
var vis = [], visLinks = [];

function side(n) {
  var s = n.stances[claim];
  if (!s || s.stance === 'unknown') return null;
  if (s.stance === 'mixed') return 0;
  return (s.stance === 'agree' || s.stance === 'lean_agree') ? 1 : -1;
}
function polarity(l) {
  var a = side(l.na), b = side(l.nb);
  if (a === null || b === null || a === 0 || b === 0) return 0;
  return a === b ? 1 : -1;
}
function radius(n) { return 3.5 + Math.min(10, 2 * Math.sqrt(n.works)); }

function refreshVisible() {
  vis = G.nodes.filter(function (n) {
    if (sigOnly && !n.sig) return false;
    if (!showIso && !degree[n.id]) return false;
    return true;
  });
  var inVis = {};
  vis.forEach(function (n) { inVis[n.id] = true; });
  visLinks = G.links.filter(function (l) { return inVis[l.a] && inVis[l.b]; });
}

/* ---- deterministic layout ---- */
var seed = 42;
function rnd() { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; }
G.nodes.forEach(function (n, i) {
  var a = rnd() * 6.2832, r = 120 + 260 * Math.sqrt(rnd());
  n.x = Math.cos(a) * r; n.y = Math.sin(a) * r; n.vx = 0; n.vy = 0;
});
var alpha = 1;
function tick() {
  var i, j, n, m, dx, dy, d2, d, f;
  for (i = 0; i < vis.length; i++) {
    n = vis[i];
    for (j = i + 1; j < vis.length; j++) {
      m = vis[j];
      dx = n.x - m.x; dy = n.y - m.y; d2 = dx * dx + dy * dy;
      if (d2 < 64) { dx = dx || rnd() - 0.5; dy = dy || rnd() - 0.5; d2 = 64; }
      if (d2 > 62500) continue;               // repulsion cutoff at 250px
      f = 950 * alpha / d2;
      n.vx += dx * f; n.vy += dy * f; m.vx -= dx * f; m.vy -= dy * f;
    }
  }
  for (i = 0; i < visLinks.length; i++) {
    var l = visLinks[i];
    dx = l.nb.x - l.na.x; dy = l.nb.y - l.na.y;
    d = Math.sqrt(dx * dx + dy * dy) || 1;
    f = (d - 46) * 0.05 * alpha * Math.min(1.6, 0.7 + 0.3 * l.w) / d;
    l.na.vx += dx * f; l.na.vy += dy * f; l.nb.vx -= dx * f; l.nb.vy -= dy * f;
  }
  for (i = 0; i < vis.length; i++) {
    n = vis[i];
    n.vx -= n.x * 0.012 * alpha; n.vy -= n.y * 0.012 * alpha;   // gravity
    var sp = Math.sqrt(n.vx * n.vx + n.vy * n.vy);
    if (sp > 18) { n.vx *= 18 / sp; n.vy *= 18 / sp; }   // speed cap
    if (n !== dragNode) { n.x += n.vx; n.y += n.vy; }
    n.vx *= 0.6; n.vy *= 0.6;
  }
  alpha *= 0.994;
}

/* ---- rendering ---- */
var stage = $('stage'), canvas = $('cv'), ctx = canvas.getContext('2d');
var view = { x: 0, y: 0, k: 1 };
var colors = {};
function readColors() {
  var cs = getComputedStyle($('netroot'));
  colors = {
    agree: cs.getPropertyValue('--agree').trim(),
    disagree: cs.getPropertyValue('--disagree').trim(),
    mixed: cs.getPropertyValue('--mixed').trim(),
    unknown: cs.getPropertyValue('--unknown').trim(),
    ink1: cs.getPropertyValue('--ink-1').trim(),
    ink3: cs.getPropertyValue('--ink-3').trim(),
    surface: cs.getPropertyValue('--surface-1').trim(),
    cl: [1, 2, 3, 4, 5, 6, 7, 8].map(function (i) {
      return cs.getPropertyValue('--cl' + i).trim(); })
  };
}
function resize() {
  var r = stage.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
  canvas.width = r.width * dpr; canvas.height = r.height * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}
function toScreen(n) {
  var r = stage.getBoundingClientRect();
  return { x: r.width / 2 + (n.x + view.x) * view.k,
           y: r.height / 2 + (n.y + view.y) * view.k };
}
function toWorld(px, py) {
  var r = stage.getBoundingClientRect();
  return { x: (px - r.width / 2) / view.k - view.x,
           y: (py - r.height / 2) / view.k - view.y };
}
var userAdjusted = false;
function fitView() {
  if (!vis.length) return;
  var minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
  vis.forEach(function (n) {
    if (n.x < minX) minX = n.x; if (n.x > maxX) maxX = n.x;
    if (n.y < minY) minY = n.y; if (n.y > maxY) maxY = n.y;
  });
  var r = stage.getBoundingClientRect();
  view.k = Math.max(0.05, Math.min(1.6,
    Math.min(r.width / (maxX - minX + 140), r.height / (maxY - minY + 140))));
  view.x = -(minX + maxX) / 2; view.y = -(minY + maxY) / 2;
}
function clusterColor(n) {
  return n.cluster && n.cluster <= 8 ? colors.cl[n.cluster - 1] : colors.unknown;
}
function nodeFill(n) {
  if (colorBy === 'cluster') return clusterColor(n);
  var s = side(n);
  if (s === 1) return colors.agree;
  if (s === -1) return colors.disagree;
  if (s === 0) return colors.mixed;
  return colors.unknown;
}
function leaning(n) {
  var s = n.stances[claim];
  return !!s && (s.stance === 'lean_agree' || s.stance === 'lean_disagree');
}
function render() {
  var r = stage.getBoundingClientRect();
  ctx.clearRect(0, 0, r.width, r.height);
  var neigh = null;
  if (selected) {
    neigh = {};
    visLinks.forEach(function (l) {
      if (l.a === selected.id) neigh[l.b] = 1;
      if (l.b === selected.id) neigh[l.a] = 1;
    });
  }
  visLinks.forEach(function (l) {
    var onPath = pathEdges && pathEdges[l.a + '|' + l.b];
    var p = colorBy === 'cluster' ? 0 : polarity(l);
    var same = colorBy === 'cluster' && l.na.cluster && l.na.cluster === l.nb.cluster &&
               l.na.cluster <= 8;
    var touch = selected && (l.a === selected.id || l.b === selected.id);
    ctx.globalAlpha = onPath ? 1 : selected ? (touch ? 0.9 : 0.06)
                    : matchSet ? 0.05 : (p === 0 && !same ? 0.16 : 0.45);
    ctx.strokeStyle = onPath ? colors.ink1 : same ? clusterColor(l.na)
                    : p === 1 ? colors.agree : p === -1 ? colors.disagree : colors.ink3;
    ctx.lineWidth = (onPath ? 3 : Math.min(4.5, 0.7 + 0.85 * Math.log2(1 + l.w))) * view.k;
    var a = toScreen(l.na), b = toScreen(l.nb);
    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
  });
  vis.forEach(function (n) {
    var p = toScreen(n), rad = radius(n) * view.k, s = side(n);
    ctx.globalAlpha = selected ? (n !== selected && !neigh[n.id] ? 0.18 : 1)
                               : (matchSet && !matchSet[n.id] ? 0.15 : 1);
    if (colorBy === 'stance' && leaning(n)) {   // leaning: outlined, like the badges
      ctx.fillStyle = colors.surface;
      ctx.beginPath(); ctx.arc(p.x, p.y, rad, 0, 6.2832); ctx.fill();
      ctx.strokeStyle = nodeFill(n); ctx.lineWidth = Math.max(1.2, 1.8 * view.k);
      ctx.beginPath(); ctx.arc(p.x, p.y, Math.max(1, rad - ctx.lineWidth / 2), 0, 6.2832);
      ctx.stroke();
    } else {
      if (colorBy === 'stance' && s === null) ctx.globalAlpha *= 0.55;   // no position: recede
      ctx.fillStyle = nodeFill(n);
      ctx.beginPath(); ctx.arc(p.x, p.y, rad, 0, 6.2832); ctx.fill();
    }
    if (n.sig) {     // signatory ring
      ctx.strokeStyle = colors.surface; ctx.lineWidth = 1.6 * view.k;
      ctx.beginPath(); ctx.arc(p.x, p.y, Math.max(1, rad - 1.6 * view.k), 0, 6.2832);
      ctx.stroke();
    }
    if (n === hovered || n === selected) {
      ctx.strokeStyle = colors.ink1; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.arc(p.x, p.y, rad + 2, 0, 6.2832); ctx.stroke();
    }
  });
  // labels: hubs, hover, selection + its neighbours
  ctx.font = '12px system-ui, sans-serif';
  ctx.textBaseline = 'middle'; ctx.globalAlpha = 1;
  vis.forEach(function (n) {
    var show = n === hovered || n === selected || (neigh && neigh[n.id]) ||
               (!selected && matchSet && matchSet[n.id] && (matchCount <= 12 || (degree[n.id] || 0) >= 5)) ||
               (!selected && !matchSet && (degree[n.id] || 0) >= labelMin && view.k > 0.55);
    if (!show) return;
    var p = toScreen(n);
    ctx.strokeStyle = colors.surface; ctx.lineWidth = 3;
    ctx.fillStyle = colors.ink1;
    var lx = p.x + radius(n) * view.k + 4;
    ctx.strokeText(n.name, lx, p.y); ctx.fillText(n.name, lx, p.y);
  });
  if (colorBy === 'cluster' && !selected) clusterLabels();
}
// cluster names at the middle of each coloured cluster (or the isolated one)
function clusterLabels() {
  var sum = {};
  vis.forEach(function (n) {
    if (!n.cluster || n.cluster > 8 || (activeCluster && n.cluster !== activeCluster)) return;
    var s = sum[n.cluster] || (sum[n.cluster] = {x: 0, y: 0, k: 0});
    s.x += n.x; s.y += n.y; s.k++;
  });
  ctx.font = '600 14px system-ui, sans-serif';
  ctx.textAlign = 'center'; ctx.globalAlpha = 1; ctx.lineWidth = 4;
  ctx.strokeStyle = colors.surface; ctx.fillStyle = colors.ink1;
  var placed = [];   // nudge a label up or down until it clears the ones already drawn
  Object.keys(sum).sort(function (a, b) { return a - b; }).forEach(function (id) {
    var s = sum[id];
    if (s.k < 4) return;
    var p = toScreen({x: s.x / s.k, y: s.y / s.k}), t = clusterName(+id);
    var w = ctx.measureText(t).width / 2 + 4, y = p.y;
    for (var i = 1; i < 40 && placed.some(function (q) {
           return Math.abs(q.x - p.x) < q.w + w && Math.abs(q.y - y) < 18; }); i++)
      y = p.y + (i % 2 ? 1 : -1) * Math.ceil(i / 2) * 18;
    placed.push({x: p.x, y: y, w: w});
    ctx.strokeText(t, p.x, y); ctx.fillText(t, p.x, y);
  });
  ctx.textAlign = 'start';
}
var labelMin = 8, matchCount = 0, follow = null;

/* ---- interaction ---- */
var dragNode = null, panning = false, moved = false, last = null, pointerOn = false;
function pick(px, py) {
  var w = toWorld(px, py), best = null, bd = 1e9;
  vis.forEach(function (n) {
    var dx = n.x - w.x, dy = n.y - w.y, d = Math.sqrt(dx * dx + dy * dy);
    if (d < radius(n) + 5 && d < bd) { best = n; bd = d; }
  });
  return best;
}
function pos(e) {
  var r = canvas.getBoundingClientRect();
  var t = e.touches ? e.touches[0] : e;
  return { x: t.clientX - r.left, y: t.clientY - r.top };
}
function down(e) {
  var p = pos(e); last = p; moved = false; pointerOn = true;
  dragNode = pick(p.x, p.y);
  panning = !dragNode;
  // Only claim the touch gesture when dragging a node — otherwise let the
  // browser vertical-scroll the page over the canvas (touch-action: pan-y).
  if (e.touches && dragNode) e.preventDefault();
}
function move(e) {
  var p = pos(e);
  if (dragNode) {
    var w = toWorld(p.x, p.y);
    dragNode.x = w.x; dragNode.y = w.y;
    alpha = Math.max(alpha, 0.25); kick();
    moved = true;
  } else if (panning && last) {
    view.x += (p.x - last.x) / view.k; view.y += (p.y - last.y) / view.k;
    moved = moved || Math.abs(p.x - last.x) + Math.abs(p.y - last.y) > 3;
    render();
  } else {
    var h = pick(p.x, p.y);
    if (h !== hovered) { hovered = h; render(); }
    tip(h, p);
  }
  last = p;
  if (e.touches && dragNode) e.preventDefault();
}
function up(e) {
  if (!pointerOn) return;   // gesture didn't start on the canvas
  if (!moved) {
    var p = last || pos(e);
    var n = pick(p.x, p.y);
    select(n === selected ? null : n);
  } else if (panning || dragNode) { userAdjusted = true; follow = null; }
  dragNode = null; panning = false; last = null; pointerOn = false;
}
canvas.addEventListener('mousedown', down);
canvas.addEventListener('mousemove', move);
window.addEventListener('mouseup', up);
canvas.addEventListener('touchstart', down, { passive: false });
canvas.addEventListener('touchmove', move, { passive: false });
canvas.addEventListener('touchend', up);
canvas.addEventListener('touchcancel', function () {
  // browser took over the gesture (page scroll) — reset without selecting
  dragNode = null; panning = false; last = null; pointerOn = false; moved = false;
});
canvas.addEventListener('wheel', function (e) {
  e.preventDefault();
  var f = Math.exp(-e.deltaY * 0.0015);
  view.k = Math.max(0.25, Math.min(4, view.k * f));
  userAdjusted = true; follow = null;
  render();
}, { passive: false });

function tip(n, p) {
  var el = $('tip');
  if (!n) { el.style.display = 'none'; return; }
  var s = n.stances[claim];
  el.innerHTML = '<div class="n">' + esc(n.name) + '</div>' +
    (n.inst ? '<div class="m">' + esc(n.inst) + '</div>' : '') +
    '<div class="m">' + (colorBy === 'cluster'
      ? (n.cluster ? esc(clusterName(n.cluster)) : 'not in a cluster')
      : (s ? esc(SHORT[claim]) + ': ' + PHRASE[s.stance] : 'position not yet reviewed')) +
    '</div>';
  el.style.display = 'block';
  var r = stage.getBoundingClientRect();
  el.style.left = Math.min(p.x + 14, r.width - 250) + 'px';
  el.style.top = (p.y + 14) + 'px';
}

function evidenceHtml(ev) {
  if (ev.paper) {
    var t = ev.paper.title, u = ev.paper.url, y = ev.paper.date;
    return u ? '<a href="' + esc(u) + '">' + esc(t) + '</a>' + (y ? ' (' + esc(y) + ')' : '')
             : esc(t);
  }
  if (ev.quote) return '“' + esc(ev.quote) + '”' +
    (ev.url ? ' — <a href="' + esc(ev.url) + '">source</a>' : '');
  return '';
}
function centreName() { var c = byId[NS.centre]; return c ? c.name : ''; }
function netLine(n) {
  if (!n.pr_rank) return '';
  var bits = ['PageRank #' + n.pr_rank + ' of ' + G.nodes.length];
  if (n.degree) bits.push('bridge #' + n.bt_rank);
  if (n.id === NS.centre) bits.push('the centre');
  else if (n.steps != null) bits.push(n.steps + ' step' + (n.steps === 1 ? '' : 's') +
                                     ' from ' + esc(centreName()));
  else bits.push('not connected to ' + esc(centreName()));
  if (n.cluster) bits.push('<a href="#" data-cl="' + n.cluster + '">' + esc(clusterName(n.cluster)) + '</a>');
  return '<div class="meta">' + bits.join(' · ') + '</div>';
}
function select(n) {
  selected = n;
  var card = $('card');
  if (n && window.__track) __track('selected_map_node', {node_id: n.id, node_label: n.label || n.name || ''});
  if (!n) { card.style.display = 'none'; render(); return; }
  var coas = visLinks
    .filter(function (l) { return l.a === n.id || l.b === n.id; })
    .sort(function (a, b) { return b.w - a.w; });
  var coHtml = coas.slice(0, 8).map(function (l) {
    var o = l.a === n.id ? l.nb : l.na;
    return '<a href="#" data-id="' + esc(o.id) + '">' + esc(o.name) + '</a>' +
      ' <span class="muted">(' + l.w + ')</span>';
  }).join(', ');
  var stHtml = Object.keys(CLAIMS).map(function (c) {
    var s = n.stances[c];
    if (!s) return '';
    var col = s.stance === 'mixed' ? 'var(--mixed)'
      : (s.stance === 'agree' || s.stance === 'lean_agree') ? 'var(--agree)' : 'var(--disagree)';
    var dotColor = s.stance === 'unknown' ? 'border:1px dashed var(--unknown)'
      : s.stance.indexOf('lean_') === 0 ? 'border:2px solid ' + col
      : 'background:' + col;
    var ev = (s.evidence || []).map(evidenceHtml).filter(Boolean).join(' · ');
    return '<div class="st"><span class="dot" style="' + dotColor + '"></span>' +
      '<span class="cl">' + esc(SHORT[c]) + ':</span> <span class="ph">' +
      PHRASE[s.stance] + (s.stance === 'unknown' ? '' :
        ' <span class="muted">(' + esc(s.confidence) + ' confidence)</span>') + '</span>' +
      (s.rationale ? '<div class="why">' + esc(s.rationale) + '</div>' : '') +
      (ev ? '<div class="ev">Evidence: ' + ev + '</div>' : '') + '</div>';
  }).join('');
  card.innerHTML = '<button class="x" aria-label="Close">×</button>' +
    '<h3>' + esc(n.name) + '</h3>' +
    '<div class="meta">' + esc(n.inst || '') +
    (n.sig ? ' · <span class="badge">signed the letter</span>' : '') +
    (n.sector && n.sector !== 'Unknown' ? ' · ' + esc(n.sector) : '') +
    (n.country && n.country !== 'Unknown' ? ' · ' + esc(n.country) : '') + '</div>' +
    '<div class="meta">' + n.works + ' papers here · ' +
    n.cites.toLocaleString() + ' citations · ' + coas.length +
    ' collaborators on this map' +
    (n.more ? ' (+' + n.more + ' others not shown)' : '') + '</div>' +
    '<button class="ux-author-link" data-author="' + esc(n.id) + '">Read researcher overview</button>' +
    netLine(n) +
    (stHtml || '<div class="st muted">Positions not yet reviewed for this researcher.</div>') +
    (coHtml ? '<div class="st co"><strong>Writes with:</strong> ' + coHtml + '</div>' : '') +
    (PROFILED[n.id] ? '<div class="st"><a href="../' + esc(n.id) + '/"><strong>Read the full profile</strong></a></div>' : '');
  card.style.display = 'block';
  card.querySelector('.x').onclick = function () { select(null); };
  card.querySelectorAll('a[data-id]').forEach(function (a) {
    a.onclick = function (e) { e.preventDefault(); focusNode(byId[a.dataset.id]); };
  });
  card.querySelectorAll('a[data-cl]').forEach(function (a) {
    a.onclick = function (e) { e.preventDefault(); showCluster(+a.dataset.cl); };
  });
  render();
}
function focusNode(n) {
  if (!n) return;
  if (vis.indexOf(n) === -1) {   // hidden (isolated or filtered out): show it
    if (sigOnly && !n.sig) { sigOnly = false; $('sigonly').checked = false; }
    if (!degree[n.id]) { showIso = true; $('showiso').checked = true; }
    refreshVisible(); updateClaim();
  }
  userAdjusted = true;
  view.x = -n.x; view.y = -n.y; view.k = Math.max(view.k, 1.1);
  follow = n;   // keep it centred while the layout settles
  select(n);
}

/* ---- claim switching, stories, table, counters ---- */
function knownCount() {
  var k = 0;
  vis.forEach(function (n) { if (side(n) !== null) k++; });
  return k;
}
function updateClaim() {
  $('claimtext').innerHTML = '“' + esc(CLAIMS[claim]) + '” ' +
    '<span class="known">— positions documented for ' + knownCount() +
    ' of ' + vis.length + ' researchers shown so far.</span>';
  stories(); render();
}
function stories() {
  var disB = null, agrB = null, hub = null;
  visLinks.forEach(function (l) {
    var p = polarity(l);
    if (p === -1 && (!disB || l.w > disB.w)) disB = l;
    if (p === 1 && (!agrB || l.w > agrB.w)) agrB = l;
  });
  vis.forEach(function (n) {
    if (!hub || (degree[n.id] || 0) > (degree[hub.id] || 0)) hub = n;
  });
  var out = [];
  if (disB) out.push({
    t: 'Collaborators who disagree',
    d: disB.na.name + ' and ' + disB.nb.name + ' wrote ' + disB.w +
       ' paper' + (disB.w > 1 ? 's' : '') +
       ' together — but land on opposite sides of “' + SHORT[claim] + '”.',
    n: disB.na
  });
  if (agrB) out.push({
    t: 'Allies in print and in view',
    d: agrB.na.name + ' and ' + agrB.nb.name + ' collaborate (' + agrB.w +
       ' papers) and agree on “' + SHORT[claim] + '”.',
    n: agrB.na
  });
  if (hub) out.push({
    t: 'The connector',
    d: hub.name + ' links ' + (degree[hub.id] || 0) +
       ' researchers on this map — click to see the web.',
    n: hub
  });
  $('stories').innerHTML = out.map(function (s, i) {
    return '<button class="net-story" data-i="' + i + '"><div class="t">' + esc(s.t) +
      '</div><div class="d">' + esc(s.d) + '</div></button>';
  }).join('');
  $('stories').querySelectorAll('.net-story').forEach(function (b, i) {
    b.onclick = function () { focusNode(out[i].n); };
  });
}
/* ---- search + controls ---- */
$('claim').addEventListener('input', function () { claim = this.value; updateClaim(); });
/* highlight a set of researchers: matches stay lit, the rest dims */
function fitTo(ids) {
  var pts = ids.map(function (id) { return byId[id]; })
               .filter(function (n) { return vis.indexOf(n) !== -1; });
  if (!pts.length) return;
  var minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
  pts.forEach(function (n) {
    minX = Math.min(minX, n.x); maxX = Math.max(maxX, n.x);
    minY = Math.min(minY, n.y); maxY = Math.max(maxY, n.y);
  });
  var r = stage.getBoundingClientRect();
  view.k = Math.max(0.25, Math.min(2.2,
    Math.min(r.width / (maxX - minX + 220), r.height / (maxY - minY + 160))));
  view.x = -(minX + maxX) / 2; view.y = -(minY + maxY) / 2;
  userAdjusted = true; follow = null;
}
function highlight(ids) {
  if (!ids) { matchSet = null; matchCount = 0; }
  else {
    matchSet = {}; matchCount = ids.length;
    ids.forEach(function (id) { matchSet[id] = 1; });
  }
  if (selected && matchSet && !matchSet[selected.id]) select(null); else render();
}
var activeCluster = null;
function showCluster(id) {
  activeCluster = activeCluster === id ? null : id;
  if (window.__track) __track('selected_map_cluster', {cluster: id, active: activeCluster !== null});
  pathEdges = null; $('pathout').innerHTML = '';
  if (colorBy !== 'cluster') setColorBy('cluster');
  select(null);
  var members = activeCluster ? G.nodes.filter(function (n) { return n.cluster === id; })
                                         .map(function (n) { return n.id; }) : null;
  if (members) fitTo(members); else { userAdjusted = false; fitView(); }
  highlight(members);
  document.querySelectorAll('.net-chip').forEach(function (c) {
    c.classList.toggle('on', +c.dataset.cl === activeCluster);
  });
  $('stage').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}
function setColorBy(mode) {
  colorBy = mode;
  document.querySelectorAll('input[name=colorby]').forEach(function (r) {
    r.checked = r.value === mode; });
  $('legend-stance').hidden = mode !== 'stance';
  $('legend-cluster').hidden = mode !== 'cluster';
  $('claimrow').hidden = mode !== 'stance';
  if (mode !== 'cluster' && activeCluster) { activeCluster = null; highlight(null);
    document.querySelectorAll('.net-chip').forEach(function (c) { c.classList.remove('on'); }); }
  render();
}
document.querySelectorAll('input[name=colorby]').forEach(function (r) {
  r.addEventListener('change', function () { setColorBy(this.value); });
});
document.querySelectorAll('[data-cl]').forEach(function (el) {
  el.addEventListener('click', function (e) { e.preventDefault(); showCluster(+el.dataset.cl); });
});
document.querySelectorAll('[data-focus]').forEach(function (el) {
  el.addEventListener('click', function (e) {
    e.preventDefault(); focusNode(byId[el.dataset.focus]);
    $('stage').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  });
});
$('q').addEventListener('change', function () {
  var q = this.value.trim().toLowerCase();
  if (q.length < 2) return;
  var n = G.nodes.find(function (n) { return n.name.toLowerCase() === q; }) ||
          G.nodes.find(function (n) { return n.name.toLowerCase().indexOf(q) !== -1; });
  if (n) focusNode(n);
});

/* ---- degrees of separation: fewest co-author hops between two people ---- */
var nameIx = {};
G.nodes.forEach(function (n) { nameIx[n.name.toLowerCase()] = n; });
var adjAll = {};
G.links.forEach(function (l) {
  (adjAll[l.a] = adjAll[l.a] || []).push(l);
  (adjAll[l.b] = adjAll[l.b] || []).push(l);
});
function findNode(txt) {
  var q = txt.trim().toLowerCase();
  return nameIx[q] || G.nodes.find(function (n) { return n.name.toLowerCase().indexOf(q) !== -1; });
}
function shortestPath(a, b) {
  var prev = {}, q = [a.id];
  prev[a.id] = null;
  while (q.length) {
    var v = q.shift();
    if (v === b.id) break;
    // strongest ties first, so equal-length chains prefer frequent co-authors
    (adjAll[v] || []).slice().sort(function (x, y) { return y.w - x.w; }).forEach(function (l) {
      var u = l.a === v ? l.b : l.a;
      if (!(u in prev)) { prev[u] = l; q.push(u); }
    });
  }
  if (!(b.id in prev)) return null;
  var chain = [], cur = b.id;
  while (prev[cur]) { var l = prev[cur]; chain.unshift(l); cur = l.a === cur ? l.b : l.a; }
  return chain;
}
function runPath() {
  var a = findNode($('pfrom').value), b = findNode($('pto').value), out = $('pathout');
  if (!a || !b) { out.innerHTML = '<p class="muted small">Pick two researchers from the list.</p>'; return; }
  if (a === b) { out.innerHTML = '<p class="muted small">That is the same person.</p>'; return; }
  if (window.__track) __track('traced_map_path', {from_id: a.id, to_id: b.id});
  var chain = shortestPath(a, b);
  if (!chain) {
    out.innerHTML = '<p class="small">' + esc(a.name) + ' and ' + esc(b.name) +
      ' are not connected through co-authors on this map.</p>';
    pathEdges = null; highlight(null); return;
  }
  var cur = a, ids = [a.id], html = ['<ol class="net-path">'];
  pathEdges = {};
  chain.forEach(function (l) {
    var nxt = l.a === cur.id ? l.nb : l.na;
    pathEdges[l.a + '|' + l.b] = 1;
    var pp = (l.papers || [])[0];
    html.push('<li><strong>' + esc(cur.name) + '</strong> wrote ' + l.w + ' paper' +
      (l.w > 1 ? 's' : '') + ' with <strong>' + esc(nxt.name) + '</strong>' +
      (pp ? ', e.g. ' + (pp.url ? '<a href="' + esc(pp.url) + '">' + esc(pp.title) + '</a>'
                                : esc(pp.title)) + (pp.date ? ' (' + esc(pp.date) + ')' : '') : '') +
      '</li>');
    ids.push(nxt.id); cur = nxt;
  });
  html.push('</ol>');
  out.innerHTML = '<p class="small"><strong>' + chain.length + ' step' +
    (chain.length > 1 ? 's' : '') + '</strong> from ' + esc(a.name) + ' to ' + esc(b.name) +
    '. Other chains of the same length may exist.</p>' + html.join('');
  if (sigOnly) { sigOnly = false; $('sigonly').checked = false; refreshVisible(); updateClaim(); }
  select(null); fitTo(ids); highlight(ids);
  $('stage').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}
$('pgo').addEventListener('click', runPath);
$('pclear').addEventListener('click', function () {
  pathEdges = null; $('pathout').innerHTML = ''; highlight(null);
});
function focusFromHash() {
  var c = /^#cluster=(\d+)$/.exec(location.hash);
  if (c) { if (activeCluster !== +c[1]) showCluster(+c[1]); return; }
  var m = /^#map=(.+)$/.exec(location.hash);
  if (!m) return;
  var n = byId[decodeURIComponent(m[1])];
  if (!n) return;
  focusNode(n);
  $('map').scrollIntoView({ behavior: 'smooth', block: 'start' });
}
window.addEventListener('hashchange', focusFromHash);
$('sigonly').addEventListener('input', function () {
  sigOnly = this.checked; refreshVisible(); alpha = Math.max(alpha, 0.4);
  kick(); updateClaim();
});
$('showiso').addEventListener('input', function () {
  showIso = this.checked; refreshVisible(); alpha = Math.max(alpha, 0.4);
  kick(); updateClaim();
});

/* ---- run ---- */
var running = false;
function kick() {
  if (running) return;
  running = true;
  (function loop() {
    if (alpha > 0.012) {
      tick();
      if (!userAdjusted) fitView();
      if (follow) { view.x = -follow.x; view.y = -follow.y; }
      render();
      requestAnimationFrame(loop);
    } else { running = false; if (!userAdjusted) fitView(); render(); }
  })();
}
new MutationObserver(function () { readColors(); render(); })
  .observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
if (window.matchMedia) matchMedia('(prefers-color-scheme: dark)')
  .addEventListener('change', function () { readColors(); render(); });
window.addEventListener('resize', function () { resize(); render(); });

refreshVisible(); readColors(); resize();
$('isolabel').textContent = 'show ' + (G.nodes.length - Object.keys(degree).length) +
  ' researchers without co-authorships here';
for (var i = 0; i < 120; i++) tick();   // pre-settle before first paint
fitView(); updateClaim(); kick();
focusFromHash();
"""


# Short question names for "Agrees on productivity; it's complicated on jobs".
QUESTION_SHORT = {"productivity": "productivity", "jobs": "jobs", "inequality": "inequality",
                  "regulation": "rules", "pace": "pace"}


def _and(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def positions_sentence(aid, stance_latest):
    """A researcher's published positions in the one stance vocabulary
    (agree / it's complicated / disagree; leaning folds into its side)."""
    side = {"agree": "agree", "lean_agree": "agree", "mixed": "mixed",
            "lean_disagree": "disagree", "disagree": "disagree"}
    groups = {"agree": [], "mixed": [], "disagree": []}
    for c in CLAIMS_ORDER:
        s = (stance_latest.get((aid, c)) or {}).get("stance")
        if s in side:
            groups[side[s]].append(QUESTION_SHORT[c])
    parts = [f"{verb} on {_and(groups[k])}" for k, verb in
             (("agree", "agrees"), ("mixed", "it's complicated"), ("disagree", "disagrees"))
             if groups[k]]
    if not parts:
        return "No published position yet."
    out = "; ".join(parts) + "."
    return out[0].upper() + out[1:]


def build_index(papers, news, graph, claim_notes, stance_latest, slugs):
    """Home (design brief, 2026-10-24): one question as the h1, one lead
    sentence, one button, the five questions, what was added recently (by the
    date it was added, so an old report never looks new) and the signup."""
    def added(rows):
        return sorted(rows, key=lambda r: (r.get("collected") or r.get("date") or "")[:10],
                      reverse=True)[:2]

    recent = [discovery.row(p.get("title") or "", f"research/p/{slugs[p['key']]}/",
                            meta=paper_row_meta(p, "added " + fmt_date((p.get("collected") or "")[:10])))
              for p in added(papers)]
    recent += [discovery.row(a.get("title") or "", a.get("url") or "", external=True,
                             meta="News · " + news_row_meta(a, "added " + fmt_date((a.get("collected") or "")[:10])))
               for a in added(linkable_news(news))]
    body = f"""
<h1>What will AI do to jobs, pay and growth?</h1>
<p class="lead">Five questions economists argue about, what the research says, and where they disagree.</p>
<p class="actions"><a class="btn primary" href="debate/{CLAIMS_ORDER[0]}/">Start with the first question</a>
<span>or <a href="about/">read how this guide works</a></span></p>
{claim_rows(".", claim_notes, stance_latest, graph)}
<p class="meta">A curated group of researchers, not a survey.</p>
<h2>Added recently</h2>
<ul class="rows">{"".join(recent)}</ul>
<p><a href="research/">All research</a> · <a href="news/">All news</a></p>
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
  // Results in the shared row pattern, grouped Questions / Research / News /
  // Researchers, at most 5 per group, each group with a link to all its matches.
  const API=%s, f=document.getElementById('sf'), out=document.getElementById('results'), st=document.getElementById('st');
  const GROUPS=[['claim','Questions',''],['paper','Research','research'],['news','News','news'],['author','Researchers','authors']];
  const NOUN={research:'research',news:'news',authors:'researchers'};
  let seq=0, timer;
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const local=url=>{try{const u=new URL(url);if(!/^https?:$/.test(u.protocol))return '';const i=u.pathname.search(/\/(research|authors|debate)\//);return i>=0?'..'+u.pathname.slice(i):u.href;}catch(_){return '';}};
  const tries='Try one of the five questions: '+[['productivity','productivity'],['jobs','jobs'],['inequality','inequality'],['regulation','rules'],['pace','pace']].map(([k,l])=>'<a href="../debate/'+k+'/">'+l+'</a>').join(', ')+'.';
  // one plain sentence of at most 160 characters, as in the lists; shouted titles in Title Case
  // the sentence when it fits, else its first clause with a full stop, else
  // nothing (never an ellipsis); "<Outlet> reports that X" → "X" for the row's outlet
  const short=(t,outlet)=>{t=String(t||'').replace(/\s+/g,' ').trim().replace(/^(?:abstract|summary)[:.\s]+(?=[A-Z])/i,'');t=t.replace(/^[^.!?]{5,200}\?\s+/,'');
    const o=String(outlet||'').toLowerCase().replace(/^the /,''),r=t.match(/^(?:The\s+)?(.{2,40}?)\s+reports\s+that\s+(.+)$/);
    if(o&&r&&r[1].toLowerCase().replace(/^the /,'')===o)t=r[2].charAt(0).toUpperCase()+r[2].slice(1);
    const m=t.match(/^.{20,160}?[.!?](?=\s|$)/);if(m)return m[0];if(t.length<=160)return t;
    const c=t.slice(0,160).match(/^(.{40,}?)(?:[,;:]\s|\s—\s)/);return c?c[1]+'.':'';};
  const title=t=>/[a-z]/.test(t||'')?t:String(t||'').toLowerCase().replace(/(^|[\s:—-])(\S)/g,(m,a,b)=>a+b.toUpperCase()).replace(/\bAi\b/g,'AI');
  // names in capitals ("CHAU TRAN BAO") and outlets in lower case ("ceoworld magazine")
  const name=n=>/[a-z]/.test(n||'')?n:String(n||'').toLowerCase().replace(/(^|[\s'-])(\S)/g,(m,a,b)=>a+b.toUpperCase());
  const outlet=o=>o&&o===o.toLowerCase()?o.replace(/(^|\s)(\S)/g,(m,a,b)=>a+b.toUpperCase()):o;
  function row(r){
    const href=local(r.url);if(!href)return '';
    const src=outlet(r.venue||r.outlet),s=r.snippet?short(r.snippet,r.venue||r.outlet):'';
    const meta=[(r.authors||[]).slice(0,3).map(name).join(', '),src,r.date?fmtDate(r.date):r.year].filter(Boolean).map(esc).join(' · ');
    return '<li><a class="t" href="'+esc(href)+'"'+(r.type==='news'?' rel="noopener"':'')+'>'+esc(title(r.title))+'</a>'
      +(s?'<p class="s">'+esc(s)+'</p>':'')+(meta?'<p class="meta">'+meta+'</p>':'')+'</li>';
  }
  async function run(push){
    const q=f.q.value.trim(),mine=++seq;
    if(push)history.replaceState(null,'',q?'?q='+encodeURIComponent(q):location.pathname);
    out.innerHTML='';
    if(!q){st.textContent='';return;}
    st.textContent='Searching…';
    try{
      const response=await fetch(API+'/api/search?'+new URLSearchParams({q,type:'paper,news,author,claim'})+'&limit=50&src=site');
      if(!response.ok)throw new Error('Search failed');
      const data=await response.json();if(mine!==seq)return;
      const results=data.results||[];
      if(!results.length){st.innerHTML='No results for “'+esc(q)+'”. '+tries;return;}
      st.textContent='';
      out.innerHTML=GROUPS.map(([type,label,route])=>{
        const rows=results.filter(r=>r.type===type);if(!rows.length)return '';
        const more=route&&rows.length>5?'<p><a href="../'+route+'/?q='+encodeURIComponent(q)+'">See all '+NOUN[route]+' matching “'+esc(q)+'”</a></p>':'';
        return '<h2>'+label+'</h2><ol class="rows">'+rows.slice(0,5).map(row).join('')+'</ol>'+more;
      }).join('');
    }catch(_){if(mine===seq)st.textContent='Search is unavailable right now. Try again, or browse Research and Questions from the menu.';}
  }
  f.addEventListener('submit',e=>{e.preventDefault();clearTimeout(timer);run(true);});
  f.q.addEventListener('input',()=>{++seq;clearTimeout(timer);timer=setTimeout(()=>run(true),250);});
  function restore(){f.q.value=new URLSearchParams(location.search).get('q')||'';run(false);}
  window.addEventListener('popstate',restore);restore();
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
  var KIND = {paper: 'Research', news: 'News', claim: 'Question'};
  var boxes = document.querySelectorAll('.ask');
  if (!boxes.length) return;
  fetch(API + '/api/ask/status').then(function(r){ return r.json(); }).then(function(d){
    if (d && d.enabled) boxes.forEach(setup);
  }).catch(function(){});

  function setup(box){
    var root = box.getAttribute('data-root') || '..', page = box.getAttribute('data-page') || '';
    box.hidden = false;
    // /search/: one plain "Ask a question" field under the search box; the
    // answer is written into the page right below it (no overlay).
    var af = box.querySelector('.ask-form');
    af.addEventListener('submit', function(e){
      e.preventDefault(); var v = af.querySelector('input').value.trim(); if (v.length >= 3) ask(v, null);
    });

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
    """Ask the guide, only on /search/ (2026-10-24): one plain field under the
    search box, hidden until the backend reports it is enabled, so the page
    reads the same with it switched off or without JavaScript."""
    if not BACKEND_URL:
        return ""
    return (f'<section class="ask" id="ask" hidden data-root="{root}" data-page="search">'
            '<form class="ask-form"><label class="field grow" for="ask-q">Ask a question'
            '<input id="ask-q" type="text" maxlength="400" '
            'placeholder="For example: does AI raise wages for low-paid workers?"></label>'
            '<button type="submit" class="btn">Ask</button></form>'
            '<p class="meta">A short AI-written answer that cites the papers and news it used. It covers '
            'the five questions only.</p><div class="ask-out"></div></section>'
            f'<script>{ASK_JS.replace("%s", json.dumps(BACKEND_URL), 1)}</script>')


def build_search():
    """/search/: one box over the questions, papers, news and researchers,
    answered live by the Convex backend's full-text index (published content
    only), with Ask the guide under it when the backend enables it."""
    d = OUT / "search"
    d.mkdir(parents=True, exist_ok=True)
    if not BACKEND_URL:
        (d / "index.html").write_text(page("Search · AI & the Economy", "search", '<h1>Search</h1><p class="lead">Search is not available in this copy of the guide. Browse <a href="../research/">research</a>, <a href="../news/">news</a> or <a href="../authors/">researchers</a> instead.</p>'), encoding="utf-8")
        return
    body = f"""<div class="search-page">
<h1>Search</h1>
<p class="lead">Find the questions, research, news and researchers in this guide.</p>
<form id="sf" role="search" action="./">
<label for="guide-search" class="visually-hidden">Search the guide</label>
<input id="guide-search" type="search" name="q" autofocus placeholder="For example: call centres, wages, Acemoglu">
<button type="submit">Search</button>
</form>
{ask_html("..")}
<p class="meta" id="st" role="status"></p>
<div id="results"></div>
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
    if graph:  # recompute every build (<1 s) so the stats always match the graph
        per_node, graph["netstats"] = graph_stats.compute(graph["nodes"], graph["links"])
        graph_stats.match_labels(graph["netstats"], per_node, graph_stats.load_labels())
        for n in graph["nodes"]:
            n.update(per_node[n["id"]])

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

    ux.configure(papers, news, graph, people, stance_latest, claim_notes, paper_explainers, slugs, papers_by_key, evidence_rows, CLAIM_QUESTIONS, api=BACKEND_URL)
    build_research(papers, slugs)
    if news:
        build_news(news)
    build_about(sigs, (graph or {}).get("stats", {}).get("nodes") or len((graph or {}).get("nodes", [])))
    build_authors(people, graph, stance_latest, papers, papers_by_key, news, slugs)
    build_debate(claim_notes, stance_latest, graph, papers, papers_by_key, evidence_rows, slugs,
                 datapoint_records, paper_stances, people)
    build_paper_pages(papers, slugs, paper_explainers)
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
