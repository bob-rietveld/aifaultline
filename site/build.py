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
import theme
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
   titles; 12 only for chart ticks inside an SVG); two weights (400, 510);
   spacing from 8 / 16 / 24 / 32 / 48 / 56; 4px radius; no shadows, gradients,
   pills, cards or uppercase labels. White space and one hairline separate
   things. Stance colours appear only in stance bars and badges, always next
   to a word. Every text colour passes WCAG AA; dark mode follows the device.
   Rev. 6 (2026-10-27), lessons from Linear's design (see site/DESIGN.md):
   colours generated from three inputs (site/theme.py); chrome recedes so the
   content leads; hairlines only between rows; headings at weight 510 with
   tight tracking; tabular figures only where numbers line up; hover states
   that appear at once and fade out; keyboard shortcuts; whole rows clickable. */
""" + theme.css() + """
:root { --radius:4px; --control-h:40px; --measure:68ch;
  --speed-quick:.1s; --speed:.15s; --ease-out:cubic-bezier(.25,.46,.45,.94); }
* { box-sizing: border-box; }
html { scroll-padding-top: 72px; -webkit-text-size-adjust: 100%; }
body {
  margin: 0; background: var(--page); color: var(--ink-1);
  font-family: "Inter Variable", "Inter", system-ui, -apple-system, "Segoe UI", sans-serif;
  font-size: 16px; line-height: 1.6; letter-spacing: -.011em;
  -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale;
  text-rendering: optimizeLegibility; -webkit-tap-highlight-color: transparent;
}
::selection { background: var(--selection); color: var(--ink-1); }
html { scrollbar-color: var(--border-control) transparent; }
/* Numbers line up where they are compared (dates, counts, legends), and
   nowhere else: tabular spacing on running text widens hyphens and dashes. */
.meta, .legend, .qnum, .pager, .facts, table, time, .num, .stance-badge, kbd {
  font-variant-numeric: tabular-nums lining-nums; }
.wrap { max-width: 960px; margin: 0 auto; padding: 0 16px; }
a { color: var(--accent); text-decoration: underline; text-decoration-thickness: 1px;
  text-underline-offset: 3px; text-decoration-color: var(--border-ghost);
  transition: color var(--speed) var(--ease-out), text-decoration-color var(--speed) var(--ease-out); }
/* Hover appears at once and fades out (Linear: highlight in 0s, out .15s). */
a:hover { text-decoration-color: currentColor; transition-duration: 0s; }
/* Links inside prose read as text with a quiet underline, so a paragraph full
   of names doesn't compete with the page's one action (Linear: "don't compete
   for attention you haven't earned"). The accent marks where you can go next. */
.md a, .lede a, .s a, .cites a { color: var(--ink-1); text-decoration-color: var(--border-control); }
.md a:hover, .lede a:hover, .s a:hover, .cites a:hover { color: var(--accent); text-decoration-color: currentColor; }
a, code { overflow-wrap: anywhere; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
p { margin: 0 0 16px; text-wrap: pretty; }
.md, .paper, table.db td { overflow-wrap: break-word; }
/* Headings: medium weight and tight tracking (Linear's titles: 510,
   -0.022em at display sizes, -0.012em below), so hierarchy comes from size
   and weight rather than colour or rules. */
h1, h2, h3 { font-weight: 510; text-wrap: balance; }
h1 { font-size: 32px; line-height: 1.2; letter-spacing: -.022em; margin: 48px 0 16px; max-width: 24em; }
h2 { font-size: 22px; line-height: 1.3; letter-spacing: -.014em; margin: 56px 0 16px; }
h3 { font-size: 16px; line-height: 1.4; margin: 32px 0 8px; }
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

/* Header: one row, at most 56px, sticky, one hairline. The chrome recedes
   (Linear, 2026: navigation "should recede" so the content leads): links in
   the secondary ink, the current place marked by ink and a quiet tint rather
   than an accent underline, the search box a soft field with its "/" key. */
.site-nav { border-bottom: 1px solid var(--grid); background: var(--page);
  position: sticky; top: 0; z-index: 10; }
.site-nav .row { max-width: 960px; margin: 0 auto; padding: 0 16px; min-height: 55px;
  display: flex; align-items: center; gap: 24px; }
.site-nav .brand { font-weight: 510; color: var(--ink-1); font-size: 16px; letter-spacing: -.014em;
  text-decoration: none; white-space: nowrap; }
.site-nav .items { display: flex; align-items: center; gap: 4px;
  flex: 1 1 auto; min-width: 0; }
.site-nav a.item { display: flex; align-items: center; height: 32px; padding: 0 8px;
  border-radius: var(--radius); color: var(--ink-2); font-size: 14px; text-decoration: none;
  white-space: nowrap; transition: color var(--speed) var(--ease-out), background-color var(--speed) var(--ease-out); }
.site-nav a.item:hover { color: var(--ink-1); background: var(--hover); transition-duration: 0s; }
.site-nav a.item.on { color: var(--ink-1); background: var(--hover); }
.site-nav .nav-search { margin-left: auto; display: flex; align-items: center; min-width: 0; position: relative; }
.site-nav .nav-search kbd { position: absolute; right: 8px; top: 50%; transform: translateY(-50%);
  pointer-events: none; }
.site-nav .nav-search input:focus + kbd, .site-nav .nav-search input:not(:placeholder-shown) + kbd { display: none; }
.site-nav .nav-toggle { font: inherit; font-size: 14px; cursor: pointer;
  border: 0; background: transparent; color: var(--ink-1);
  border-radius: var(--radius); height: 44px; padding: 0 8px; margin-right: -8px; white-space: nowrap;
  flex: none; display: none; }
.site-nav .nav-toggle:hover { background: var(--hover); }
.site-nav .nav-mobile-search { display: none; font-size: 14px; white-space: nowrap; margin-left: auto;
  color: var(--ink-1); text-decoration: none; line-height: 44px; padding: 0 8px; border-radius: var(--radius); }
.site-nav .nav-mobile-search:hover { background: var(--hover); }
kbd { display: inline-block; font: inherit; font-size: 14px; line-height: 20px; min-width: 20px; padding: 0 4px; text-align: center;
  color: var(--ink-2); border: 1px solid var(--grid); border-radius: var(--radius); background: var(--page); }
@media (max-width: 860px) {
  .site-nav .row { gap: 8px; flex-wrap: wrap; padding: 6px 16px; }
  .site-nav .nav-toggle:hover, .site-nav .nav-mobile-search:hover { background: transparent; }
  .site-nav.open .nav-toggle { background: var(--hover); }
  .site-nav .nav-toggle, .site-nav .nav-mobile-search { display: inline-block; }
  .site-nav .items { display: none; flex: 1 0 100%; align-self: auto; align-items: stretch;
    flex-direction: column; gap: 0; padding: 8px 0; border-top: 1px solid var(--grid); }
  .site-nav.open .items { display: flex; }
  .site-nav .items a.item { height: 44px; padding: 0 8px; font-size: 16px; color: var(--ink-1); }
  .site-nav .nav-search { margin: 8px 0 0; }
  .site-nav .nav-search input { width: 100%; font-size: 16px; height: var(--control-h); }
  .site-nav .nav-search kbd { display: none; }
}
input[type=search], input[type=email], input[type=text]:not(.hp), input:not([type]), select {
  font: inherit; font-size: 16px; color: var(--ink-1); background: var(--surface-1);
  border: 1px solid var(--border-control); border-radius: var(--radius);
  height: var(--control-h); padding: 0 8px; transition: border-color var(--speed) var(--ease-out); }
input::placeholder { color: var(--ink-2); opacity: 1; }
input[type=checkbox] { accent-color: var(--accent); width: 16px; height: 16px; margin: 0; }
.nav-search input { width: 14em; max-width: 100%; height: 32px; font-size: 14px; padding-right: 32px;
  background: var(--band); border-color: var(--grid); }
.nav-search input:hover { border-color: var(--border-control); }
input:focus, select:focus { outline: 1px solid var(--accent); outline-offset: 0;
  border-color: var(--accent); }
input:hover, select:hover { border-color: var(--ink-2); }

/* Buttons: one filled button per page, everything else a ghost or a link. */
.signup button, .search-page #sf button, .btn.primary { display: inline-flex; align-items: center;
  font: inherit; font-size: 16px; font-weight: 510; cursor: pointer; border: 1px solid transparent;
  background: var(--accent); color: var(--on-accent); border-radius: var(--radius);
  height: var(--control-h); padding: 0 16px; white-space: nowrap; text-decoration: none;
  transition: background-color var(--speed) var(--ease-out), border-color var(--speed) var(--ease-out); }
.signup button:hover, .search-page #sf button:hover, .btn.primary:hover { background: var(--accent-hover);
  color: var(--on-accent); transition-duration: 0s; }
.btn.primary:active, .signup button:active, .btn:active { transform: translateY(1px); }
/* the signup ends pages that already have their one filled button */
.signup button { background: transparent; color: var(--accent); border-color: var(--border-ghost); }
.signup button:hover { background: transparent; color: var(--accent); border-color: var(--accent); }
.signup button:disabled, .btn:disabled { opacity: .5; cursor: not-allowed; }
.btn { font: inherit; font-size: 14px; font-weight: 400; cursor: pointer; color: var(--accent);
  background: transparent; border: 1px solid var(--border-ghost); border-radius: var(--radius);
  height: var(--control-h); padding: 0 16px; margin: 16px 0; white-space: nowrap; }
.btn:hover { border-color: var(--accent); transition-duration: 0s; }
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
   ruled row with a title link, one plain sentence and one grey meta line.
   Linear's lists, adapted: the whole row is the target (the title link's
   hit area covers it), the hover tint appears at once and fades out, j / k
   walk the rows, and the hairline sits only between rows. */
.rows, .search-page ol { list-style: none; padding: 0; margin: 0 0 24px; max-width: var(--measure); }
.rows > li, .search-page ol > li { position: relative; padding: 16px 8px; margin: 0 -8px;
  transition: background-color var(--speed) var(--ease-out); }
/* the hairline keeps the text's edges; only the hover tint reaches past them */
.rows > li:not([hidden]) ~ li::before, .search-page ol > li + li::before, .questions > li + li::before {
  content: ""; position: absolute; top: -1px; left: 8px; right: 8px; border-top: 1px solid var(--grid); }
.rows > li:not([hidden]) ~ li:hover::before, .rows > li:hover + li:not([hidden])::before,
.rows > li:not([hidden]) ~ li:focus-within::before, .rows > li:focus-within + li:not([hidden])::before,
.questions > li:hover::before,
.questions > li:hover + li::before, .search-page ol > li:hover::before,
.search-page ol > li:hover + li::before { border-color: transparent; }
.rows > li:has(a.t):hover, .search-page ol > li:has(a.t):hover, .rows > li:focus-within,
.search-page ol > li:focus-within { background: var(--hover); transition-duration: 0s; }
.rows > li[hidden] { display: none; }
.rows .t, .paper .t, .search-page ol .t { font-size: 16px; font-weight: 510; line-height: 1.4;
  margin: 0; color: var(--ink-1); letter-spacing: -.011em; }
.rows a.t, .search-page ol a.t { color: var(--ink-1); text-decoration: none; }
.rows a.t::after, .search-page ol a.t::after { content: ""; position: absolute; inset: 0; }
.rows a.t:focus-visible, .search-page ol a.t:focus-visible { outline: 0; }
.rows > li:has(a.t:focus-visible), .search-page ol > li:has(a.t:focus-visible) {
  outline: 2px solid var(--accent); outline-offset: -2px; border-radius: var(--radius); }
.rows li a:not(.t), .search-page ol li a:not(.t) { position: relative; z-index: 1; }
.paper .t a { color: var(--ink-1); text-decoration: underline; text-decoration-color: var(--border-ghost); }
a.plain { color: var(--ink-1); text-decoration: none; }
.rows a.t:hover, .search-page ol a.t:hover { color: var(--ink-1); }
.paper .t a:hover, a.plain:hover { color: var(--accent); text-decoration: underline; text-decoration-color: currentColor; }
.rows .s, .search-page ol .s { margin: 4px 0 0; }
.rows .meta, .paper .meta, .search-page ol .meta { margin: 4px 0 0; color: var(--ink-2); font-size: 14px; }
.paper { padding: 16px 0; margin: 0; }
.paper + .paper { border-top: 1px solid var(--grid); }
.paper .meta a { color: var(--ink-2); }
.paper .desc { font-size: 14px; color: var(--ink-2); margin: 8px 0 0; max-width: var(--measure); }
ul.latest { list-style: none; padding: 0; margin: 0; }
ul.latest li { padding: 16px 0; margin: 0; }
ul.latest li + li { border-top: 1px solid var(--grid); }
.list-controls { display: flex; gap: 16px; flex-wrap: wrap; align-items: flex-end; margin: 0 0 24px;
  max-width: var(--measure); }
.list-controls[hidden] { display: none; }
.field { display: flex; flex-direction: column; gap: 8px; font-size: 14px; color: var(--ink-2); min-width: 0; }
.field.grow { flex: 1 1 16em; }
.field input { width: 100%; }
/* Pager: "Newer" / "Older" links under a list; the page lives in ?page=. */
.pager { display: flex; gap: 24px; flex-wrap: wrap; align-items: baseline; margin: 16px 0 24px; font-size: 16px; }
.pager span { color: var(--ink-2); font-size: 14px; }

/* Home: the five questions, numbered like a contents list. */
.questions { list-style: none; padding: 0; margin: 0 0 16px; max-width: var(--measure); }
.questions > li { position: relative; display: grid; grid-template-columns: 32px minmax(0, 1fr); gap: 0 8px;
  padding: 24px 8px; margin: 0 -8px; transition: background-color var(--speed) var(--ease-out); }
.questions > li:hover, .questions > li:focus-within { background: var(--hover); transition-duration: 0s; }
.questions .qnum { color: var(--ink-2); line-height: 1.4; }
.questions .t { font-weight: 510; font-size: 22px; letter-spacing: -.014em; line-height: 1.3;
  color: var(--ink-1); text-decoration: none; }
.questions .t::after { content: ""; position: absolute; inset: 0; }
.questions .t:focus-visible { outline: 0; }
.questions > li:has(.t:focus-visible) { outline: 2px solid var(--accent); outline-offset: -2px; border-radius: var(--radius); }
.questions .qnum { font-size: 22px; line-height: 1.3; }
.questions .s { margin: 8px 0 16px; color: var(--ink-2); }
.questions .meta { margin: 8px 0 0; }

/* Search and Ask the guide (/search/ only). */
.search-page form { display: flex; gap: 8px; flex-wrap: wrap; align-items: flex-end; margin: 0 0 16px; }
.search-page input[type=search] { flex: 1; min-width: 0; height: 48px; }
.search-page #sf button, .ask form .btn { height: 48px; margin: 0; }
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
.ask .ask-q { font-size: 22px; font-weight: 510; letter-spacing: -.014em; margin: 24px 0 8px; }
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
table.db th { text-align: left; font-size: 14px; color: var(--ink-2); font-weight: 510;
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

.md blockquote { margin: 16px 0; padding: 0 0 0 16px; border-left: 2px solid var(--grid);
  color: var(--ink-1); max-width: var(--measure); }
.md h1 { font-size: 22px; }
.md h2 { margin-top: 32px; }
.md h3, .md h4 { margin: 24px 0 8px; font-size: 16px; font-weight: 510; }
.md p { margin: 8px 0; }
.md hr { border: 0; border-top: 1px solid var(--grid); margin: 24px 0; }

/* Footer: one quiet row of at most six links, no columns. */
footer { margin: 56px 0 48px; padding-top: 24px; border-top: 1px solid var(--grid); max-width: var(--measure);
  font-size: 14px; color: var(--ink-2); }
footer ul { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px 24px; }
footer li + li { margin-top: 0; }
footer a { color: var(--ink-2); text-decoration-color: transparent; }
footer a:hover { color: var(--accent); }

/* The AI label: the same plain words everywhere, linked to /about/. */
.ai-chip { font-size: 14px; font-weight: 400; color: var(--ink-2); white-space: nowrap;
  vertical-align: baseline; letter-spacing: 0; text-decoration-color: var(--grid); }
h1 .ai-chip, h2 .ai-chip, h3 .ai-chip { margin-left: 8px; }
.ai-chip:hover { color: var(--accent); }

/* Stance: firm = filled, leaning = outlined, unknown = dashed outline so it
   never reads as a position. Always labelled in words. */
.stance-badge { display: inline-flex; align-items: center; font-size: 14px; font-weight: 510;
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
.stance-bar .bar { display: flex; height: 6px; gap: 2px; }
.stance-bar .bar span { display: block; border-radius: 1px; }
.stance-bar .legend { display: flex; column-gap: 16px; flex-wrap: wrap; font-size: 14px;
  line-height: 1.5; color: var(--ink-2); font-variant-numeric: tabular-nums; }
.stance-bar .legend > span { display: inline-flex; align-items: center; gap: 8px; }
.stance-bar .legend i { width: 8px; height: 8px; border-radius: 1px; }
.stance-bar .legend b { color: var(--ink-1); font-weight: 510; }
.stance-bar .agree { background: var(--agree); }
.stance-bar .mixed { background: var(--mixed); }
.stance-bar .disagree { background: var(--disagree); }

/* Paper pages: the explainer steps and the facts list. */
.path-step { display: grid; grid-template-columns: 32px 1fr; gap: 16px; padding: 16px 0;
  border-bottom: 1px solid var(--grid); margin: 0; }
.path-step .n { width: 32px; height: 32px; border-radius: var(--radius);
  border: 1px solid var(--grid); color: var(--ink-2);
  display: flex; align-items: center; justify-content: center; font-size: 14px;
  font-variant-numeric: tabular-nums; }
.path-step > div:last-child { min-width: 0; }
.path-step .t { font-weight: 510; }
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

# The one header script: the mobile "Menu" toggle, plus keyboard shortcuts
# (Linear is keyboard-first; a reading guide needs only a few): / or Ctrl/Cmd+K
# to search (the page's own list filter when it has one), j / k to walk the
# rows of a list, g then h / q / r / n / p / a to go to a place, Esc to leave a
# field. Never while typing, never with other modifiers. Dark mode follows
# prefers-color-scheme only (the theme button was cut on 2026-10-24).
NAV_JS = r"""
window.__toggleNav = function (btn) {
  var open = btn.closest('.site-nav').classList.toggle('open');
  btn.setAttribute('aria-expanded', open ? 'true' : 'false');
};
(function () {
  var g = 0, places = {h: '', q: 'index.html#h-questions', r: 'research/', n: 'news/', p: 'authors/', a: 'about/'};
  function typing(t) { return t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)); }
  function search() {
    var f = document.getElementById('q') || document.querySelector('.search-page input[type=search]') ||
      document.querySelector('.nav-search input');
    if (f && f.offsetParent === null) location.href = document.querySelector('.nav-mobile-search').href;
    else if (f) { f.focus(); f.select(); }
  }
  function walk(d) {
    var links = Array.prototype.filter.call(
      document.querySelectorAll('main .rows > li > a.t, main .questions a.t, main .search-page ol a.t, #results a.t'),
      function (a) { return a.offsetParent !== null; });
    if (!links.length) return;
    var i = links.indexOf(document.activeElement);
    i = i < 0 ? (d > 0 ? 0 : links.length - 1) : Math.max(0, Math.min(links.length - 1, i + d));
    links[i].focus(); links[i].scrollIntoView({block: 'nearest'});
  }
  document.addEventListener('keydown', function (e) {
    if (e.defaultPrevented) return;
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); search(); return; }
    if (e.key === 'Escape' && typing(e.target)) { e.target.blur(); return; }
    if (e.metaKey || e.ctrlKey || e.altKey || typing(e.target)) return;
    if (g) {
      g = 0;
      if (e.key in places) {
        var root = (document.getElementById('ux-data') || {}).getAttribute ?
          document.getElementById('ux-data').getAttribute('data-root') : '.';
        location.href = root + '/' + (places[e.key] || 'index.html'); e.preventDefault();
      }
      return;
    }
    if (e.key === '/') { e.preventDefault(); search(); }
    else if (e.key === 'j') { e.preventDefault(); walk(1); }
    else if (e.key === 'k') { e.preventDefault(); walk(-1); }
    else if (e.key === 'g') { g = 1; setTimeout(function () { g = 0; }, 1200); }
  });
})();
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
            'aria-label="Search the guide" autocomplete="off">'
            '<kbd aria-hidden="true" title="Press / to search">/</kbd></form>')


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
<h2 id="keyboard">Keyboard shortcuts</h2>
<p>Press <kbd>/</kbd> to search (on a list page it searches that list), <kbd>j</kbd> and
<kbd>k</kbd> to move through a list and <kbd>Enter</kbd> to open the row, and <kbd>g</kbd> then
<kbd>h</kbd>, <kbd>q</kbd>, <kbd>r</kbd>, <kbd>n</kbd>, <kbd>p</kbd> or <kbd>a</kbd> to go home, to the
questions, research, news, researchers (people) or this page. <kbd>Esc</kbd> leaves a search box.</p>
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
        # previous / next as two destinations side by side (Linear's docs end
        # each page this way): the direction in grey, the question in ink
        nav = "".join(
            f'<a class="{cls}" href="../{q}/"><span class="meta">{label}</span>'
            f'<span class="t">{esc(CLAIM_QUESTIONS[q])}</span></a>'
            for q, label, cls in ((prev_q, "Previous question", "prev"), (next_q, "Next question", "next"))
            if q)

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
<nav class="qnav" aria-label="Questions">{nav}</nav>
"""
        (cd / "index.html").write_text(
            page(f"{CLAIM_QUESTIONS[c]} · AI & the Economy", "debate", body, root=root),
            encoding="utf-8")


def _plain(text):
    return re.sub(r"[*_`#>\[\]()]", " ", text or "")


def build_authors(people, graph, stance_latest, papers, papers_by_key, news=(), slugs=None):
    """The researchers section: a searchable directory of every researcher on
    the co-authorship map and one profile page per profiled researcher at
    authors/<id>/. (The network map was cut on 2026-10-24; it redirects here.)"""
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
               prev="Previous page", next_="Next page")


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
