#!/usr/bin/env python3
"""Build the GitHub Pages site into _site/.

Stdlib only — no dependencies. Reads the data stores (signatures, papers,
news, network graph, editorial content) and emits a static field-guide site:

  _site/
    index.html            landing page: the five debate claims + what's new
    debate/               one page per debate claim + state of the debate
    research/             evidence library (+ research/p/<slug>/ paper pages)
    paper/                the living paper (rendered by Quarto in CI)
    news/                 curated news feed
    authors/              searchable author directory + co-authorship network map,
                          and authors/<id>/ researcher profiles
    about/                the letter, methods, AI-labeling and editorial rules
    data/                 raw database downloads (jsonl/json/csv) + docs

Sections cut in the simplification pass (start/, learn/, resources/,
briefing/, digests/, letter/, dashboard/, signatures/) get a redirect
stub, as do network/ and people/ (now authors/), so old links still land
somewhere useful.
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
from collections import Counter, defaultdict
import sys
from datetime import date, datetime, timezone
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
# where the browser sends events (no key, no tracking code at all). POSTHOG_HOST wins when set: since 2026-11-01
# that is PostHog's managed reverse proxy on our own subdomain
# (https://t.aifaultline.com, set up by Bob in PostHog > Settings > Managed
# reverse proxy), so blockers that drop requests to posthog.com don't drop them.
# Without it, POSTHOG_PROXY_PATH (e.g. /rel) sends events to that path on the
# site itself, where Render rewrites them to PostHog (render.yaml: routes), and
# without either they go straight to PostHog EU.
POSTHOG_KEY = os.environ.get("POSTHOG_KEY", "").strip()
POSTHOG_PROXY_PATH = "/" + os.environ.get("POSTHOG_PROXY_PATH", "").strip().strip("/")
POSTHOG_HOST = (_url_env("POSTHOG_HOST", "") or
                (POSTHOG_PROXY_PATH if POSTHOG_PROXY_PATH != "/" else "https://eu.i.posthog.com"))

# the publish gates (search → evaluate → publish) live with their pipelines;
# the site only shows what passes them and never displays the assessments
sys.path.insert(0, str(ROOT / "research" / "scripts"))
import assess  # noqa: E402
import source_rank  # noqa: E402  (where each paper appeared, on public journal rankings)
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location(
    "news_assess", ROOT / "news" / "scripts" / "assess.py")
news_assess = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(news_assess)
sys.path.insert(0, str(ROOT / "network" / "scripts"))
import graph_stats  # noqa: E402  (network statistics, recomputed every build)
import fields as net_fields  # noqa: E402  (economist / computer scientist, from OpenAlex)
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (every data store lives in Convex: scripts/store.py)

import ux
import agent_md  # noqa: E402  (index.md beside every page, for agents)
import discovery
import viewpoints  # noqa: E402  (question-page charts from the per-paper data points)
import disagree  # noqa: E402  (question pages: why they disagree, from the crux notes)
import main_arguments  # noqa: E402  (question pages: the main arguments, from paper_arguments)
import research_map  # noqa: E402  (question pages: the map of the research, from paper_map)
import paper_map as paper_map_mod  # noqa: E402  (research/scripts: the map and its AI-written area names)
import arguments as arguments_mod  # noqa: E402  (research/scripts: the frozen argument lists)
import indicators as indicators_page  # noqa: E402  (/indicators/: NL, EU and US, after Stanford)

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

# The brand (2026-11-01, Bob bought aifaultline.com): "AI Fault Line", the
# place where experts looking at the same developments split. The mark is a
# fault line: one jagged stroke, Indigo on the favicon, ink in the menu.
SITE_NAME = "AI Fault Line"
SITE_TAGLINE = "Why experts disagree about AI and the economy"
SITE_DESCRIPTION = (
    "AI Fault Line is a neutral, evidence-cited field guide to why experts looking at "
    "the same developments disagree about AI's effect on productivity, jobs, inequality, "
    "regulation and the pace of change."
)
FAULT_PATH = "M2 9 L6 9 L8.5 4 L11.5 14 L14 7 L16 9 L22 9"
FAVICON = (
    "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'>"
    "<rect width='24' height='24' rx='4' fill='%23533afd'/>"
    "<path d='" + FAULT_PATH.replace(" ", "%20") + "' transform='translate(0 3)' fill='none' "
    "stroke='white' stroke-width='2.2' stroke-linejoin='round' stroke-linecap='round'/></svg>"
)
# the link-preview image (LinkedIn, X, Slack…): a static file in git, copied
# to /og.png by every build; crawlers need an absolute URL
OG_IMAGE = (os.environ.get("SITE_URL") or "https://aifaultline.com").rstrip("/") + "/og.png"
BRAND_MARK = (
    '<svg class="brand-mark" viewBox="0 0 24 18" width="20" height="15" aria-hidden="true">'
    f'<path d="{FAULT_PATH}" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linejoin="round" stroke-linecap="round"/></svg>'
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
@media (max-width: 640px) { .back { margin: 24px 0 0; } .back + h1 { margin-top: 8px; } }
.back a { color: var(--ink-2); text-decoration: none; }
.back a:hover { color: var(--accent); }
.label { display: block; font-size: 12px; font-weight: 600; text-transform: uppercase;
  letter-spacing: .05em; color: var(--ink-2); margin: 0 0 8px; }
.lede { max-width: var(--measure); }
.paper-by { margin: 0 0 4px; font-size: 16px; max-width: var(--measure); }
.paper-by + .sub { margin-bottom: 24px; }
.paper-abstract { max-width: var(--measure); }
.paper-abstract .lede { margin-top: 4px; }
.paper-debate { margin: 16px 0; }
.paper-debate ul { list-style: none; padding: 0; margin: 4px 0; }
.paper-debate li { padding: 4px 0; }
.paper-debate .paper-args li { padding: 6px 0; }
.paper-args blockquote, .arg-quote { margin: 2px 0 0; padding: 0 0 0 12px; border-left: 2px solid var(--grid);
  font-size: 14px; color: var(--ink-2); max-width: var(--measure); }
.sub { color: var(--ink-2); margin: 0 0 32px; font-size: 16px; max-width: var(--measure); }
.md p, .md li, main > p, main > ul, main > ol, section > p { max-width: var(--measure); }
main li + li { margin-top: 4px; }
.muted { color: var(--ink-3); }
.small { font-size: 14px; }

.site-nav { border-bottom: 1px solid var(--grid); background: var(--page);
  position: sticky; top: 0; z-index: 10; }
.site-nav .row { max-width: 960px; margin: 0 auto; padding: 0 20px; min-height: 72px;
  display: flex; align-items: center; gap: 24px; }
.site-nav .brand { font-weight: 600; color: var(--ink-1); font-size: 16px;
  text-decoration: none; white-space: nowrap; display: inline-flex; align-items: center; gap: 8px; }
.site-nav .brand-mark { color: var(--accent); flex: none; }
.site-nav .items { display: flex; align-items: stretch; align-self: stretch; gap: 24px;
  flex: 1 1 auto; min-width: 0; }
.site-nav a.item { display: flex; align-items: center; align-self: stretch;
  color: var(--ink-1); font-size: 14px; text-decoration: none; white-space: nowrap; }
.site-nav a.item:hover { color: var(--accent); }
.site-nav a.item.on { color: var(--accent); box-shadow: inset 0 -2px 0 var(--accent); }
/* Authors carries a submenu (People, Network): a ruled box under the item. */
.site-nav .has-sub { position: relative; display: flex; align-self: stretch; }
.site-nav .has-sub > a.item::after { content: ""; width: 6px; height: 6px; margin: -3px 0 0 6px;
  border: solid currentColor; border-width: 0 1.5px 1.5px 0; transform: rotate(45deg); }
.site-nav .subnav { display: none; position: absolute; top: 100%; left: -12px; min-width: 160px;
  background: var(--page); border: 1px solid var(--border); border-radius: var(--radius);
  padding: 4px 0; z-index: 11; }
.site-nav .has-sub:hover .subnav, .site-nav .has-sub:focus-within .subnav { display: block; }
.site-nav .subnav a { display: block; padding: 8px 12px; font-size: 14px; color: var(--ink-1);
  text-decoration: none; white-space: nowrap; }
.site-nav .subnav a:hover { color: var(--accent); background: var(--band); }
.site-nav .subnav a.on { color: var(--accent); }
.site-nav .nav-search { margin-left: auto; display: flex; align-items: center; min-width: 0; }
.site-nav .theme-btn, .site-nav .nav-toggle { font: inherit; font-size: 14px; cursor: pointer;
  border: 1px solid var(--border-ghost); background: transparent; color: var(--accent);
  border-radius: var(--radius); height: 36px; padding: 0 12px; white-space: nowrap;
  flex: none; }
.site-nav .theme-btn { width: 36px; padding: 0; display: inline-flex;
  align-items: center; justify-content: center; }
.site-nav .theme-btn svg { width: 18px; height: 18px; display: block; }
.site-nav .theme-btn:hover, .site-nav .nav-toggle:hover { border-color: var(--accent); }
.site-nav .nav-toggle { display: none; }
.site-nav .theme-btn .to-light { display: none; }
:root[data-theme="dark"] .site-nav .theme-btn .to-dark { display: none; }
:root[data-theme="dark"] .site-nav .theme-btn .to-light { display: block; }
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .site-nav .theme-btn .to-dark { display: none; }
  :root:where(:not([data-theme="light"])) .site-nav .theme-btn .to-light { display: block; }
}
@media (max-width: 1080px) {
  .site-nav .row { gap: 12px; padding: 12px 20px; min-height: 64px; flex-wrap: wrap; }
  .site-nav .nav-toggle { display: inline-block; margin-left: auto; }
  .site-nav .items { display: none; order: 10; flex: 1 0 100%; align-self: auto;
    flex-direction: column; gap: 2px; margin-top: 4px; padding: 8px 0 4px;
    border-top: 1px solid var(--grid); }
  .site-nav.open .items { display: flex; max-height: calc(100dvh - 116px); overflow-y: auto; }
  .site-nav .items a.item { padding: 10px 8px; font-size: 16px; border-radius: var(--radius); }
  .site-nav .items a.item.on { box-shadow: inset 2px 0 0 var(--accent); background: var(--accent-soft); }
  .site-nav .has-sub { flex-direction: column; }
  .site-nav .has-sub > a.item::after { display: none; }
  .site-nav .subnav, .site-nav .has-sub:hover .subnav { display: block; position: static; border: 0;
    padding: 0 0 0 16px; background: transparent; min-width: 0; }
  .site-nav .subnav a { padding: 8px; font-size: 16px; color: var(--ink-2); }
  .site-nav .subnav a:hover { background: transparent; }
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
.share { margin: 40px 0 0; padding: 16px 0 0; border-top: 1px solid var(--grid); }
.share h2 { margin: 0 0 12px; }
.share-box { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; max-width: 36em; margin: 0 0 8px; }
.share-box input[type=email], .share-box input[type=text]:not(.hp) { width: 100%; min-width: 0; box-sizing: border-box; }
.share-actions { grid-column: 1 / -1; display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.share-actions button { font: inherit; font-size: 14px; cursor: pointer; height: var(--control-h);
  padding: 0 16px; border-radius: var(--radius); white-space: nowrap; width: 100%; }
.share-send { border: 1px solid transparent; background: var(--accent); color: var(--on-accent); }
.share-send:hover { background: var(--accent-hover); }
.share-send:disabled { opacity: .5; cursor: not-allowed; }
.share-copy-btn { border: 1px solid var(--border-ghost); background: transparent; color: var(--accent); }
.share-copy-btn:hover { border-color: var(--accent); }
.share .msg { grid-column: 1 / -1; color: var(--ink-2); font-size: 14px; margin: 0; min-height: 0; }
.share .msg:empty { display: none; }
.share .hp { position: absolute; left: -9999px; width: 1px; height: 1px; }
@media (max-width: 600px) { .share-box { grid-template-columns: 1fr; } }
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
/* the button sits level with the 48px input (incl. the follow-up box) */
.ask form button, .ask form .btn.primary { margin: 0; height: 48px; }
.search-page .mode-help { flex-basis: 100%; margin: 0; }
.search-page [data-search-only][hidden] { display: none; }
.search-page .ask { margin-top: 0; }
.ask-hero { max-width: 760px; margin: -8px 0 8px; }
.ask-hero .ask-out:not(:empty) { border-top: 1px solid var(--grid); margin-top: 16px; }
/* one box (convex/route.ts): how the query was read, with a one-click switch */
.route-note { margin: 8px 0 0; }
.route-note[hidden] { display: none; }
button.linkish { background: none; border: 0; padding: 0; height: auto; font: inherit; color: var(--accent);
  text-decoration: underline; text-underline-offset: 2px; cursor: pointer; }
button.linkish:hover { color: var(--accent-hover); }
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
.today-cols { row-gap: 32px; }
.today-cols h3.today-next { margin-top: 32px; }
ul.latest { list-style: none; padding: 0; margin: 0; border-top: 1px solid var(--grid); }
ul.latest li { padding: 12px 0; border-bottom: 1px solid var(--grid); line-height: 1.35; }
ul.latest li > a { color: var(--ink-1); text-decoration: none; }
ul.latest li > a:hover { color: var(--accent); text-decoration: underline; }
ul.latest .small { display: inline-block; margin-top: 4px; }
.home-latest li > a { font-size: 16px; font-weight: 600; }
.home-latest .kicker { display: block; font-size: 12px; color: var(--ink-2); margin-bottom: 4px; }
.home-sum { margin: 4px 0 0; font-size: 14px; color: var(--ink-2); display: -webkit-box;
  -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.home-all { margin: 16px 0 0; font-size: 14px; }
/* Today: the one boxed section on home, so the day's picks read first. */
.home-today { border: 1px solid var(--accent); border-top-width: 4px; border-radius: 4px;
  background: var(--accent-soft); padding: 40px 40px 32px; margin-top: 40px; }
.home-today .home-head h2 { font-size: 32px; font-weight: 300; letter-spacing: -0.02em; }
.home-today ul.latest, .home-today ul.latest li { border-color: color-mix(in srgb, var(--accent) 30%, transparent); }
.home-today .home-all a { font-weight: 600; }
.home-today .cols { row-gap: 32px; }
@media (max-width: 640px) { .home-today { padding: 24px 16px 20px; margin-top: 24px; } }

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

pre.code { background: var(--band); border: 1px solid var(--grid); border-radius: var(--radius);
  padding: 12px 16px; margin: 0 0 16px; overflow-x: auto; font-size: 14px; line-height: 1.5;
  color: var(--ink-1); }
pre.code code { overflow-wrap: normal; }
.table-scroll + pre.code { margin-top: 16px; }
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

footer { margin: 96px 0 48px; padding-top: 32px; border-top: 1px solid var(--grid);
  font-size: 14px; color: var(--ink-2); }
.foot-cols { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 32px 24px; }
.foot-cols h2 { margin: 0 0 12px; font-size: 12px; font-weight: 600; text-transform: uppercase;
  letter-spacing: .05em; color: var(--ink-2); border: 0; padding: 0; }
.foot-cols ul { list-style: none; margin: 0; padding: 0; }
.foot-cols li { margin: 0 0 8px; }
.foot-cols a { color: var(--ink-1); text-decoration-color: var(--grid); }
.foot-cols a:hover { color: var(--accent); text-decoration-color: currentColor; }
.foot-cols .rss { margin-left: 8px; font-size: 12px; color: var(--ink-2); }
.foot-note { margin: 40px 0 0; max-width: var(--measure); }
.foot-note a { color: var(--ink-2); }
@media (max-width: 720px) { .foot-cols { grid-template-columns: repeat(2, minmax(0, 1fr)); } }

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

THEME_JS = """
(function () {
  var t = null;
  try { t = localStorage.getItem('theme'); } catch (e) {}
  if (t === 'dark' || t === 'light') document.documentElement.dataset.theme = t;
  window.__toggleNav = function (btn) {
    var open = btn.closest('.site-nav').classList.toggle('open');
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
  };
  document.addEventListener('focusin', function (e) {
    var nav = document.querySelector('.site-nav.open');
    if (nav && !nav.contains(e.target)) window.__toggleNav(nav.querySelector('.nav-toggle'));
  });
  document.addEventListener('keydown', function (e) {
    var toggle = document.querySelector('.site-nav.open .nav-toggle');
    if (e.key === 'Escape' && toggle) {
      window.__toggleNav(toggle);
      toggle.focus();
    }
  });
  window.__toggleTheme = function () {
    var cur = document.documentElement.dataset.theme;
    if (cur !== 'dark' && cur !== 'light')
      cur = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    var next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('theme', next); } catch (e) {}
  };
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
      // discovery trails (2026-11-04): which "more like this" block was used
      var rel = a.closest('[data-related]');
      if (rel) {
        var item = a.closest('li');
        f.block = rel.getAttribute('data-related');
        f.position = item && item.parentNode === rel ? [].indexOf.call(rel.children, item) + 1 : null;
        f.target_path = u.host === location.host ? u.pathname : '';
        if (u.host !== location.host) f.domain = u.host;
        return track('clicked_related_link', f, u.href);
      }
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
      if (b.classList.contains('theme-btn'))   // after the button's own handler has switched it
        return setTimeout(function () {
          track('toggled_theme', {theme: document.documentElement.dataset.theme || ''}); }, 0);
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


# Grouped by what a visitor wants to do (2026-10-31 site review, Bob: "less
# disjointed"): the five questions first, then the shortcuts, the people, the
# library of research, news and sources, and About with the data and API.
# Every page keeps its URL; only the menu groups them.
NAV_ITEMS = [
    ("Questions", "index.html#h-questions", "debate"),
    ("Essentials", "essentials/", "essentials"),
    ("Researchers", "authors/", "authors"),
    ("Library", "research/", "library"),
    ("Indicators", "indicators/", "indicators"),
    ("About", "about/", "about"),
]

# Submenus, keyed by their parent's key. An active value of "parent/child"
# marks both the parent item and the child link.
NAV_SUB = {
    "debate": [(label, f"debate/{key}/", key) for key, label in (
        ("productivity", "Productivity and growth"), ("jobs", "Jobs"), ("inequality", "Inequality"),
        ("regulation", "Regulation"), ("pace", "Pace of change"))],
    "authors": [("People", "authors/", "people"),
                ("Network", "authors/network/", "network")],
    "library": [("Research", "research/", "research"), ("News", "news/", "news"),
                ("Sources", "sources/", "sources")],
    "indicators": [("Overview", "indicators/", "overview"),
                   ("Canaries in the Coal Mine", "indicators/canaries/", "canaries"),
                   ("Transformation Evidence", "indicators/transformation/", "transformation"),
                   ("Adoption Monitor", "indicators/adoption/", "adoption"),
                   ("Consumer Surplus", "indicators/surplus/", "surplus")],
    "about": [("About the guide", "about/", "about")],
}
if BACKEND_URL:  # the downloads and /data/api/ are served by the Convex backend
    NAV_SUB["about"] += [("Data downloads", "data/", "download"), ("API & MCP", "data/api/", "api")]
# pages whose own active key sits under another menu item: key -> (parent, child)
NAV_PARENT = {"research": ("library", "research"), "news": ("library", "news"),
              "sources": ("library", "sources"), "data": ("about", None)}

THEME_ICONS = (
    # Moon: shown in light mode (switches to dark).
    '<svg class="to-dark" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>'
    # Sun: shown in dark mode (switches to light).
    '<svg class="to-light" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="1.5" stroke-linecap="round" aria-hidden="true">'
    '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2'
    'M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>'
)


def nav_html(active, root):
    top, _, child = (active or "").partition("/")
    if top in NAV_PARENT:
        top, child = NAV_PARENT[top][0], NAV_PARENT[top][1] or child
    if top == "about" and not child:
        child = "about"
    items = []
    for label, href, key in NAV_ITEMS:
        cls = "item on" if key == top else "item"
        cur = ' aria-current="page"' if key == top and not child else ""
        link = f'<a class="{cls}" href="{root}/{href}"{cur}>{label}</a>'
        sub = NAV_SUB.get(key)
        if sub:
            subs = "".join(
                f'<a href="{root}/{h}"'
                + (' class="on" aria-current="page"' if key == top and k == child else "")
                + f">{l}</a>" for l, h, k in sub)
            link = f'<div class="has-sub">{link}<div class="subnav">{subs}</div></div>'
        items.append(link)
    return (
        '<nav class="site-nav"><div class="row">'
        f'<a class="brand" href="{root}/index.html" title="{SITE_NAME}: {SITE_TAGLINE[0].lower() + SITE_TAGLINE[1:]}">{BRAND_MARK}{SITE_NAME}</a>'
        f'<a class="nav-mobile-search" href="{root}/search/">Search</a>'
        '<button class="nav-toggle" aria-expanded="false" aria-controls="site-menu" '
        'onclick="__toggleNav(this)">Menu</button>'
        f'<div class="items" id="site-menu">{"".join(items)}{search_form_html(root)}</div>'
        '<button class="theme-btn" onclick="__toggleTheme()" title="Switch light/dark" '
        f'aria-label="Switch between light and dark mode">{THEME_ICONS}</button>'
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
<p>One email a week: the five papers and five news stories we would read first,
and the sources worth following. Reply to any issue to reach us. Confirm by
email; unsubscribe in one click.</p>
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


def share_html(kind, noun):
    """Share row for a paper or question page (Bob, 2026-11-08): copy the
    page's link, or send it by email through the Convex backend (POST
    /api/share, convex/share.ts builds the email from our own record; only
    the recipient and an optional first name come from the form). Always
    visible, no fold-out. Without CONVEX_SITE_URL only the copy button shows.
    Logs shared_link {method: copy | email, page_kind, ok}."""
    copy_btn = '<button type="button" class="share-copy-btn" onclick="__shareCopy(this)">Copy link</button>'
    if BACKEND_URL:
        controls = f"""<form class="share-box" method="post" action="{BACKEND_URL}/api/share" onsubmit="return __shareMail(this)">
<input type="email" name="to" required placeholder="Their email address" aria-label="Recipient's email address">
<input type="text" name="name" maxlength="40" placeholder="Your first name (optional)" aria-label="Your first name (optional)">
<input type="text" name="website" tabindex="-1" autocomplete="off" class="hp" aria-hidden="true">
<div class="share-actions"><button type="submit" class="share-send">Send by email</button>{copy_btn}</div>
<p class="msg" role="status"></p>
</form>
<p class="small muted">We send one email with the link and a short summary, and don't keep the address.</p>"""
    else:
        controls = f'<div class="share-box"><div class="share-actions">{copy_btn}</div><p class="msg" role="status"></p></div>'
    return f"""<section class="share" data-kind="{esc(kind)}">
<h2>Share this {esc(noun)}</h2>
{controls}
<script>
function __shareUrl(){{var b={json.dumps(_url_env("SITE_URL"))};return (b||location.origin)+location.pathname}}
function __shareKind(){{var s=document.querySelector('.share');return s?s.getAttribute('data-kind'):''}}
function __shareCopy(b){{
  var u=__shareUrl(),m=b.closest('.share-box').querySelector('.msg');
  var done=function(ok){{m.textContent=ok?'Link copied.':'Copy this link: '+u;
    if(window.__track)__track('shared_link',{{method:'copy',page_kind:__shareKind(),ok:ok}})}};
  if(navigator.clipboard&&window.isSecureContext)navigator.clipboard.writeText(u).then(function(){{done(true)}},function(){{done(false)}});
  else done(false);
}}
function __shareMail(f){{
  var m=f.querySelector('.msg'),b=f.querySelector('button');b.disabled=true;m.textContent='Sending…';
  fetch(f.action,{{method:'POST',headers:{{'Content-Type':'application/json'}},
    body:JSON.stringify({{to:f.to.value,name:f.name.value,website:f.website.value,path:location.pathname}})}})
  .then(function(r){{return r.json()}}).then(function(r){{
    m.textContent=r.ok?'Sent. Thanks for sharing.':
      (r.error==='rate_limited'?'Too many emails for now; try again later or copy the link.':
       r.error==='invalid_email'?'Please enter a valid email address.':'Email is not available right now; copy the link instead.');
    if(r.ok)f.to.value='';
    if(window.__track)__track('shared_link',{{method:'email',page_kind:__shareKind(),ok:!!r.ok,error:r.error||''}});
  }}).catch(function(){{m.textContent='Something went wrong; copy the link instead.'}})
  .finally(function(){{b.disabled=false}});
  return false;
}}
</script>
</section>"""


def host_redirect_html():
    """Send visitors on an old host (e.g. wemustactnow.onrender.com) to SITE_URL,
    same path. Render static sites cannot redirect by host, so the pages do it.
    Off unless REDIRECT_FROM_HOSTS (comma-separated) and SITE_URL are set, so a
    host is only redirected once the new domain serves the site."""
    site = _url_env("SITE_URL")
    hosts = [h.strip().lower() for h in os.environ.get("REDIRECT_FROM_HOSTS", "").split(",") if h.strip()]
    if not site or not hosts:
        return ""
    return ("<script>if(" + json.dumps(hosts) + ".indexOf(location.hostname)>=0)"
            "location.replace(" + json.dumps(site) + "+location.pathname+location.search+location.hash)"
            "</script>")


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
    """Footer on every page: four calm columns (the five questions, each with
    its RSS feed; explore; data; subscribe) and a one-line about note. The
    feeds, API and newsletter are served by the backend, so only with it."""
    li = lambda href, label, extra="": f'<li><a href="{href}">{label}</a>{extra}</li>'
    questions = "".join(
        li(f"{root}/debate/{k}/", esc(v),
           f'<a class="rss" href="{esc(feed_url(question=k))}" '
           f'aria-label="RSS feed: {esc(v)}">RSS</a>' if BACKEND_URL else "")
        for k, v in QUESTION_LABELS.items())
    explore = "".join(li(f"{root}/{h}", l) for h, l in [
        ("essentials/", "Essentials"), ("research/", "Research"), ("news/", "News"), ("sources/", "Sources"),
        ("authors/", "Researchers"), ("authors/network/", "Network")])
    data = li(f"{root}/data/", "Downloads")
    if BACKEND_URL:
        data += li(f"{root}/data/api/", "API &amp; MCP")
    data += li("https://github.com/bob-rietveld/wemustactnow", "Source code")
    subscribe = ""
    if BACKEND_URL:
        subscribe = (f'<div><h2>Subscribe</h2><ul>'
                     + li(f"{root}/index.html#newsletter", "Weekly email")
                     + li(esc(feed_url()), "RSS: everything")
                     + li(f"{root}/sources/rss/", "Build your own feed")
                     + "</ul></div>")
    return f"""<footer>
<div class="foot-cols">
<div><h2>The five questions</h2><ul>{questions}</ul></div>
<div><h2>Explore</h2><ul>{explore}</ul></div>
<div><h2>Data</h2><ul>{data}</ul></div>
{subscribe}
</div>
<p class="foot-note">An unofficial field guide to the debate around the
<a href="https://wemustactnow.ai">wemustactnow.ai</a> open letter, updated daily by an automated
pipeline. Editorial content is AI-written, evidence-cited and labeled.
<a href="{root}/about/">About and methods</a></p>
</footer>"""


def page(title, active, body, root=".."):
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(SITE_DESCRIPTION)}">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(SITE_DESCRIPTION)}">
<meta property="og:type" content="website">
<meta property="og:image" content="{OG_IMAGE}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="AI Fault Line: why experts disagree about AI and the economy">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{FAVICON}">{f'{chr(10)}<link rel="alternate" type="application/rss+xml" title="AI Fault Line" href="{esc(feed_url())}">' if BACKEND_URL else ""}
<style id="site-style">{BASE_CSS}
{(Path(__file__).parent / "ux.css").read_text()}</style>
{host_redirect_html()}<script>{THEME_JS}</script>{analytics_html()}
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


_SOURCE_RANKS = None
_STANDING = {}


def paper_standing(p):
    """(tier id, label, basis) of where a paper appeared, from public journal
    rankings (research/scripts/source_rank.py, 2026-11-03). A fact about the
    venue, shown on the site; never a curation score."""
    global _SOURCE_RANKS
    key = p.get("key")
    if key not in _STANDING:
        if _SOURCE_RANKS is None:
            try:
                _SOURCE_RANKS = source_rank.load_ranks()
            except Exception:  # noqa: BLE001  (no RePEc snapshot: curated lists only)
                _SOURCE_RANKS = source_rank.load_ranks([])
        tier, basis = source_rank.standing(p, _SOURCE_RANKS)
        _STANDING[key] = (tier, source_rank.label(tier), basis)
    return _STANDING[key]


def key_first_order(papers):
    """Papers ordered "key papers first" (2026-10-31, site review): Essentials
    picks, then the curation's core and supporting papers, then the rest; within
    each, papers from top sources first (2026-11-03, source_rank.TIERS), then
    newest. Only the order is used; no decision or score is shown."""
    tier = {"core": 1, "supporting": 2}
    decisions = {}
    try:
        for row in csv.DictReader(io.StringIO(datastore.read_text(ROOT / "research" / "data" / "decisions.csv") or "")):
            decisions[row.get("key")] = tier.get(row.get("decision"), 3)
    except Exception:  # noqa: BLE001  (no decisions yet: newest first)
        pass
    picks = set()
    for rec in load_essentials().values():
        picks |= {it.get("key") for it in rec.get("papers") or []}
    by_date = sorted(papers, key=lambda p: p.get("date") or "", reverse=True)
    return sorted(by_date, key=lambda p: (0 if p["key"] in picks else decisions.get(p["key"], 3),
                                          source_rank.TIER_ORDER[paper_standing(p)[0]]))


def build_research(papers, slugs, arg_ctx=None):
    questions = item_questions()
    arg_payload = main_arguments.library_payload(arg_ctx or {})
    records = []
    explainers = {r["id"]: r.get("explainer") or {} for r in ux.RECORDS if r["kind"] == "paper"}
    for p in key_first_order(papers):
        publication, review = publication_meta(p)
        tier, standing, _ = paper_standing(p)
        if tier in ("top", "leading", "ranked"):  # the label already says "journal"
            review = ""
        records.append({"id": p["key"], "title": p.get("title") or "", "href": "p/" + slugs[p["key"]] + "/",
                        "authors": ", ".join(a.get("name", "") for a in (p.get("authors") or [])[:3]),
                        "date": p.get("date") or "", "source": source_name(paper_source(p), venue=True),
                        "sourceSlug": (ITEM_SOURCE.get(("paper", p["key"])) or ("", ""))[1],
                        "allAuthors": " ".join(a.get("name", "") for a in (p.get("authors") or [])),
                        "authorLinks": [[a.get("name", ""), author_href(a.get("name"))]
                                        for a in (p.get("authors") or [])[:3]],
                        "theme": p.get("theme") or "Other", "questions": questions.get(("paper", p["key"]), []),
                        "summary": p.get("summary") or "", "abstract": p.get("abstract") or "",
                        "citations": p.get("cited_by") or 0, "publication": publication, "review": review,
                        "standing": standing, "standingRank": source_rank.TIER_ORDER[tier],
                        "explainer": explainers.get(p["key"], {}),
                        **arg_payload.get(p["key"], {})})
    d = OUT / "research"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(page("Research · AI Fault Line", "research",
        discovery.browser(records, "paper", LIST_JS,
                          arguments=main_arguments.options(arguments_mod.ARGUMENTS, arg_ctx or {},
                                                           {p["key"] for p in papers}))),
        encoding="utf-8")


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


def build_paper_pages(papers, slugs, paper_explainers, project_refs, paper_stances=None, news_by_paper=None,
                      arg_ctx=None):
    """One self-contained overview page per paper: a ~3-minute read built
    from data the store already holds (tier 0), upgraded with the
    AI-authored structured explainer when one exists (tier 1)."""
    paper_questions = item_questions()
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

    by_author = papers_by_author(papers)
    order = {p["key"]: i for i, p in enumerate(key_first_order(papers))}
    paper_qs = {p["key"]: set(paper_questions.get(("paper", p["key"]), [])) & set(CLAIM_QUESTIONS)
                for p in papers}

    for p in papers:
        key = p.get("key")
        slug = slugs.get(key)
        if not slug:
            continue
        title = p.get("title") or key
        url = p.get("url") or ""
        vt, vt_label, vt_note = venue_type(p.get("source"), p.get("venue"))
        st_tier, st_label, st_basis = paper_standing(p)
        st_basis_line = (f"Placed by: {st_basis}. " if st_basis and st_tier in ("top", "leading", "series", "ranked")
                         else "")
        year = paper_year(p.get("date"))

        authors = []
        for a in (p.get("authors") or [])[:10]:
            name = a.get("name") or ""
            authors.append(author_link(name, root))
        more_authors = max(len(p.get("authors") or []) - 10, 0)
        author_line = ", ".join(authors) + (f" +{more_authors} more" if more_authors else "")
        if author_line:
            by_line = "By " + author_line
        else:  # lab and institute pages: the feed or page gave no names
            by_line = (f'By {esc(p.get("lab") or p.get("venue") or "the publisher")} '
                       f'<span class="muted">(author names not recorded here; see the original)</span>')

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
        # where this paper sits in the debate: the questions it bears on (its
        # scope screen) and, where an AI model coded it, which way its finding
        # points, each linking back to that question's "why they disagree"
        claim_html = ""
        qs = [q for q in paper_questions.get(("paper", p["key"]), []) if q in CLAIM_QUESTIONS]
        coded_st = ((paper_stances or {}).get(p["key"]) or {}).get("stances") or {}
        if qs:
            rows_ = []
            for q in qs:
                st = (coded_st.get(q) or {}).get("stance")
                side = FINDING_SIDES.get(st, "")
                rows_.append(f'<li><a href="{root}/debate/{q}/">{esc(CLAIM_QUESTIONS[q])}</a>'
                             + (f' <span class="muted">· {side} (<a href="{root}/debate/{q}/#why">why '
                                f'studies differ</a>)</span>' if side else "") + '</li>')
            # the arguments it makes, each linking to that argument on the question page
            arg_rows = []
            for q, items in main_arguments.paper_lines(p["key"], arg_ctx or {}, arguments_mod.ARGUMENTS):
                for a, name, quote in items:
                    arg_rows.append(f'<li><a href="{root}/debate/{q}/#arg-{a}">{esc(name)}</a>'
                                    f'<blockquote>“{esc(quote.strip())}”</blockquote></li>')
            args_ = (f'<p class="label">Arguments it makes {ai_chip(root)}</p>'
                     f'<ul class="paper-args">{"".join(arg_rows)}</ul>') if arg_rows else ""
            claim_html = (f'<div class="paper-debate"><p class="label">Where this sits in the debate</p>'
                          f'<ul>{"".join(rows_)}</ul>'
                          + ('<p class="small muted">Direction of the finding as read from the abstract by an '
                             f'AI model ({ai_chip(root)}).</p>' if any(coded_st.get(q) for q in qs) else "")
                          + args_ + '</div>')
        else:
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

        def mini(r):
            yr = paper_year(r.get("date"))
            return (f'<li><a href="../{slugs[r["key"]]}/">{esc(r.get("title") or "")}</a><br>'
                    f'<span class="small muted">{esc(_short_authors(r))} · {esc(paper_source(r))}'
                    f'{" · " + str(yr) if yr else ""}</span></li>')

        # more by these authors: published papers sharing an author name
        same_authors, seen = [], {key}
        for a in p.get("authors") or []:
            for r in by_author.get(ux.normalize_name(a.get("name") or ""), []):
                if r["key"] not in seen and r["key"] in slugs:
                    seen.add(r["key"])
                    same_authors.append(r)
        same_authors.sort(key=lambda r: order.get(r["key"], 1e9))
        by_html = (f'<h2>More by these authors</h2><ul class="latest" data-related="by_authors">'
                   f'{"".join(mini(r) for r in same_authors[:4])}</ul>') if same_authors else ""

        mine_q = paper_qs.get(key) or set()

        # reaches a different conclusion: on each question where this paper's
        # finding was coded, published papers coded the other way (the guide's
        # key purpose: why studies looking at the same thing disagree)
        other = {"supports": ("contradicts",), "contradicts": ("supports",),
                 "mixed": ("supports", "contradicts")}
        diff_rows = []
        for q in CLAIM_QUESTIONS:
            st = (coded_st.get(q) or {}).get("stance")
            if q not in mine_q or st not in other:
                continue
            opp = [r for r in papers if r["key"] not in seen and r["key"] in slugs
                   and (((paper_stances or {}).get(r["key"]) or {}).get("stances") or {}).get(q, {}).get("stance") in other[st]
                   and q in paper_qs.get(r["key"], set())]
            opp.sort(key=lambda r: order.get(r["key"], 1e9))
            for r in opp[:2]:
                seen.add(r["key"])
                rst = paper_stances[r["key"]]["stances"][q]["stance"]
                yr = paper_year(r.get("date"))
                diff_rows.append(
                    f'<li><a href="../{slugs[r["key"]]}/">{esc(r.get("title") or "")}</a><br>'
                    f'<span class="small muted">{esc(QUESTION_LABELS[q])}: {FINDING_SIDES[rst]} · '
                    f'{esc(_short_authors(r))}{" · " + str(yr) if yr else ""}</span></li>')
        diff_html = ""
        if diff_rows:
            diff_html = (f'<h2>Reaches a different conclusion</h2><p class="small muted">Papers on the same '
                         f'question whose finding points the other way, as read from the abstracts by an AI model '
                         f'({ai_chip(root)}). <a href="{root}/debate/{next(q for q in CLAIM_QUESTIONS if q in mine_q)}/#why">'
                         f'Why studies differ</a>.</p><ul class="latest" data-related="different_conclusion">'
                         f'{"".join(diff_rows[:4])}</ul>')

        # related: papers on the same debate questions (most shared first),
        # then the same theme, in the library's key-papers-first order
        related = [r for r in papers if r["key"] not in seen and r["key"] in slugs
                   and ((mine_q & paper_qs.get(r["key"], set()))
                        or (not mine_q and r.get("theme") == p.get("theme")))]
        related.sort(key=lambda r: (-len(mine_q & paper_qs.get(r["key"], set())),
                                    r.get("theme") != p.get("theme"), order.get(r["key"], 1e9)))
        rel_items = "".join(mini(r) for r in related[:4])
        q_links = " · ".join(f'<a href="{root}/research/?question={q}">{esc(QUESTION_LABELS[q])}</a>'
                             for q in CLAIM_QUESTIONS if q in mine_q)
        related_html = (f'<h2>Related papers</h2><p class="small muted">On the same debate '
                        f'question{"s" if len(mine_q) > 1 else ""}, key papers first; related by topic, '
                        f'not by method or conclusion.'
                        + (f' Browse all: {q_links}.' if q_links else '') + '</p>'
                        f'<ul class="latest" data-related="related_papers">{rel_items}</ul>') if rel_items else ""
        related_html = diff_html + by_html + related_html + news_list_html(
            (news_by_paper or {}).get(key), root, n=4, who="this paper by its title or link")

        summary_html = ""
        if p.get("summary"):
            summary_html = (f'<h2>Key takeaway {ai_chip(root)}</h2>'
                            f'<p>{esc(p["summary"])}</p>')
        # the reader's first stop: who wrote it and what it says, straight
        # under the title, before any of the guide's own material (Bob,
        # 2026-11-16: "I want to know the authors and read the abstract
        # excerpt, then I'll decide what to do next")
        abstract_html = ""
        if p.get("abstract"):
            abstract_label = 'Source excerpt' if p.get('source') in ('lab', 'manual') else 'Abstract'
            text = re.sub(r"^abstract[\s.:—-]+(?=[A-Z])", "", p["abstract"].strip(), flags=re.I)
            if p.get("source") == "lab" and len(text) >= 2000 and not text.endswith((".", "!", "?", "”", '"')):
                text += "…"  # collectors keep the first 2,000 characters of a lab page
            abstract_html = (f'<div class="paper-abstract" data-jumps-after><p class="label">{abstract_label}</p>'
                             f'<p class="lede">{esc(text)}</p></div>')

        flags = [x for x in ("Open access" if p.get("open_access") else "",
                             "Not peer reviewed" if vt == "lab-research" else "") if x]
        read_link = (f'<p class="actions" data-jumps-after><a class="ux-primary" href="{esc(url)}" data-no-preview '
                     f'target="_blank" rel="noopener">Read original source</a></p>' if url else "")

        # the venue links to its publisher's page (every item it has here)
        src = ITEM_SOURCE.get(("paper", key))
        venue_html = esc(p.get("venue") or (src[0] if src else ""))
        if src and venue_html:
            venue_html = f'<a href="{root}/sources/{src[1]}/" title="Everything from {esc(src[0])} in this guide">{venue_html}</a>'

        body = f"""
<p class="back"><a href="../../">Research</a></p>
<h1>{esc(title)}</h1>
<p class="paper-by">{by_line}</p>
<p class="sub">{' · '.join(x for x in (venue_html, esc(fmt_date(p.get('date'))), *flags) if x)}</p>
{abstract_html}
{read_link}
{summary_html}
{claim_html}
{explainer_html}
<h2>About this publication</h2>
<p class="lede"><strong>{esc(st_label)}.</strong> {esc(source_rank.TIER_NOTE[st_tier])}</p>
<p class="small muted">{esc(st_basis_line)}<a href="{root}/about/#source-ranking">How sources are ranked</a>.</p>
{facts_html}{cites_html}{timeline_html}{seed_html}
{refs_html}
{related_html}
{share_html("paper", "paper")}
<p class="small muted">Overview assembled automatically from collected metadata.
<a href="{root}/about/">How this site is built</a>.</p>
"""
        pd = OUT / "research" / "p" / slug
        pd.mkdir(parents=True, exist_ok=True)
        (pd / "index.html").write_text(
            page(f"{title} · AI Fault Line", "research", body, root=root),
            encoding="utf-8")


def build_news(articles, mentions=None):
    questions = item_questions()
    mentions = mentions or {}
    records = []
    for a in sorted(articles, key=lambda a: -(a.get("score") or 0)):
        records.append({"id": a["key"], "title": a.get("title") or "", "href": a.get("url") or "",
                        "source": source_name(a.get("show") or a.get("outlet")), "date": a.get("date") or "",
                        "sourceSlug": (ITEM_SOURCE.get(("news", a["key"])) or ("", ""))[1],
                        "mentions": [{"t": nm, "href": "../" + path} for nm, path in
                                     (mentions.get(a["key"]) or {}).get("people", [])][:4]
                                    + [{"t": "Paper: " + (PAPER_TITLE.get(k) or ""), "href": "../" + PAPER_HREF[k]}
                                       for k in (mentions.get(a["key"]) or {}).get("papers", [])][:2],
                        "questions": questions.get(("news", a["key"]), []), "summary": a.get("summary") or "",
                        "abstract": a.get("description") or "", "region": {"us":"US", "eu":"EU", "global":"Global"}.get(a.get("region"), "Global"),
                        "kind": "Podcast" if a.get("kind") == "podcast" else "Article"})
    d = OUT / "news"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(page("News · AI Fault Line", "news",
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


# Source categories for /sources/ and the RSS feeds, in display order. The
# sync sends each published record's source, category and debate questions
# to Convex (scripts/convex_sync.py), so the feeds (convex/feeds.ts) filter on
# exactly what these pages show.
SOURCE_CATEGORIES = {
    "labs": "AI labs",
    "research": "Journals and working papers",
    "news": "News outlets",
    "newsletters": "Newsletters",
    "podcasts": "Podcasts",
}
SOURCE_CATEGORY_NOTES = {
    "labs": "Research by AI labs and institutes, published on their own sites and not peer reviewed.",
    "research": "Academic journals, working-paper series such as NBER, and preprint servers such as arXiv.",
    "news": "Newspapers, magazines and news sites.",
    "newsletters": "Newsletters on AI and the economy that this guide follows, by economists, researchers and AI writers.",
    "podcasts": "Podcast shows and episodes with the researchers in this guide.",
}
QUESTION_LABELS = {"productivity": "Productivity", "jobs": "Jobs", "inequality": "Inequality",
                   "regulation": "Regulation", "pace": "Pace"}
REGION_LABELS = {"us": "US", "eu": "EU", "global": "Global"}


def source_slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or "source"


def news_source(a):
    return source_name(a.get("show") or a.get("outlet")) or "Outlet not recorded"


def is_newsletter_item(a):
    """A post from one of the newsletters the guide follows
    (news/scripts/collect.py: NEWSLETTER_FEEDS)."""
    return a.get("kind") != "podcast" and str(a.get("source_id") or "").startswith("rss:substack-")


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
               else "newsletters" if is_newsletter_item(a) else "news")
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


def source_items(papers, news, slugs):
    """Every published item as the /sources/ pages and the feed builder use it."""
    srcs, qs = item_sources(papers, news), item_questions()
    items = []
    for p in papers:
        name, sslug, cat = srcs[("paper", p.get("key"))]
        authors = [a.get("name", "") for a in (p.get("authors") or [])]
        slug = slugs.get(p.get("key"))
        items.append({
            "t": p.get("title") or "", "d": str(p.get("date") or ""),
            "u": f"../../research/p/{slug}/" if slug else (p.get("url") or ""),
            "k": "paper", "by": ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else ""),
            "src": name, "s": sslug, "c": cat, "q": qs.get(("paper", p.get("key")), []),
            "sum": p.get("summary") or "", "r": "", "tp": ""})
    for a in news:
        name, sslug, cat = srcs[("news", a.get("key"))]
        items.append({
            "t": a.get("title") or "", "d": str(a.get("date") or ""), "u": a.get("url") or "",
            "k": "podcast" if a.get("kind") == "podcast" else "news", "by": "",
            "src": name, "s": sslug, "c": cat, "q": qs.get(("news", a.get("key")), []),
            "sum": a.get("summary") or (a.get("description") or "")[:400],
            "r": a.get("region") or "global", "tp": a.get("topic") or ""})
    return items


def iso_day(d):
    """Sortable date: '2026-10-16', or the year/month of 'July 2026'."""
    m = re.match(r"\d{4}-\d{2}(-\d{2})?", d or "")
    if m:
        return m.group()
    y = re.search(r"\d{4}", d or "")
    mo = next((i for i, n in enumerate(MONTHS, 1) if n.casefold() in (d or "").casefold()), 0)
    return f"{y.group()}-{mo:02d}" if y else ""


def feed_url(**params):
    q = urllib.parse.urlencode({k: v for k, v in params.items() if v})
    return f"{BACKEND_URL}/rss" + (f"?{q}" if q else "")


SOURCES_CSS = """
<style>
.src-cats { display: flex; gap: 8px; flex-wrap: wrap; margin: 24px 0 8px; }
.src-note { font-size: 14px; color: var(--ink-2); margin: 0 0 16px; max-width: var(--measure); }
.src-row .t a { text-decoration: none; }
.src-row .t a:hover { text-decoration: underline; }
/* Mosaic of source tiles: columns filled shortest-first by the script below
   (masonry, no library); one column on phones. */
.src-mosaic { display: flex; gap: 16px; align-items: flex-start; }
.src-col { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 16px; }
.src-tile { border: 1px solid var(--grid); border-radius: var(--radius); padding: 16px;
  background: var(--surface-1); transition: border-color .15s; }
.src-tile:hover { border-color: var(--accent); }
.src-tile .kicker { font-size: 12px; color: var(--ink-2); margin: 0 0 4px; text-transform: uppercase;
  letter-spacing: .04em; }
.src-tile h3 { font-size: 16px; font-weight: 600; line-height: 1.35; margin: 0; }
.src-tile h3 a { text-decoration: none; }
.src-tile h3 a:hover { text-decoration: underline; }
.src-tile .meta { font-size: 14px; color: var(--ink-2); margin: 4px 0 0; }
.src-tile ul { list-style: none; margin: 12px 0 0; padding: 12px 0 0; border-top: 1px solid var(--grid); }
.src-tile li { font-size: 14px; line-height: 1.4; margin: 0 0 8px; }
.src-tile li:last-child { margin: 0; }
.src-tile li a { color: var(--ink-1); text-decoration-color: var(--grid); }
.src-tile li a:hover { color: var(--accent); text-decoration-color: currentColor; }
.src-tile .more { font-size: 14px; margin: 12px 0 0; }
.src-follow { font-size: 14px; margin: 8px 0 24px; }
.feed-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px 24px;
  margin: 24px 0; max-width: 720px; }
@media (max-width: 720px) { .feed-form { grid-template-columns: 1fr; } }
.feed-form label { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: var(--ink-2); }
.feed-form select { width: 100%; }
.feed-out { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; max-width: 720px; }
.feed-out input { flex: 1 1 320px; min-width: 0; font-size: 14px; }
.feed-list { margin: 0; padding: 0; list-style: none; max-width: 720px; }
.feed-list li { padding: 12px 0; border-bottom: 1px solid var(--grid); display: flex;
  gap: 16px; justify-content: space-between; flex-wrap: wrap; }
.feed-list li:first-child { border-top: 1px solid var(--grid); }
.feed-list .muted { font-size: 14px; }
</style>
"""


def build_sources(papers, news, slugs):
    """/sources/: every source by category, one page per source with its items,
    and (with the backend) the RSS feed builder at /sources/rss/."""
    d = OUT / "sources"
    d.mkdir(parents=True, exist_ok=True)
    items = source_items(papers, news, slugs)
    by_src = defaultdict(list)
    for it in items:
        by_src[it["s"]].append(it)
    for rows in by_src.values():
        rows.sort(key=lambda r: iso_day(r["d"]), reverse=True)

    def kinds_line(rows):
        n = defaultdict(int)
        for r in rows:
            n[r["k"]] += 1
        words = {"paper": ("paper", "papers"), "news": ("news item", "news items"),
                 "podcast": ("episode", "episodes")}
        return ", ".join(f"{n[k]} {words[k][n[k] != 1]}" for k in ("paper", "news", "podcast") if n[k])

    def links_note(rows):
        has_paper = any(r["k"] == "paper" for r in rows)
        has_other = any(r["k"] != "paper" for r in rows)
        return " ".join(x for x in (
            "Research links go to the paper's overview page." if has_paper else "",
            "News and podcast links go to the original." if has_other else "") if x)

    sources = []
    for s, rows in by_src.items():
        # the newest three items, linked from the index (one level up from a source page)
        latest = [{"t": r["t"], "u": r["u"].removeprefix("../") if r["u"].startswith("../../") else r["u"]}
                  for r in rows[:3]]
        sources.append({"s": s, "n": rows[0]["src"], "c": rows[0]["c"], "count": len(rows),
                        "kinds": kinds_line(rows), "last": iso_day(rows[0]["d"]), "l": latest})
    sources.sort(key=lambda r: (r["n"].endswith("not recorded"), -r["count"], r["n"].casefold()))
    cat_counts = {c: sum(1 for r in sources if r["c"] == c) for c in SOURCE_CATEGORIES}

    rss = bool(BACKEND_URL)
    buttons = [f'<button type="button" class="ux-filter" data-cat="" aria-pressed="true">'
               f'All sources {len(sources)}</button>']
    buttons += [f'<button type="button" class="ux-filter" data-cat="{c}" aria-pressed="false">'
                f'{esc(label)} {cat_counts[c]}</button>'
                for c, label in SOURCE_CATEGORIES.items() if cat_counts[c]]
    follow = ('<p class="src-follow">Follow any source, category or debate question in your '
              'feed reader: <a href="rss/">build an RSS feed</a>.</p>') if rss else ""
    body = f"""
<h1>Sources</h1>
<p class="sub">Every paper, news item and podcast episode on this site, grouped by who published
it. Open a source to see everything from it.</p>
{SOURCES_CSS}
<div class="src-cats" role="group" aria-label="Category">{"".join(buttons)}</div>
<p class="src-note" id="note"></p>
<div class="controls">
  <input type="search" id="q" placeholder="Find a source…" aria-label="Find a source">
</div>
<p class="count-line" id="count"></p>
<div id="list" class="src-mosaic"></div>
<nav class="pager" id="pager" aria-label="Pages of sources"></nav>
{follow}
<script id="data" type="application/json">{embed_json(sources)}</script>
<script>
{LIST_JS}
var DATA = JSON.parse(document.getElementById('data').textContent);
var CATS = {embed_json(SOURCE_CATEGORIES)}, NOTES = {embed_json(SOURCE_CATEGORY_NOTES)};
var PER = 24, page = urlPage(), filtered = DATA, cols = 0;
var $ = function (id) {{ return document.getElementById(id); }};
var btns = [].slice.call(document.querySelectorAll('.src-cats button'));
var cat = new URLSearchParams(location.search).get('cat') || '';
if (!CATS[cat]) cat = '';
function esc(s) {{ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }}
function apply() {{
  var t = $('q').value.trim().toLowerCase();
  btns.forEach(function (b) {{ b.setAttribute('aria-pressed', String(b.dataset.cat === cat)); }});
  $('note').textContent = cat ? NOTES[cat] : 'AI labs, journals and working-paper series, news outlets, newsletters and podcasts.';
  filtered = DATA.filter(function (r) {{
    return (!cat || r.c === cat) && (!t || r.n.toLowerCase().indexOf(t) !== -1);
  }});
  render();
}}
function render() {{
  var pages = Math.max(1, Math.ceil(filtered.length / PER));
  if (page > pages) page = pages;
  var tiles = filtered.slice((page - 1) * PER, page * PER).map(function (r) {{
    var el = document.createElement('article');
    el.className = 'src-tile';
    el.innerHTML = '<p class="kicker">' + esc(CATS[r.c]) + '</p>' +
      '<h3><a href="' + esc(r.s) + '/">' + esc(r.n) + '</a></h3>' +
      '<p class="meta">' + esc(r.kinds + (r.last ? ' · latest ' + fmtDate(r.last) : '')) + '</p>' +
      '<p class="more"><a href="' + esc(r.s) + '/">Browse ' + r.count + ' items</a></p>';
    return el;
  }});
  layout(tiles);
  var items = filtered.reduce(function (a, r) {{ return a + r.count; }}, 0);
  var from = (page - 1) * PER + 1, to = Math.min(page * PER, filtered.length);
  $('count').textContent = filtered.length
    ? filtered.length + ' source' + (filtered.length === 1 ? '' : 's') + ' · ' + items + ' item' + (items === 1 ? '' : 's') +
      (filtered.length > PER ? ' · showing ' + from + '–' + to : '')
    : 'No sources match.';
  $('pager').innerHTML = pagerHtml(filtered.length, page, PER);
}}
// masonry: each tile goes into the currently shortest column, so the tiles
// read roughly left to right and the columns end close together
function colCount() {{ var w = $('list').clientWidth; return w >= 880 ? 3 : w >= 560 ? 2 : 1; }}
var current = [];
function layout(tiles) {{
  var list = $('list');
  current = tiles;
  cols = colCount();
  list.innerHTML = '';
  var cs = [];
  for (var i = 0; i < cols; i++) {{ var c = document.createElement('div'); c.className = 'src-col'; list.appendChild(c); cs.push(c); }}
  tiles.forEach(function (t) {{
    var best = cs[0];
    cs.forEach(function (c) {{ if (c.offsetHeight < best.offsetHeight) best = c; }});
    best.appendChild(t);
  }});
}}
window.addEventListener('resize', function () {{ if (colCount() !== cols) layout(current); }});
btns.forEach(function (b) {{
  b.addEventListener('click', function () {{
    cat = b.dataset.cat; page = 1;
    var u = new URL(location.href);
    if (cat) u.searchParams.set('cat', cat); else u.searchParams.delete('cat');
    u.searchParams.delete('page'); history.replaceState(null, '', u);
    if (window.__track) window.__track('filtered_sources', {{category: cat || 'all'}});
    apply();
  }});
}});
$('q').addEventListener('input', function () {{ page = 1; setUrlPage(1); apply(); }});
bindPager($('pager'), $('count'), function (p) {{ page = p; render(); }});
apply();
</script>
"""
    (d / "index.html").write_text(
        page("Sources · AI Fault Line", "sources", body), encoding="utf-8")

    for src in sources:
        rows = by_src[src["s"]]
        sd = d / src["s"]
        sd.mkdir(parents=True, exist_ok=True)
        follow = (f'<p class="src-follow"><a href="{esc(feed_url(source=src["s"]))}">RSS feed for '
                  f'{esc(src["n"])}</a> · <a href="../rss/?source={esc(src["s"])}">narrow it down by '
                  f'question or type</a></p>') if rss else ""
        body = f"""
<p class="kicker"><a href="../">Sources</a> · <a href="../?cat={src["c"]}">{esc(SOURCE_CATEGORIES[src["c"]])}</a></p>
<h1>{esc(src["n"])}</h1>
<p class="sub">{esc(src["kinds"])} on this site{", newest first" if len(rows) > 1 else ""}.
{links_note(rows)} Summaries are {ai_chip("../..")}.</p>
{SOURCES_CSS}
{follow}
<p class="count-line" id="count"></p>
<div id="list"></div>
<nav class="pager" id="pager" aria-label="Pages of items"></nav>
<script id="data" type="application/json">{embed_json(rows)}</script>
<script>
{LIST_JS}
var DATA = JSON.parse(document.getElementById('data').textContent);
var QL = {embed_json(QUESTION_LABELS)}, KL = {{paper: 'Research', news: 'News', podcast: 'Podcast'}};
var PER = 25, page = urlPage();
var $ = function (id) {{ return document.getElementById(id); }};
function esc(s) {{ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }}
function render() {{
  var pages = Math.max(1, Math.ceil(DATA.length / PER));
  if (page > pages) page = pages;
  $('list').innerHTML = DATA.slice((page - 1) * PER, page * PER).map(function (r) {{
    var kicker = [KL[r.k]].concat(r.q.map(function (q) {{ return QL[q]; }})).join(' · ');
    return '<article class="paper">' +
      '<p class="kicker">' + esc(kicker) + '</p>' +
      '<h3 class="t">' + (r.u ? '<a href="' + esc(r.u) + '">' + esc(r.t) + '</a>' : esc(r.t)) + '</h3>' +
      '<p class="meta">' + esc([r.by, fmtDate(r.d)].filter(Boolean).join(' · ')) + '</p>' +
      (r.sum ? '<p class="desc">' + esc(r.sum) + '</p>' : '') + '</article>';
  }}).join('');
  var from = (page - 1) * PER + 1, to = Math.min(page * PER, DATA.length);
  $('count').textContent = DATA.length + ' item' + (DATA.length === 1 ? '' : 's') +
    (DATA.length > PER ? ' · showing ' + from + '–' + to : '');
  $('pager').innerHTML = pagerHtml(DATA.length, page, PER);
}}
bindPager($('pager'), $('count'), function (p) {{ page = p; render(); }});
render();
</script>
"""
        (sd / "index.html").write_text(
            page(f"{src['n']} · Sources · AI Fault Line", "sources", body, root="../.."),
            encoding="utf-8")

    # Keep incoming source URLs working when issue-specific publisher names merge.
    for paper in papers:
        raw = paper.get("venue") or ""
        if not re.match(r"(?i)^(nber working paper \d|oecd )", raw):
            continue
        old = source_slug(raw)
        target = source_slug(paper_source(paper))
        if old != target and old not in by_src and target in by_src:
            alias = d / old
            alias.mkdir(exist_ok=True)
            (alias / "index.html").write_text(
                f'<!doctype html><meta charset="utf-8"><title>Source moved</title>'
                f'<meta http-equiv="refresh" content="0;url=../{target}/">'
                f'<a href="../{target}/">Browse this publisher</a>', encoding="utf-8")

    if rss:
        build_feed_builder(items, sources)


def build_feed_builder(items, sources):
    """/sources/rss/: pick a question, type, category, source, region or topic
    and get a feed URL served by the Convex backend (convex/feeds.ts)."""
    d = OUT / "sources" / "rss"
    d.mkdir(parents=True, exist_ok=True)
    opt = lambda v, label: f'<option value="{esc(v)}">{esc(label)}</option>'
    q_opts = "".join(opt(k, v) for k, v in CLAIM_QUESTIONS.items())
    c_opts = "".join(opt(k, v) for k, v in SOURCE_CATEGORIES.items()
                     if any(s["c"] == k for s in sources))
    s_opts = "".join(
        f'<optgroup label="{esc(label)}">' + "".join(
            opt(s["s"], s["n"]) for s in sorted(sources, key=lambda s: s["n"].casefold()) if s["c"] == c)
        + "</optgroup>"
        for c, label in SOURCE_CATEGORIES.items() if any(s["c"] == c for s in sources))
    topics = sorted({it["tp"] for it in items if it["tp"]})
    t_opts = "".join(opt(t, t) for t in topics)
    r_opts = "".join(opt(k, v) for k, v in REGION_LABELS.items())
    # the counts behind "N items match right now": just the filterable fields
    slim = [{"k": it["k"], "s": it["s"], "c": it["c"], "q": it["q"], "r": it["r"], "tp": it["tp"]}
            for it in items]
    ready = [("Everything on the site", feed_url())]
    ready += [(f"{QUESTION_LABELS[k]}: {v}", feed_url(question=k)) for k, v in CLAIM_QUESTIONS.items()]
    ready += [(f"All {SOURCE_CATEGORIES[c][0].lower() + SOURCE_CATEGORIES[c][1:]}", feed_url(category=c))
              for c in SOURCE_CATEGORIES if any(s["c"] == c for s in sources)]
    ready_html = "".join(
        f'<li><span>{esc(label)}</span><a href="{esc(u)}">RSS feed</a></li>' for label, u in ready)
    body = f"""
<p class="kicker"><a href="../">Sources</a></p>
<h1>RSS feeds</h1>
<p class="sub">Follow new research, news and podcast episodes in your feed reader. Choose what you
want to follow, then copy the feed address into any RSS reader (Feedly, Inoreader, NetNewsWire,
Thunderbird, Outlook…). Each feed lists the 50 newest matching items and updates daily.</p>
{SOURCES_CSS}
<form class="feed-form" id="feed" onsubmit="return false">
  <label>Debate question<select id="question"><option value="">All five questions</option>{q_opts}</select></label>
  <label>Type<select id="type"><option value="">Research, news and podcasts</option>
    <option value="paper">Research</option><option value="news">News</option>
    <option value="podcast">Podcasts</option></select></label>
  <label>Category<select id="category"><option value="">All categories</option>{c_opts}</select></label>
  <label>Source<select id="source"><option value="">All sources</option>{s_opts}</select></label>
  <label>Region (news)<select id="region"><option value="">All regions</option>{r_opts}</select></label>
  <label>Topic (news)<select id="topic"><option value="">All topics</option>{t_opts}</select></label>
</form>
<p class="count-line" id="count"></p>
<div class="feed-out">
  <input type="text" id="url" readonly aria-label="Feed address">
  <button type="button" class="ux-filter" id="copy">Copy address</button>
  <a href="#" id="open">Open feed</a>
</div>
<h2 style="margin-top:48px">Ready-made feeds</h2>
<ul class="feed-list">{ready_html}</ul>
<p class="small muted" style="margin-top:24px">Every source page also has its own feed.
Summaries in the feeds are {ai_chip("../..")}. Feeds are served by the same backend as the
<a href="../../data/api/">API</a>.</p>
<script id="data" type="application/json">{embed_json(slim)}</script>
<script>
var DATA = JSON.parse(document.getElementById('data').textContent);
var BASE = {embed_json(BACKEND_URL + "/rss")};
var F = ['question', 'type', 'category', 'source', 'region', 'topic'];
var $ = function (id) {{ return document.getElementById(id); }};
var init = new URLSearchParams(location.search);
F.forEach(function (f) {{ var v = init.get(f); if (v && $(f).querySelector('option[value="' + CSS.escape(v) + '"]')) $(f).value = v; }});
function apply() {{
  var p = new URLSearchParams(), v = {{}};
  F.forEach(function (f) {{ v[f] = $(f).value; if (v[f]) p.set(f, v[f]); }});
  var url = BASE + (p.toString() ? '?' + p : '');
  $('url').value = url; $('open').href = url;
  var n = DATA.filter(function (r) {{
    return (!v.question || r.q.indexOf(v.question) !== -1) && (!v.type || r.k === v.type) &&
      (!v.category || r.c === v.category) && (!v.source || r.s === v.source) &&
      (!v.region || r.r === v.region) && (!v.topic || r.tp === v.topic);
  }}).length;
  $('count').textContent = n
    ? n + ' item' + (n === 1 ? '' : 's') + ' on the site match today' + (n > 50 ? '; the feed carries the 50 newest' : '') + '.'
    : 'Nothing on the site matches this combination yet; the feed will fill as new items arrive.';
  var u = new URL(location.href); u.search = p.toString(); history.replaceState(null, '', u);
}}
F.forEach(function (f) {{ $(f).addEventListener('input', apply); }});
$('copy').addEventListener('click', function () {{
  var done = function () {{ $('copy').textContent = 'Copied'; setTimeout(function () {{ $('copy').textContent = 'Copy address'; }}, 1500); }};
  if (navigator.clipboard) navigator.clipboard.writeText($('url').value).then(done, function () {{ $('url').select(); }});
  else {{ $('url').select(); document.execCommand('copy'); done(); }}
  if (window.__track) window.__track('copied_feed_url', {{url: $('url').value}});
}});
apply();
</script>
"""
    (d / "index.html").write_text(
        page("RSS feeds · Sources · AI Fault Line", "sources", body, root="../.."),
        encoding="utf-8")


# The downloads served by the Convex backend (convex/exports.ts, EXPORT_FILES):
# rebuilt there every day and after every sync, from the published records only.
EXPORTS = [
    ("papers.csv", "Annotated papers", "one row per paper, for spreadsheets"),
    ("papers.json", "Annotated papers", "full records with explainers"),
    ("authors.csv", "Researchers", "one row per researcher, a position per claim"),
    ("authors.json", "Researchers", "profiles with positions, evidence and sources"),
]

EXPORT_FIELDS = [
    ("Papers", "id · title · year · date · authors · institutions · venue · theme · doi · "
     "source_url (the paper itself) · page_url (its page here) · open_access · cited_by · "
     "lab_report (an AI lab's own research, not peer reviewed) · summary (AI-written) · "
     "question · approach · findings · limitations · method_type (the AI-written explainer, "
     "when there is one) · abstract"),
    ("Researchers", "id · name · role · bio (AI-written, documented facts only) · profile_url · "
     "links · sources · for each claim (productivity, jobs, inequality, regulation, pace) a "
     "position (agree, lean_agree, mixed, lean_disagree, disagree) and its confidence · "
     "positions_coded (n of 5) · updated. The JSON adds each position's rationale and the "
     "evidence it cites."),
]

DOWNLOAD_JS = r"""
(function () {
  var base = %s;
  function size(b) { return b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB'; }
  function day(iso) {
    var d = new Date(iso);
    return d.getUTCDate() + ' ' + ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][d.getUTCMonth()] + ' ' + d.getUTCFullYear();
  }
  fetch(base + '/export/').then(function (r) { return r.json(); }).then(function (m) {
    (m.files || []).forEach(function (f) {
      var row = document.querySelector('tr[data-file="' + f.file + '"]');
      if (!row) return;
      row.querySelector('.n').textContent = f.records.toLocaleString('en');
      row.querySelector('.sz').textContent = size(f.bytes);
      var u = document.getElementById('updated');
      if (u) u.textContent = 'Last rebuilt ' + day(f.generated_at) + '.';
    });
  }).catch(function () {});
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[data-export]');
    if (a && window.__track) __track('downloaded_export', {file: a.getAttribute('data-export')});
  });
})();
"""


def build_downloads():
    """/data/: CSV and JSON downloads of the annotated papers and researcher
    profiles. The files live in Convex, not in the site or the repo."""
    d = OUT / "data"
    d.mkdir(parents=True, exist_ok=True)
    # the coded evidence table stays: the question-page charts cite it
    shutil.copy(ROOT / "research" / "paper" / "evidence_table.csv", d / "evidence_table.csv")
    rows = "".join(
        f'<tr data-file="{f}"><td class="nowrap"><a href="{BACKEND_URL}/export/{f}" '
        f'data-export="{f}" download>{f}</a></td><td>{esc(what)}: {esc(desc)}</td>'
        f'<td class="nowrap n">—</td><td class="nowrap muted sz">—</td></tr>'
        for f, what, desc in EXPORTS)
    fields = "".join(f"<h3>{esc(t)}</h3><p class=\"small muted\">{esc(f)}</p>"
                     for t, f in EXPORT_FIELDS)
    # the AI economic indicators: written with the build (site/indicators.py)
    ind_files = indicators_page.write_downloads(d / "indicators")
    ind_html = ""
    if ind_files:
        size_txt = lambda b: (f"{b / 1024 / 1024:.1f} MB" if b >= 1024 * 1024
                              else f"{max(b // 1024, 1)} KB")
        ind_rows = "".join(
            f'<tr><td class="nowrap"><a href="indicators/{f}" data-export="indicators/{f}" download>{f}</a></td>'
            f'<td>{esc(what)}: {esc(desc)}</td><td class="nowrap n">{n:,}</td>'
            f'<td class="nowrap muted sz">{size_txt(size)}</td></tr>'
            for f, what, desc, n, size in ind_files)
        ind_html = f"""
<h2 id="indicators">AI economic indicators</h2>
<p>The data behind <a href="../indicators/">AI economic indicators</a> for the Netherlands,
the EU and the US: every observation with its source, the transformation test per indicator
and region, and the ILO exposure score per occupation. Rebuilt with the site every day.</p>
<div class="table-scroll"><table class="db">
<thead><tr><th>File</th><th>Contents</th><th>Records</th><th>Size</th></tr></thead>
<tbody>{ind_rows}</tbody></table></div>
<p class="small muted">Series ids read <code>geo.measure</code> (for example <code>NL.gdp_growth</code>,
<code>EU.lfs.OC4.Y15-24</code>, <code>NL.jobs.J.20-25</code>). Periods are <code>2025</code>,
<code>2025-Q3</code> or <code>2025-09</code>. Each source's own licence applies (Eurostat, CBS, ECB and
the European Commission allow reuse with attribution; Indeed's tracker is CC BY 4.0).
Stanford's US canary series are not repeated here: get them from
<a href="https://digitaleconomy.stanford.edu/project/indicators/canaries/">Stanford's downloads</a>.</p>"""
    body = f"""<h1>Data downloads</h1>
<p class="sub">Every paper and researcher profile published in this guide, with its
annotations, as CSV for spreadsheets and JSON for code. Rebuilt every day. Free to use,
no account or key.</p>
<div class="table-scroll"><table class="db">
<thead><tr><th>File</th><th>Contents</th><th>Records</th><th>Size</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p class="small muted" id="updated">Files are dated with the day they were built.</p>

{ind_html}

<h2>What is in the files</h2>
{fields}

<h2>Reusing the data</h2>
<p>Summaries, explainers and researcher bios are AI-written, and every record says so
(the <code>ai_written</code> column, or <code>labels</code> in the JSON). Researcher positions
are documented positions with cited evidence, not characterizations; when you count them, give
the denominator (“n of N coded researchers”). Keep the source links when you quote. Only
published records are included; the internal scores used to curate the collection are not.
How the guide is made is on the <a href="../about/">About</a> page.</p>
<p class="small">To query the same content live, one record at a time, use the
<a href="api/">API &amp; MCP server</a>.</p>
<script>{DOWNLOAD_JS % json.dumps(BACKEND_URL)}</script>"""
    (d / "index.html").write_text(
        page("Data downloads · AI Fault Line", "data/download", body), encoding="utf-8")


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
    """The downloads page (exports are built in Convex); without a backend
    there is no data page. Never publishes raw stores: they carry scores."""
    d = OUT / "data"
    d.mkdir(parents=True, exist_ok=True)
    for name in STALE_DATA_FILES:
        (d / name).write_text("", encoding="utf-8")
    if BACKEND_URL:
        build_downloads()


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
                "dashboard", "signatures")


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
        # profiles moved from people/ to authors/; the map lives on authors/ now
        url = re.sub(r"^people/", "authors/", url)
        url = re.sub(r"^network/?$", "authors/network/", url)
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


# Cross-links (2026-11-04, Bob: "link everything together"): every published
# paper's page and every item's source page, so a citation, a work on a
# profile or a publisher name leads to our own page first. Set in main().
PAPER_HREF = {}   # paper key -> "research/p/<slug>/" (published papers only)
PAPER_TITLE = {}  # paper key -> title (published papers only)
ITEM_SOURCE = {}  # ("paper" | "news", key) -> (source name, source slug, category)


def paper_link(p, root, title=None):
    """A paper's title linked to its page here when published, else to the
    original source, else plain text."""
    title = esc(title or p.get("title") or p.get("key") or "")
    if p.get("key") in PAPER_HREF:
        return f'<a href="{root}/{PAPER_HREF[p["key"]]}">{title}</a>'
    url = p.get("url") or ""
    return f'<a href="{esc(url)}">{title}</a>' if url else title


def source_link(kind, key, root):
    """The item's publisher linked to its /sources/<slug>/ page."""
    src = ITEM_SOURCE.get((kind, key))
    return f'<a href="{root}/sources/{src[1]}/">{esc(src[0])}</a>' if src else ""


AUTHOR_PAGE = {}  # normalised author name -> "authors/<id>/" (full profile or light page)
AUTHOR_NAME = {}  # normalised author name -> the name as printed


def author_href(name):
    return AUTHOR_PAGE.get(ux.normalize_name(name or ""), "")


def author_link(name, root):
    h = author_href(name)
    return f'<a href="{root}/{h}">{esc(name)}</a>' if h else esc(name)


def _match_text(s):
    """Lower-case, accent-free, punctuation-free text padded with spaces, so
    a name or title matches only on whole words."""
    return " " + re.sub(r"[^a-z0-9]+", " ", ux.normalize_name(s or "")) + " "


def plan_author_pages(papers, people, graph):
    """Give every author of a published paper a page (2026-11-04, Bob): their
    full profile when they have one, else a light page listing only what this
    guide holds. Fills AUTHOR_PAGE; returns {path: {name, node}} for the light
    pages to write."""
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
    profiled = {aid for aid in people if aid in nodes}
    by_name = {ux.normalize_name(n.get("name") or ""): n for n in nodes.values()}
    for aid in profiled:
        AUTHOR_PAGE[ux.normalize_name(nodes[aid].get("name") or "")] = f"authors/{aid}/"
        AUTHOR_NAME[ux.normalize_name(nodes[aid].get("name") or "")] = nodes[aid].get("name") or aid
    used = set(nodes) | {"network", "a"}
    light = {}
    for pp in papers:
        for a in pp.get("authors") or []:
            name = (a.get("name") or "").strip()
            n = ux.normalize_name(name)
            if not n or n in AUTHOR_PAGE or len(n) < 4:
                continue
            node = by_name.get(n)
            if node:  # on the map without a profile: the page takes the map id
                slug = node["id"]
            else:
                slug = base = re.sub(r"[^a-z0-9]+", "-", n).strip("-") or "author"
                i = 2
                while slug in used:
                    slug, i = f"{base}-{i}", i + 1
                used.add(slug)
            path = f"authors/{slug}/"
            AUTHOR_PAGE[n] = path
            AUTHOR_NAME[n] = name
            light[path] = {"name": name, "node": node}
    return light


def news_mentions(news, papers, graph):
    """Which published papers and researchers each published news item names:
    a researcher by full name (two words or more) in the title, description or
    summary, a podcast's matched guests, and a paper by its full title (five
    words or more) or its link. Pattern matching only, no AI coding."""
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
    names = {n: path for n, path in AUTHOR_PAGE.items() if len(n.split()) >= 2 and len(n) >= 8}
    name_pat = {n: _match_text(n) for n in names}
    titles = {}
    for pp in papers:
        t = _match_text(pp.get("title"))
        if len(t.split()) >= 5 and pp["key"] in PAPER_HREF:
            titles[t] = pp["key"]
    urls = {(pp.get("url") or "").rstrip("/"): pp["key"] for pp in papers
            if pp.get("url") and pp["key"] in PAPER_HREF}
    by_news, by_path, by_paper = {}, defaultdict(list), defaultdict(list)
    for a in news:
        text = _match_text(" ".join(str(a.get(k) or "") for k in ("title", "description", "summary")))
        people_, seen = [], set()
        for aid in a.get("people") or []:
            n = ux.normalize_name((nodes.get(aid) or {}).get("name") or "")
            if n in AUTHOR_PAGE and n not in seen:
                seen.add(n)
                people_.append(((nodes[aid].get("name") or aid), AUTHOR_PAGE[n]))
        for n, pat in name_pat.items():
            if n not in seen and pat in text:
                seen.add(n)
                people_.append((AUTHOR_NAME.get(n) or n.title(), names[n]))
        keys = [k for t, k in titles.items() if t in text]
        u = (a.get("url") or "").rstrip("/")
        if u in urls and urls[u] not in keys:
            keys.append(urls[u])
        if people_ or keys:
            by_news[a["key"]] = {"people": people_, "papers": keys}
        for _, path in people_:
            by_path[path].append(a)
        for k in keys:
            by_paper[k].append(a)
    return by_news, by_path, by_paper


def _rfc822(d):
    import email.utils
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", iso_day(str(d or "")) or "")
    if not m:
        return ""
    return email.utils.format_datetime(datetime(*map(int, m.groups()), tzinfo=timezone.utc))


def write_author_feed(dirpath, name, page_path, papers, articles):
    """feed.xml beside a researcher's page: their papers in this guide and the
    news that names them, newest first (2026-11-04: follow a person)."""
    site = _url_env("SITE_URL", "https://aifaultline.com")
    items = [(iso_day(str(pp.get("date") or "")), pp.get("title") or "",
              f"{site}/{PAPER_HREF[pp['key']]}", pp.get("summary") or "", "Paper")
             for pp in papers if pp.get("key") in PAPER_HREF]
    items += [(iso_day(str(a.get("date") or "")), a.get("title") or "", a.get("url") or "",
               a.get("summary") or "", "Podcast" if a.get("kind") == "podcast" else "News")
              for a in articles if a.get("url")]
    items.sort(key=lambda x: x[0], reverse=True)
    body = "".join(
        f"<item><title>{esc(f'{kind}: {t}')}</title><link>{esc(u)}</link><guid>{esc(u)}</guid>"
        + (f"<pubDate>{_rfc822(d)}</pubDate>" if _rfc822(d) else "")
        + (f"<description>{esc(desc)}</description>" if desc else "") + "</item>\n"
        for d, t, u, desc, kind in items[:50])
    (dirpath / "feed.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
        f"<title>{esc(name)} · AI Fault Line</title><link>{esc(site)}/{page_path}</link>"
        f"<description>New papers by {esc(name)} in the AI Fault Line guide, and news naming them.</description>\n"
        f"{body}</channel></rss>\n", encoding="utf-8")


def feed_head(html_text, name):
    """Advertise a researcher's feed.xml to feed readers."""
    return html_text.replace("</style>", "</style>\n<link rel=\"alternate\" type=\"application/rss+xml\" "
                             f'title="{esc(name)} · AI Fault Line" href="feed.xml">', 1)


def news_list_html(articles, root, n=5, heading="In the news", who=""):
    if not articles:
        return ""
    arts = sorted(articles, key=lambda a: iso_day(str(a.get("date") or "")), reverse=True)
    items = "".join(
        f'<li><a href="{esc(a.get("url") or "")}">{esc(a.get("title") or "")}</a><br>'
        f'<span class="muted small">{"Podcast · " if a.get("kind") == "podcast" else ""}'
        f'{source_link("news", a["key"], root) or esc(news_source(a))} · {esc(fmt_date(a.get("date")))}</span></li>'
        for a in arts[:n])
    return (f'<h2>{heading}</h2><p class="small muted">Published news stories and podcast episodes that name '
            f'{who} ({min(len(arts), n)} of {len(arts)} shown).</p><ul class="latest" data-related="in_the_news">{items}</ul>')


def papers_by_author(papers):
    """{normalised author name: [published papers]}, key papers first."""
    out = defaultdict(list)
    for pp in key_first_order(papers):
        for a in pp.get("authors") or []:
            n = ux.normalize_name(a.get("name") or "")
            if n and pp not in out[n]:
                out[n].append(pp)
    return out


def render_sources(sources, papers_by_key, heading="Sources", root="../.."):
    items = []
    for s in sources or []:
        if not isinstance(s, dict):
            continue
        if "paper_key" in s:
            p = papers_by_key.get(s["paper_key"])
            if p:
                items.append(f"<li>{paper_link(p, root)}</li>")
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


def build_project_refs(claim_notes, stance_latest, evidence_rows, graph):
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
    for row in evidence_rows:
        pk = (row.get("paper_key") or "").strip()
        if pk:
            entry = ("Coded in the living paper's evidence table", "paper/")
            if entry not in refs.setdefault(pk, []):
                refs[pk].append(entry)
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


def agents_about_html():
    if not BACKEND_URL:
        return ""
    return f"""
<h2 id="for-ai-agents-and-developers">For AI agents and developers</h2>
<p>Everything published here can be read programmatically, with the same
labels and sources as the pages: a read-only JSON API (<a href="{BACKEND_URL}/api/openapi.json">OpenAPI
description</a>; for example <code>{BACKEND_URL}/api/search?q=productivity</code>) and an MCP
server at <code>{BACKEND_URL}/mcp</code> that any MCP client (Claude, for one) can add by URL. No
key needed. Scores used to curate the collection are not exposed. Setup steps and the full tool
list are on <a href="../data/api/">API &amp; MCP</a>, CSV and JSON downloads on
<a href="../data/">Data</a>; a plain-text overview is at
<a href="../llms.txt">llms.txt</a>.</p>

<h2>Newsletter and privacy</h2>
<p>The weekly briefing is sent with <a href="https://resend.com">Resend</a>. We
store only your email address, its confirmation status and dates, use it for nothing but the
briefing, and never share or publish it. Every email has a one-click unsubscribe link, and
unsubscribing stops all mail at once.</p>
{signup_html("Subscribe")}
"""


def source_ranking_about_html():
    """/about/#source-ranking: the frozen source tiers and the public rankings
    behind them (research/scripts/source_rank.py)."""
    rows = "".join(f'<li><strong>{esc(label)}.</strong> {esc(note)}</li>' for _, label, note in source_rank.TIERS)
    return f"""<h2 id="source-ranking">How sources are ranked</h2>
<p>Every paper is labeled by where it appeared, so you can find the most thoroughly vetted
research first. The label describes the journal or series, not the paper or its authors: strong
work appears in working papers and preprints too, and a top journal is no guarantee a finding
holds. The research library lists papers from top sources first within the guide&rsquo;s key
papers, and its Source filter narrows to one kind.</p>
<ul>{rows}</ul>
<p class="small muted">The lists are those economics departments use for hiring and tenure:
the &ldquo;top five&rdquo; economics journals, the Tinbergen Institute&rsquo;s A list as printed in
<a href="https://www.dnb.nl/media/zq2fn52k/final_list.pdf">De Nederlandsche Bank&rsquo;s journal list</a>,
the RePEc/IDEAS aggregate rankings of <a href="https://ideas.repec.org/top/top.journals.all.html">economics
journals</a> (top 60 leading, top 300 ranked) and of
<a href="https://ideas.repec.org/top/top.wpseries.all.html">working-paper series</a> (top 150), and the
CORE A* computer-science conferences. Science and Nature count as top journals.</p>"""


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
<p>Papers are collected daily from OpenAlex (with a watch on the top economics,
management and science journals), arXiv, NBER, and the economic
reports and blog posts of AI labs and research institutes (such as Anthropic, OpenAI,
Google, Ai2 and Stanford HAI). Lab and institute items are not peer reviewed and are
labeled that way on every listing; news from geo-targeted news search and public RSS feeds. Each paper
and article is evaluated before it is published here, so the site shows a curated subset
of what is collected. Researcher positions are coded from the co-authorship network around
the letter's signatories. Every database is downloadable on the
<a href="../data/">data page</a>.</p>

{source_ranking_about_html()}

<h2>How the AI is used — and labeled</h2>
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

{agents_about_html()}
{analytics_about_html()}
<h2>Corrections</h2>
<p>If something about you or your work is wrong, please
<a href="https://github.com/bob-rietveld/wemustactnow/issues">open an issue</a> — corrections
are applied as new dated records, and the history stays auditable.</p>
"""
    (d / "index.html").write_text(
        page("About · AI Fault Line", "about/about", body), encoding="utf-8")


def claim_rows(root, claim_notes, stance_latest, graph, crux_notes=None):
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
        spread = ((crux_notes or {}).get(c) or {}).get("spread")
        if spread:  # why they split, from the question's crux note (site review, 2026-10-31)
            lead = spread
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


POSITION_LABELS = {
    "jobs": "Expect net job losses",
    "productivity": "Expect substantial gains",
    "inequality": "Expect wider gaps without policy action",
    "regulation": "Support action now",
    "pace": "Expect major change within a decade",
}


def question_overview(claim, finding, counts, total, studies, slugs):
    """Keep the text and the dot positions on the same scale as the three groups below."""
    rows = []
    coded = sum(counts)
    if coded:
        # The longest track represents the largest group, not the entire network.
        scale = max(counts)
        for label, count in zip((POSITION_LABELS[claim], "Mixed views", "Disagree with the claim"), counts):
            rows.append(f'<li><span>{esc(label)}</span>'
                        f'<span class="position-track" aria-hidden="true" style="--at:{count / scale:.3%}"></span>'
                        f'<strong>{count}</strong></li>')
        coverage = f'{coded} of {total} researchers' if total >= coded else f'{coded} researchers'
        if coded == 1 and total <= 1:
            coverage = 'One researcher'
        verb = "has" if coded == 1 else "have"
        positions = (f'<ul class="position-plot" role="list">{"".join(rows)}</ul>'
                     f'<p class="small muted">{coverage} {verb} a documented view. '
                     'This group is not a representative sample.</p>'
                     '<a href="#researchers">See who said what</a>')
    else:
        positions = '<p class="muted">No researcher positions documented yet.</p>'

    # Show the newest and oldest of the curated picks. Keep undated papers
    # available as fallbacks without treating them as the oldest study.
    ordered = sorted(studies, key=lambda p: paper_year(p.get("date")) or 0, reverse=True)
    dated = [p for p in ordered if paper_year(p.get("date"))]
    selected = [dated[0], dated[-1]] if len(dated) >= 2 else ordered[:2]
    links = []
    for paper in selected:
        title = paper["title"]
        short = re.split(r": |(?<=\?) ", title, maxsplit=1)[0]
        if len(short) < 12 or sum(p["title"].startswith(short) for p in studies) > 1:
            short = title
        year = paper_year(paper.get("date")) or ""
        links.append(f'<li><a href="../../research/p/{esc(slugs[paper["key"]])}/" '
                     f'aria-label="{esc(title)}" data-no-preview>{esc(short)}</a>'
                     f'<span class="muted">{year}</span></li>')
    key_studies = ('<section id="key-studies"><h2>Key studies</h2>'
                   f'<ul role="list">{"".join(links)}</ul></section>') if links else ""
    target = "#key-studies" if links else "#read"
    answer = (f'{finding}<a class="small muted" href="../../about/">AI-written</a>'
              if finding else '<p class="muted">No synthesis is available yet.</p>')
    return f"""
<div class="question-summary">
  <section class="question-answer"><h2>What studies find</h2>{answer}
    <a href="{target}">See the studies</a></section>
  <section><h2>Where researchers stand</h2>{positions}</section>
</div>
{key_studies}"""


def build_debate(claim_notes, stance_latest, graph, papers, papers_by_key, evidence_rows, slugs,
                 datapoints=None, paper_stances=None, essentials=None, crux_notes=None, assumptions=None,
                 arg_ctx=None, map_ctx=None):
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

        # The question page tells one story (2026-10-31, Bob: "less disjointed, more
        # guiding"; plan in the project's site-review/plan.md): the short answer, why
        # experts disagree, the headline numbers, who says what, what to read. The full
        # chart set and every position with its evidence get their own pages.
        why_html = ""
        if (crux_notes or {}).get(c):
            import cruxes as crux_mod
            ckeys = crux_mod.claim_keys(c, {p["key"] for p in papers}, assumptions["screens"],
                                        datapoints or {})
            why_html = disagree.section(c, crux_notes[c], ckeys, assumptions["coded"], paper_stances or {},
                                        datapoints or {}, {p["key"]: p for p in papers}, slugs, nodes,
                                        stance_latest, ai_chip("../.."))
        # the economists vs computer scientists table belongs with the people
        field_html = disagree.field_table(c, nodes, stance_latest) if why_html else ""
        if field_html:
            why_html = why_html.replace(field_html, "", 1)
        # the claim note's other parts sit inside the "why" section: the case made
        # for the claim first, then (without a crux note) where views differ, then
        # what is still open, then the note's sources
        summary = emd((note or {}).get("summary_md"), "../..")
        # Use the same short evidence lead as the homepage, preserving the full
        # claim note alongside its sources instead of repeating its tally here.
        spread = ((crux_notes or {}).get(c) or {}).get("spread")
        finding = f'<p>{esc(spread)}</p>' if spread else summary
        note_parts = [f'<div class="md">{summary}</div>'] if spread and summary else []
        if note:
            if note.get("agree_md"):
                note_parts.append(f'<h3 id="arguments">The case made for the claim</h3>'
                                  f'<div class="md">{emd(note["agree_md"], "../..")}</div>')
            if note.get("disagree_md") and not why_html:
                note_parts.append(f'<h3>Where views differ</h3>'
                                  f'<div class="md">{emd(note["disagree_md"], "../..")}</div>')
            if note.get("open_questions_md"):
                note_parts.append(f'<h3>Still open</h3>'
                                  f'<div class="md">{emd(note["open_questions_md"], "../..")}</div>')
            note_parts.append(render_sources(note.get("sources"), papers_by_key))
        note_html = "".join(note_parts)
        if why_html:
            why_html = why_html[:-len("</section>")] + f'<div class="ux-reading">{note_html}</div></section>'
        elif note_html:
            why_html = (f'<section id="why" class="vp-section"><h2>Why they disagree {ai_chip("../..")}</h2>'
                        f'<div class="ux-reading">{note_html}</div></section>')

        # the main arguments, in plain words, before the assumptions behind them
        args_html = main_arguments.section(
            c, arguments_mod.ARGUMENTS.get(c), (arg_ctx or {}).get(c) or {},
            key_first_order(papers) if (arg_ctx or {}).get(c) else [],
            lambda p: f'../../research/p/{slugs[p["key"]]}/', ai_chip("../.."))

        # the map of the research: a way in by topic (UMAP layout, AI-written area names)
        map_pts = (map_ctx or {}).get(c) or []
        map_html = research_map.section(
            c, map_pts, paper_map_mod.match(c, map_pts, (map_ctx or {}).get("_labels")) if map_pts else {},
            {p["key"]: p for p in papers if p["key"] in slugs},
            lambda p: f'../../research/p/{slugs[p["key"]]}/', (arg_ctx or {}).get(c) or {},
            arguments_mod.ARGUMENTS.get(c),
            sum(1 for p in papers if c in (((assumptions or {}).get("screens") or {}).get(p["key"]) or {}).get("questions", [])),
            ai_chip("../.."))

        vp_css, vp_head, vp_sides = viewpoints.section(
            c, datapoints or {}, papers, paper_stances or {}, "../..", slugs, stance_bar, fmt_date,
            ai_chip("../.."), headline=True, limit=3)
        if why_html:
            vp_css += disagree.CSS
        if args_html:
            vp_css += main_arguments.CSS
        if map_html:
            vp_css += research_map.CSS

        # who stands where, grouped by side (leaning positions with their side), firm first
        sides = [("Agree", ["agree", "lean_agree"]), ("It's complicated", ["mixed"]),
                 ("Disagree", ["disagree", "lean_disagree"])]

        def side_members(keys):
            return [(st, aid, r) for st in keys
                    for aid, r in sorted(groups[st], key=lambda x: (nodes.get(x[0]) or {}).get("name") or x[0])]

        def name_link(aid, root):
            name = (nodes.get(aid) or {}).get("name") or aid
            return (f'<a href="{root}/authors/{aid}/">{esc(name)}</a>'
                    if (OUT / "authors" / aid).exists() else esc(name))

        who_full, who_cols, counts = [], [], []
        for side, keys in sides:
            members = side_members(keys)
            counts.append(len(members))
            if not members:
                continue
            rows_, lis = [], []
            for st, aid, r in members:
                node = nodes.get(aid) or {}
                ev = render_sources(r.get("evidence"), papers_by_key, heading="Evidence",
                                    root="../../..")
                rows_.append(
                    f'<div class="paper"><p class="t">{name_link(aid, "../../..")} '
                    f'<span class="stance-badge {st}">{STANCE_LABELS[st]}</span></p>'
                    f'<p class="meta">{esc(node.get("inst") or "")}</p>'
                    f'<p class="desc">{esc(r.get("rationale") or "")}</p>{ev}</div>')
                lean = ' <span class="muted">(leans)</span>' if st.startswith("lean_") else ""
                lis.append(f'<li>{name_link(aid, "../..")}{lean}<span>{esc(node.get("inst") or "")}</span></li>')
            who_full.append(f'<h3>{side} <span class="muted">({len(members)})</span></h3>{"".join(rows_)}')
            who_cols.append(f'<div><h3>{side} <span class="muted">({len(members)})</span></h3>'
                            f'<ul>{"".join(lis)}</ul></div>')
        claim_note = (f'<p class="sub">Claim assessed: <em>“{esc(claim_texts[c])}”</em></p>'
                      if claim_texts.get(c) else '')
        who_note = (claim_note + f'<p class="small muted">Documented positions only, coded with cited evidence by an AI agent:'
                    f' {coded} of {n_nodes} mapped researchers so far. Everyone else is <em>unknown</em>: no'
                    f' reviewed evidence, which is neither agreement nor neutrality.</p>'
                    f'{stance_bar({s: len(v) for s, v in groups.items()}, n_nodes)}')
        if who_cols:
            who_html = (claim_note + '<p class="small muted">Positions are AI-classified from cited sources. '
                        'Researchers who lean one way are grouped with that side.</p>'
                        f'<div class="vp-sides who-cols">{"".join(who_cols)}</div>'
                        + field_html +
                        f'<p class="vp-more"><a href="people/">Each position with the researcher’s reasoning '
                        f'and cited evidence</a></p>')
        else:
            who_html = '<p class="muted">No positions coded for this claim yet.</p>'

        starters = []
        published_by_key = {p["key"]: p for p in papers}
        for ref in (note or {}).get("sources") or []:
            key = ref.get("paper_key")
            paper = published_by_key.get(key)
            if not paper and ref.get("url"):
                paper = next((p for p in papers if p.get("url") == ref["url"]), None)
            if paper and paper.get("title") and slugs.get(paper["key"]) and paper["key"] not in {p["key"] for p in starters}:
                starters.append(paper)
        starting = ''.join(f'<li><a href="../../research/p/{slugs[p["key"]]}/" data-no-preview>{esc(p.get("title") or "")}</a>'
                           f'<p class="small muted">Cited in this overview · {esc(paper_source(p))} · {esc(fmt_date(p.get("date")))}</p></li>' for p in starters[:3])
        reading = ('<section class="question-reading"><h2>Start with the cited research</h2><ul class="latest">' + starting + '</ul></section>') if starting else ''
        studies = starters[:3]
        if (essentials or {}).get(c):
            reading, picks = essentials[c]
            studies = picks or studies
        reading = re.sub(r"<h2>(.*?)</h2>", r"<h3>\1</h3>", reading, count=1)  # a part of "What to read"
        lib_links = (f'<p class="actions"><a class="ux-primary" href="../../research/?question={c}">All research on '
                     f'this question</a><a href="../../news/?question={c}">News on this question</a></p>')
        overview = question_overview(c, finding, counts, n_nodes, studies, slugs)
        jumps = ''.join(f'<a href="#{i}">{t}</a>' for i, t, on in (
            ("key-studies", "Key studies", studies),
            ("main-arguments", "The main arguments", args_html), ("research-map", "Map of the research", map_html),
            ("why", "Why they disagree", why_html), ("viewpoints", "The numbers", True),
            ("researchers", "Who says what", True), ("read", "What to read", True)) if on)
        if BACKEND_URL:
            jumps += '<a href="#ask" hidden>Ask a question</a>'
        body = f"""
<p class="back question-back"><a href="../../index.html#h-questions">All five questions</a></p>
<h1>{esc(CLAIM_QUESTIONS[c])}</h1>
<style>{vp_css}{QUESTION_CSS}</style>
{overview}
<nav class="ux-jumps" aria-label="Debate sections">{jumps}</nav>
{args_html}
{map_html}
{why_html}
<section id="viewpoints" class="vp-section"><h2>The numbers</h2>{vp_head}</section>
<section id="researchers" class="vp-section"><h2>Who says what</h2>{who_html}</section>
<section id="read" class="vp-section"><h2>What to read</h2>
{reading}
{('<h3>Where the papers point</h3>' + vp_sides) if vp_sides else ''}
{lib_links}
</section>
{ask_html("../..", c)}
{share_html("question", "question")}
"""
        (cd / "index.html").write_text(
            page(f"{CLAIM_QUESTIONS[c]} · AI Fault Line", f"debate/{c}", body, root="../.."),
            encoding="utf-8")

        # /debate/<q>/numbers/: every chart and the source-number table
        n_css, n_charts, _ = viewpoints.section(
            c, datapoints or {}, papers, paper_stances or {}, "../../..", slugs, stance_bar, fmt_date,
            ai_chip("../../.."))
        (cd / "numbers").mkdir(exist_ok=True)
        (cd / "numbers" / "index.html").write_text(page(
            f"The numbers · {CLAIM_QUESTIONS[c]} · AI Fault Line", f"debate/{c}", f"""
<p class="back"><a href="../">{esc(CLAIM_QUESTIONS[c])}</a></p>
<h1>The numbers</h1>
<p class="sub">What the published studies estimate on “{esc(CLAIM_QUESTIONS[c])}”</p>
<style>{n_css}</style>
<section class="vp-section">{n_charts}</section>
<p class="vp-more"><a href="../#why">Why the estimates differ</a></p>""", root="../../.."), encoding="utf-8")

        # /debate/<q>/people/: every documented position with its evidence
        (cd / "people").mkdir(exist_ok=True)
        (cd / "people" / "index.html").write_text(page(
            f"Who says what · {CLAIM_QUESTIONS[c]} · AI Fault Line", f"debate/{c}", f"""
<p class="back"><a href="../">{esc(CLAIM_QUESTIONS[c])}</a></p>
<h1>Who says what</h1>
<p class="sub">Researchers’ documented positions on “{esc(CLAIM_QUESTIONS[c])}”</p>
{who_note}
{"".join(who_full) or '<p class="muted">No positions coded for this claim yet.</p>'}
<p class="vp-more"><a href="../#why">Why they disagree</a></p>""", root="../../.."), encoding="utf-8")


FINDING_SIDES = {"supports": "its finding supports the claim", "mixed": "its finding: it depends",
                 "contradicts": "its finding goes against the claim"}

QUESTION_CSS = """
.vp-more { margin: 16px 0 0; }
.who-cols ul { list-style: none; padding: 0; margin: 8px 0 0; }
.who-cols li { padding: 6px 0; border-top: 1px solid var(--grid); }
.who-cols li span:last-child { display: block; font-size: 12px; color: var(--ink-2); }
#read .question-reading { border: 0; margin: 0; padding: 0; }
"""


NETWORK_CSS = """
.net-root { position: relative; }
.net-root [hidden] { display: none !important; }
/* One view: options on the side, the map front and centre, wider than the text column. */
main > h1:first-child { margin: 24px 0 8px; }
main > .au-tabs { margin-bottom: 16px; }
.net-shell { display: grid; grid-template-columns: 232px minmax(0, 1fr); gap: 24px;
  height: min(760px, max(520px, calc(100vh - 210px))); }
.net-shell .net-card { width: 280px; }
.net-more a { display: block; margin: 2px 0; }
.net-panel { overflow-y: auto; min-height: 0; padding-right: 8px; font-size: 14px; }
.net-intro { margin: 0 0 16px; color: var(--ink-2); }
.net-group { padding: 12px 0; border-top: 1px solid var(--grid); }
.net-group:first-of-type { border-top: 0; padding-top: 0; }
.net-group input[type=search], .net-group select { width: 100%; min-width: 0; }
.net-group .chk { display: flex; gap: 8px; align-items: flex-start; margin: 4px 0;
  cursor: pointer; color: var(--ink-1); }
.net-group .chk input { accent-color: var(--accent); width: 16px; height: 16px; margin: 3px 0 0;
  flex: none; }
.net-colorby { display: flex; flex-direction: column; gap: 2px; color: var(--ink-1); }
.net-colorby label { display: inline-flex; gap: 8px; align-items: center; cursor: pointer;
  min-height: 32px; }
.net-colorby input { accent-color: var(--accent); width: 16px; height: 16px; margin: 0; }
.net-claimtext { font-size: 14px; color: var(--ink-2); margin: 8px 0 0; }
.net-claimtext .known { color: var(--ink-3); }
.net-blend p { margin: 0; color: var(--ink-2); }
.net-big { display: block; font-size: 32px; font-weight: 300; line-height: 1.2; color: var(--ink-1); }
.net-stories { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(240px, 100%), 1fr));
  gap: 16px; margin: 24px 0; }
.net-story { display: flex; flex-direction: column; gap: 8px; text-align: left; font: inherit;
  cursor: pointer; background: var(--surface-1); border: 1px solid var(--border);
  border-radius: var(--radius); padding: 16px; color: var(--ink-1); }
.net-story:hover { border-color: var(--accent); }
.net-story:hover .t { color: var(--accent); }
.net-story .t { font-weight: 600; font-size: 16px; line-height: 1.15; }
.net-story .d { font-size: 14px; color: var(--ink-2); }
.net-legend { display: flex; flex-direction: column; gap: 2px; font-size: 14px;
  line-height: 1.5; color: var(--ink-2); }
.net-legend .it { display: inline-flex; align-items: center; gap: 8px; }
.net-legend .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; flex: none; }
.net-legend .line { width: 20px; height: 0; border-top: 2px solid; display: inline-block; flex: none; }
#legend-cluster { flex-direction: row; flex-wrap: wrap; gap: 6px; }
.net-viewport { position: relative; min-height: 0; }
.net-stage { position: relative; background: var(--surface-1); border: 1px solid var(--border);
  border-radius: var(--radius); overflow: hidden; height: 100%; }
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
@media (max-width: 900px) {
  .net-shell { grid-template-columns: 1fr; height: auto; }
  .net-viewport { order: -1; }
  .net-stage { height: min(64vh, 520px); }
  .net-panel { overflow: visible; padding-right: 0; }
}
@media (max-width: 720px) {
  .net-card { position: static; width: auto; max-height: 280px; margin-top: 8px; display: none; }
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
  background: transparent; border: 1px solid var(--border); border-radius: var(--pill);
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
.net-root { --fecon: var(--cl1); --fcs: var(--cl2); }
.net-pairs { font-size: 14px; padding-left: 24px; margin: 8px 0; }
.net-pairs li { margin: 4px 0; }
.net-clusters td .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block;
  vertical-align: -1px; }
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

var claim = 'productivity', sigOnly = false, showIso = false, colorBy = 'stance', crossOnly = false;
var FIELD = {economics: 'Economist', computer_science: 'Computer scientist',
  other: 'Other field', unknown: 'Field not known'};
/* a co-author pair that crosses fields: one economist, one computer scientist */
function isCross(l) {
  var a = l.na.field, b = l.nb.field;
  return (a === 'economics' && b === 'computer_science') ||
         (a === 'computer_science' && b === 'economics');
}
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
  var onCross = {};
  if (crossOnly) G.links.forEach(function (l) {
    if (isCross(l)) { onCross[l.a] = 1; onCross[l.b] = 1; }
  });
  vis = G.nodes.filter(function (n) {
    if (sigOnly && !n.sig) return false;
    if (crossOnly) return !!onCross[n.id];
    if (!showIso && !degree[n.id]) return false;
    return true;
  });
  var inVis = {};
  vis.forEach(function (n) { inVis[n.id] = true; });
  visLinks = G.links.filter(function (l) {
    return inVis[l.a] && inVis[l.b] && (!crossOnly || isCross(l)); });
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
    fecon: cs.getPropertyValue('--fecon').trim(),
    fcs: cs.getPropertyValue('--fcs').trim(),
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
function fieldColor(n) {
  return n.field === 'economics' ? colors.fecon
       : n.field === 'computer_science' ? colors.fcs : colors.unknown;
}
function nodeFill(n) {
  if (colorBy === 'cluster') return clusterColor(n);
  if (colorBy === 'field') return fieldColor(n);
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
    var p = colorBy === 'stance' ? polarity(l) : 0;
    var cross = colorBy === 'field' && isCross(l);
    var same = colorBy === 'cluster' && l.na.cluster && l.na.cluster === l.nb.cluster &&
               l.na.cluster <= 8;
    var touch = selected && (l.a === selected.id || l.b === selected.id);
    ctx.globalAlpha = onPath ? 1 : selected ? (touch ? 0.9 : 0.06)
                    : matchSet ? 0.05 : cross ? 0.7 : (p === 0 && !same ? 0.16 : 0.45);
    ctx.strokeStyle = onPath || cross ? colors.ink1 : same ? clusterColor(l.na)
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
      if (colorBy === 'field' && n.field !== 'economics' && n.field !== 'computer_science')
        ctx.globalAlpha *= 0.55;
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
    '<div class="m">' + (colorBy === 'field' ? esc(FIELD[n.field] || FIELD.unknown)
      : colorBy === 'cluster'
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
    if (!s || s.stance === 'unknown') return '';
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
    (n.field && n.field !== 'unknown' ? ' · ' + esc(FIELD[n.field]) : '') +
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
    if (crossOnly) { crossOnly = false; $('crossonly').checked = false; }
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
  $('legend-field').hidden = mode !== 'field';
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
  if (sigOnly || crossOnly) { sigOnly = crossOnly = false; $('sigonly').checked = false;
    $('crossonly').checked = false; refreshVisible(); updateClaim(); }
  select(null); fitTo(ids); highlight(ids);
  $('stage').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}
$('pgo').addEventListener('click', runPath);
$('pclear').addEventListener('click', function () {
  pathEdges = null; $('pathout').innerHTML = ''; highlight(null);
});
function setCross(on) {
  crossOnly = on; $('crossonly').checked = on;
  if (window.__track) __track('filtered_map_cross_field', {active: on});
  if (on && colorBy !== 'field') setColorBy('field');
  pathEdges = null; $('pathout').innerHTML = ''; highlight(null); select(null);
  refreshVisible(); userAdjusted = false; alpha = Math.max(alpha, 0.4);
  kick(); updateClaim();
}
$('crossonly').addEventListener('input', function () { setCross(this.checked); });
document.querySelectorAll('[data-cross]').forEach(function (el) {
  el.addEventListener('click', function (e) {
    e.preventDefault(); if (!crossOnly) setCross(true);
    $('stage').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  });
});
function focusFromHash() {
  if (location.hash === '#cross') { if (!crossOnly) setCross(true); return; }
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

AUTHORS_CSS = """
.au-search { margin: 18px 0 8px; }
.au-search input[type=search] { font-size: 16px; height: 48px; flex: 1 1 320px; }
.au-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(260px, 100%), 1fr));
  gap: 12px; margin: 8px 0 16px; }
.au-card { display: grid; gap: 4px; align-content: start; background: var(--surface-1);
  border: 1px solid var(--border); border-radius: var(--radius); padding: 16px;
  color: var(--ink-1); text-decoration: none; }
.au-card:hover { border-color: var(--accent); }
.au-card:hover .n { color: var(--accent); }
.au-card[hidden] { display: none; }
.au-card .n { font-weight: 600; font-size: 16px; }
.au-card .r { font-size: 14px; color: var(--ink-2); }
.au-card .b { font-size: 14px; color: var(--ink-2); margin-top: 4px; }
.au-tabs { display: flex; gap: 24px; border-bottom: 1px solid var(--grid); margin: 0 0 24px; }
.au-tabs a { display: flex; align-items: center; height: 44px; font-size: 16px; color: var(--ink-2);
  text-decoration: none; }
.au-tabs a.on { color: var(--accent); box-shadow: inset 0 -2px 0 var(--accent); }
.au-tabs a:hover { color: var(--accent); }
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


def build_authors(people, graph, stance_latest, papers, papers_by_key, news=(), blend=None,
                  news_by_path=None):
    """The authors section: a searchable directory of every researcher on the
    co-authorship map, the network map itself, and one profile page per
    profiled researcher at authors/<id>/."""
    d = OUT / "authors"
    d.mkdir(parents=True, exist_ok=True)
    heard_on = defaultdict(list)  # author_id -> published podcast episodes naming them
    for a in news:
        if a.get("kind") == "podcast":
            for aid in a.get("people") or []:
                heard_on[aid].append(a)
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
    netstats = (graph or {}).get("netstats") or {}
    by_author = papers_by_author(papers)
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
                    f'<p class="desc">{why}</p>{ev}'
                    f'<p class="small"><a href="../../debate/{c}/#why">Why researchers disagree on this</a> · '
                    f'<a href="../../debate/{c}/people/">Who else says what</a></p></div>')
            # Nothing documented: leave the claim open, show nothing (Bob, 2026-11-03).

        works, listed = [], set()
        for w in p.get("notable_works") or []:
            wp = papers_by_key.get(w["paper_key"]) if "paper_key" in w else None
            if wp or w.get("title"):
                works.append(f"<li>{paper_link(wp or w, '../..')}</li>")
                listed.add((wp or {}).get("key"))
        works_html = f'<h2>Selected work</h2><ul class="latest">{"".join(works)}</ul>' if works else ""
        # every published paper in this guide they wrote, matched by author
        # name (seed_authors only covered letter signatories)
        mine = [pp for pp in by_author.get(ux.normalize_name(p.get("name") or ""), [])
                if pp["key"] not in listed]
        guide_html = ""
        if mine:
            items = "".join(
                f'<li>{paper_link(pp, "../..")}<br><span class="muted small">'
                f'{source_link("paper", pp["key"], "../..") or esc(paper_source(pp))}'
                f'{" · " + str(paper_year(pp.get("date"))) if paper_year(pp.get("date")) else ""}</span></li>'
                for pp in mine[:6])
            more = (f'<p class="small"><a href="../../research/?q={urllib.parse.quote(p.get("name") or "")}">'
                    f'All {len(mine)} of their papers in the library</a></p>' if len(mine) > 6 else "")
            count = (f'<p class="small muted">6 of {len(mine)}, key papers first.</p>'
                     if len(mine) > 6 else "")
            guide_html = (f'<h2>Their papers in this guide</h2>{count}'
                          f'<ul class="latest" data-related="their_papers">{items}</ul>{more}')

        meta = []
        if node.get("works"):
            meta.append(f'{node["works"]} works in the co-authorship map')
        if node.get("cites"):
            meta.append(f'{node["cites"]:,} citations across them')
        meta_html = f'<p class="small muted">{" · ".join(meta)}</p>' if meta else ""

        net_html = _in_the_network(node, nodes, netstats, aid, p.get("name") or aid)
        co = sorted(coauthors.get(aid, []), key=lambda x: (-x[0], (nodes[x[1]].get("name") or "")))
        co_items = []
        for w, oid in co[:12]:
            oname = esc(nodes[oid].get("name") or oid)
            href = (f"../{oid}/" if oid in profiled_ids or author_href(nodes[oid].get("name")) == f"authors/{oid}/"
                    else f"../network/#map={oid}")
            co_items.append(f'<a href="{href}">{oname}</a> <span class="muted">({w})</span>')
        co_html = ""
        if co_items:
            co_html = (f'<h2>Writes with</h2><p class="small">{", ".join(co_items)}</p>'
                       f'<p class="small muted">Co-authors on the map, by papers written together '
                       f'({len(co_items)} of {len(co)} shown).</p>')

        named = list({a["key"]: a for a in heard_on.get(aid, []) + list(
            (news_by_path or {}).get(f"authors/{aid}/", []))}.values())
        heard_html = news_list_html(named, "../..", who=esc(p.get("name") or aid))
        follow_html = (f'<p class="small">Follow {esc(p.get("name") or aid)}: <a href="feed.xml">RSS feed</a> '
                       f'of their new papers in this guide and news that names them.</p>')
        write_author_feed(pd, p.get("name") or aid, f"authors/{aid}/", mine + [
            pp for pp in by_author.get(ux.normalize_name(p.get("name") or ""), []) if pp not in mine], named)

        body = f"""
<p class="back"><a href="../">Researchers</a></p>
<h1>{esc(p.get("name") or aid)}</h1>
<p class="sub">{esc(p.get("role_line") or node.get("inst") or "")}{"<br>" + esc(" · ".join(facts)) if facts else ""}</p>
{links_html}
<div class="md">{emd(p.get("bio_md"), "../..")}</div>
<p class="small muted">{ai_chip("../..")} Documented facts only, from the sources below.</p>
{meta_html}
{render_sources(p.get("sources"), papers_by_key)}
{net_html}
{("<h2>Documented positions</h2>" + "".join(stances_html)) if stances_html else ""}
{works_html}
{guide_html}
{co_html}
{heard_html}
{follow_html}
<p><span class="small muted">Something wrong? <a
href="https://github.com/bob-rietveld/wemustactnow/issues">Request a correction</a>.</span></p>
"""
        (pd / "index.html").write_text(feed_head(
            page(f'{p.get("name") or aid} · AI Fault Line', "authors", body, root="../.."),
            p.get("name") or aid), encoding="utf-8")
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
    # documented positions first (most first), then profiled, then A to Z
    order = sorted(nodes.values(), key=lambda n: (-n_coded(n["id"]), n["id"] not in profiled_ids,
                                                  (n.get("name") or "").lower()))
    cards = []
    for n in order:
        aid = n["id"]
        p = people_by_id.get(aid)
        role = (p or {}).get("role_line") or n.get("inst") or ""
        bits = []
        qs_on = [QUESTION_LABELS[c] for c in CLAIMS_ORDER
                 if (stance_latest.get((aid, c)) or {}).get("stance") in STANCE_ORDER]
        if qs_on:
            bits.append("Positions on " + ", ".join(qs_on))
        else:
            bits.append("Profile" if p else "On the map")
        if n.get("sig"):
            bits.append("Signatory")
        if n.get("country") and n.get("country") != "Unknown":
            bits.append(esc(n["country"]))
        search = " ".join(filter(None, [
            n.get("name"), n.get("inst"), role, n.get("sector"), n.get("country"),
            _plain((p or {}).get("bio_md")), "signatory" if n.get("sig") else ""]))
        href = f"{aid}/" if p or author_href(n.get("name")) == f"authors/{aid}/" else f"network/#map={aid}"
        cards.append(
            f'<a class="au-card" href="{href}" data-id="{esc(aid)}" data-p="{1 if p else 0}" '
            f'data-g="{1 if n.get("sig") else 0}" data-questions="{esc(" ".join(c for c in CLAIMS_ORDER if (stance_latest.get((aid, c)) or {}).get("stance") in STANCE_ORDER))}" data-s="{esc(search)}">'
            f'<div class="n">{esc(n.get("name") or aid)}</div>'
            f'<div class="r">{esc(role)}</div>'
            f'<div class="b">{" · ".join(bits)}</div></a>')

    body = f"""
<h1>Researchers</h1>
{_authors_tabs("people", ".")}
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
        page("Researchers · AI Fault Line", "authors/people", body)
        .replace('<style id="site-style">', '<style id="site-style">' + AUTHORS_CSS, 1),
        encoding="utf-8")
    if graph:
        build_network_page(graph, profiled_ids, blend)


def build_light_author_pages(light, papers, news_by_path):
    """A page for every author of a published paper who has no full profile
    (2026-11-04, Bob: discovery by person): only what this guide holds, their
    papers here, the questions those papers address, co-authors here and news
    naming them, plus an RSS feed. No bio and no positions: those need the
    sourced profile pipeline."""
    by_author = papers_by_author(papers)
    qs_of = item_questions()
    for path, info in light.items():
        name, node = info["name"], info["node"]
        n = ux.normalize_name(name)
        mine = by_author.get(n, [])
        pd = OUT / path
        pd.mkdir(parents=True, exist_ok=True)
        items = "".join(
            f'<li>{paper_link(pp, "../..")}<br><span class="muted small">'
            f'{source_link("paper", pp["key"], "../..") or esc(paper_source(pp))}'
            f'{" · " + str(paper_year(pp.get("date"))) if paper_year(pp.get("date")) else ""}</span></li>'
            for pp in mine)
        qcount = defaultdict(int)
        for pp in mine:
            for q in qs_of.get(("paper", pp["key"]), []):
                if q in CLAIM_QUESTIONS:
                    qcount[q] += 1
        q_html = ""
        if qcount:
            q_html = ('<h2>Questions their papers address</h2><ul class="latest">' + "".join(
                f'<li><a href="../../debate/{q}/">{esc(CLAIM_QUESTIONS[q])}</a> '
                f'<span class="muted small">({qcount[q]} of {len(mine)} papers)</span></li>'
                for q in CLAIM_QUESTIONS if q in qcount) + '</ul>')
        co = {}
        for pp in mine:
            for a in pp.get("authors") or []:
                cn = ux.normalize_name(a.get("name") or "")
                if cn and cn != n:
                    co.setdefault(cn, [a.get("name"), 0])[1] += 1
        co_sorted = sorted(co.values(), key=lambda x: (-x[1], x[0] or ""))
        co_html = ""
        if co_sorted:
            co_html = ('<h2>Writes with, in this guide</h2><p class="small" data-related="coauthors">'
                       + ", ".join(f'{author_link(nm, "../..")} <span class="muted">({k})</span>'
                                   for nm, k in co_sorted[:15])
                       + f'</p><p class="small muted">Co-authors on their papers here ({min(len(co_sorted), 15)} '
                       f'of {len(co_sorted)} shown).</p>')
        map_html = (f'<p class="small"><a href="../network/#map={esc(node["id"])}">See {esc(name)} on the '
                    f'co-authorship map</a></p>' if node else "")
        named = news_by_path.get(path, [])
        body = f"""
<p class="back"><a href="../">Researchers</a></p>
<h1>{esc(name)}</h1>
<p class="sub">{esc((node or {}).get("inst") or "")}{"<br>" if node and node.get("inst") else ""}Author of {len(mine)} paper{"s" if len(mine) != 1 else ""} in this guide</p>
<p class="small muted">No profile yet: this page lists only what the guide holds. Profiles with a sourced bio
and documented positions are written for the researchers on the <a href="../network/">co-authorship map</a>.</p>
{map_html}
<h2>Their papers in this guide</h2>
<ul class="latest" data-related="their_papers">{items}</ul>
{q_html}
{co_html}
{news_list_html(named, "../..", who=esc(name))}
<p class="small">Follow {esc(name)}: <a href="feed.xml">RSS feed</a> of their new papers in this guide and news that names them.</p>
"""
        write_author_feed(pd, name, path, mine, named)
        (pd / "index.html").write_text(feed_head(
            page(f"{name} · AI Fault Line", "authors", body, root="../.."), name), encoding="utf-8")


def _authors_tabs(active, base):
    """People | Network sub-tabs; base is the path to authors/ from the page."""
    tabs = [("people", "People", f"{base}/"), ("network", "Network", f"{base}/network/")]
    on = ' class="on" aria-current="page"'
    return '<nav class="au-tabs">' + "".join(
        f'<a href="{href}"{on if key == active else ""}>{label}</a>'
        for key, label, href in tabs) + "</nav>"


def _in_the_network(node, nodes, netstats, aid, name):
    """One profile line from the network statistics (see network/scripts/graph_stats.py)."""
    if not node or node.get("pr_rank") is None:
        return f'<p class="small"><a href="../network/#map={aid}">See {esc(name)} on the network map</a></p>'
    total = len(nodes)
    centre = nodes.get(netstats.get("centre")) or {}
    bits = [f'{node.get("degree", 0)} co-author{"" if node.get("degree") == 1 else "s"} on the map',
            f'PageRank #{node["pr_rank"]} of {total}']
    if node.get("degree"):
        bits.append(f'bridge #{node["bt_rank"]} of {total}')
    if aid == netstats.get("centre"):
        bits.append("the most central researcher on the map")
    elif node.get("steps") is not None:
        st = node["steps"]
        bits.append(f'{st} step{"" if st == 1 else "s"} from {esc(centre.get("name") or "")}')
    if node.get("cluster"):
        c = next((c for c in netstats.get("clusters") or [] if c["id"] == node["cluster"]), {})
        bits.append(f'<a href="../network/#cluster={node["cluster"]}">cluster: '
                    f'{esc(c.get("label") or node["cluster"])}</a>')
    return (f'<h2>In the network</h2><p class="small">{" · ".join(bits)}.</p>'
            f'<p class="small muted">Measured on this map only, which grows out of the letter\'s '
            f'signatories; <a href="../network/#about">what these numbers mean</a>. '
            f'<a href="../network/#map={aid}">See {esc(name)} on the map</a></p>')


def build_network_page(graph, profiled_ids, blend=None):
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
        ("Researchers", f'{total}', f'{stats["edges"]} co-author links'),
        ("Main web", f'{ns.get("giant", "–")}', f'connected to each other; {ns.get("components", 1) - 1} small groups apart'),
        ("Average distance", f'{ns.get("avg_steps", "–")}', f'co-author steps; the farthest pair is {ns.get("diameter", "–")} apart'),
        ("Clusters", f'{len(clusters)}', f'Leiden communities of {ns.get("method", {}).get("min_cluster", 3)}+ people'),
    ]
    tiles_html = '<div class="tiles">' + "".join(
        f'<div class="tile"><div class="label">{esc(l)}</div><div class="value">{esc(v)}</div>'
        f'<div class="ctx">{esc(c)}</div></div>' for l, v, c in tiles) + "</div>"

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

    fcount = Counter(n.get("field") or "unknown" for n in nodes.values())
    cross = [l for l in graph["links"]
             if {nodes[l["a"]].get("field"), nodes[l["b"]].get("field")}
             == {"economics", "computer_science"}]
    cross.sort(key=lambda l: (-l["w"], nodes[l["a"]]["name"]))
    blend = blend or {"counted": 0, "blended": 0, "papers": [], "kinds": {}}
    bshare = f'{blend["blended"] / blend["counted"]:.0%}' if blend["counted"] else "–"
    pair_rows = "".join(
        f'<li>{who(l["a"])} and {who(l["b"])} <span class="muted small">{l["w"]} paper'
        f'{"s" if l["w"] != 1 else ""} together</span></li>' for l in cross[:12])
    blend_rows = "".join(
        f'<li><a href="../../{esc(b["href"])}">{esc(b["title"])}</a> '
        f'<span class="muted small">{esc(fmt_date(b["date"]))} · {b["economists"]} '
        f'economist{"s" if b["economists"] != 1 else ""}, {b["computer_scientists"]} computer '
        f'scientist{"s" if b["computer_scientists"] != 1 else ""}</span></li>'
        for b in blend["papers"][:30])
    more_blend = (f'<p class="small muted">The {len(blend["papers"])} most recent are listed; '
                  f'{len(blend["papers"]) - 30} more are in the research database.</p>'
                  if len(blend["papers"]) > 30 else "")

    body = f"""
<h1>Researchers</h1>
{_authors_tabs("network", "..")}

<div id="netroot" class="net-root net-shell" data-no-jumps>
<aside class="net-panel" aria-label="Map options">
<p class="net-intro">Every dot is a researcher; a line means they wrote papers together.</p>
<div class="net-group" id="map">
  <input type="search" id="q" list="names" placeholder="Find a researcher…" aria-label="Find a researcher on the map">
</div>
<div class="net-group">
  <span class="label">Color by</span>
  <div class="net-colorby">
    <label><input type="radio" name="colorby" value="stance" checked> position on a question</label>
    <label><input type="radio" name="colorby" value="field"> research field</label>
    <label><input type="radio" name="colorby" value="cluster"> cluster</label>
  </div>
</div>
<div class="net-group" id="claimrow">
  <label class="label" for="claim">What do they think about…</label>
  <select id="claim">{claim_opts}</select>
  <p class="net-claimtext" id="claimtext"></p>
</div>
<div class="net-group net-legend" id="legend-stance">
  <span class="it"><span class="dot" style="background:var(--agree)"></span> agrees</span>
  <span class="it"><span class="dot" style="border:2px solid var(--agree)"></span> leans agree</span>
  <span class="it"><span class="dot" style="background:var(--mixed)"></span> it's complicated</span>
  <span class="it"><span class="dot" style="border:2px solid var(--disagree)"></span> leans disagree</span>
  <span class="it"><span class="dot" style="background:var(--disagree)"></span> disagrees</span>
  <span class="it"><span class="dot" style="background:var(--unknown);opacity:.55"></span> no documented position</span>
  <span class="it"><span class="line" style="border-color:var(--agree)"></span> they agree with each other</span>
  <span class="it"><span class="line" style="border-color:var(--disagree)"></span> they disagree</span>
</div>
<div class="net-group net-legend" id="legend-field" hidden>
  <span class="it"><span class="dot" style="background:var(--fecon)"></span> economist ({fcount["economics"]})</span>
  <span class="it"><span class="dot" style="background:var(--fcs)"></span> computer scientist ({fcount["computer_science"]})</span>
  <span class="it"><span class="dot" style="background:var(--unknown);opacity:.55"></span> other or unknown field ({fcount["other"] + fcount["unknown"]})</span>
  <span class="it"><span class="line" style="border-color:var(--ink-1)"></span> economist and computer scientist wrote together</span>
</div>
<div class="net-group net-legend" id="legend-cluster" hidden>
  {chips}
  <span class="it"><span class="dot" style="background:var(--unknown)"></span> smaller clusters and unclustered</span>
  <span class="it">click a cluster to isolate it</span>
</div>
<div class="net-group">
  <span class="label">Show</span>
  <label class="chk"><input type="checkbox" id="crossonly"> only economist–computer scientist pairs ({len(cross)})</label>
  <label class="chk"><input type="checkbox" id="sigonly"> signatories only</label>
  <label class="chk"><input type="checkbox" id="showiso"> <span id="isolabel"></span></label>
</div>
<div class="net-group net-blend">
  <span class="label">Blended papers</span>
  <p><span class="net-big">{bshare}</span> of published papers were written by economists and
  computer scientists together ({blend["blended"]} of {blend["counted"]}).
  <a href="#fields">Which ones</a></p>
</div>
<p class="net-note">Drag to pan, scroll to zoom, click a researcher for their positions
with sources. Thicker line = more papers together.</p>
<div class="net-group net-more">
  <span class="label">Below the map</span>
  <a href="#paths">Degrees of separation</a>
  <a href="#central">Who holds the network together</a>
  <a href="#fields">Economists and computer scientists</a>
  <a href="#clusters">Clusters</a>
  <a href="#about">What these numbers mean</a>
</div>
</aside>
<div class="net-viewport"><div class="net-stage" id="stage">
  <canvas id="cv"></canvas>
  <div class="net-tip" id="tip"></div>
</div><div class="net-card" id="card"></div></div>
</div>
<div id="stories" class="net-stories"></div>

{tiles_html}
<h2 id="paths">Degrees of separation</h2>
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

<h2 id="central">Who holds the network together</h2>
<div class="net-cols">
<div><h3>Most central <span class="muted small">PageRank</span></h3>
<p class="small muted">Linked to people who are themselves well linked; counts papers together.</p>
<ol class="net-rank">{top_list("pr_rank")}</ol></div>
<div><h3>Bridges <span class="muted small">betweenness</span></h3>
<p class="small muted">Sit on the most shortest paths between others, often joining clusters.</p>
<ol class="net-rank">{top_list("bt_rank")}</ol></div>
</div>

<h2 id="fields">Economists and computer scientists</h2>
<p class="small muted">Each researcher's field comes from the topics of their papers in
OpenAlex: an economist publishes mostly in economics, finance, business or management, a computer
scientist mostly in computer science; everyone else counts as another field. On this map
{fcount["economics"]} researchers are economists and {fcount["computer_science"]} computer
scientists, and {len(cross)} of the {stats["edges"]} co-author links join one of each.
<a href="#cross" data-cross>Show only those pairs on the map</a>.</p>
<div class="net-cols">
<div><h3>Pairs that cross fields <span class="muted small">most papers together</span></h3>
<ol class="net-pairs">{pair_rows}</ol></div>
<div><h3>Blended papers <span class="muted small">{bshare} of published papers</span></h3>
<p class="small muted">{blend["blended"]} of the {blend["counted"]} published papers whose
authors' fields we know (at least two of them) have an economist and a computer scientist among
the authors. {blend["kinds"].get("economics", 0)} are by economists only,
{blend["kinds"].get("computer_science", 0)} by computer scientists only. Papers without a byline
in OpenAlex, such as most AI-lab posts, are not counted.</p></div>
</div>
<ul class="net-pairs">{blend_rows}</ul>
{more_blend}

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
means no evidence found or reviewed yet. Data files are on the <a href="../../data/">data
page</a> · updated {esc(graph["generated"])}.</p>
</div>

<script id="graph" type="application/json">{embed_json(graph)}</script>
<script id="profiled" type="application/json">{embed_json({i: 1 for i in sorted(profiled_ids)})}</script>
<script>{NETWORK_JS}</script>
"""
    d = OUT / "authors" / "network"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(
        page("Researcher network · AI Fault Line", "authors/network", body, root="../..")
        .replace('<style id="site-style">', '<style id="site-style">' + NETWORK_CSS + AUTHORS_CSS, 1),
        encoding="utf-8")


def build_paper_placeholder():
    """site/build.py can't render the Quarto living paper (CI does, and its
    `mv` overwrites this file) — keep local builds free of dead links."""
    d = OUT / "paper"
    if (d / "index.html").exists():
        return
    d.mkdir(parents=True, exist_ok=True)
    body = """
<h1>The living paper</h1>
<p class="sub">A weekly-updated meta-overview of the AI-productivity evidence — coded studies,
micro vs. macro tiers, regenerated statistics and figures.</p>
<p>This page is rendered by Quarto in the deployment pipeline. You are looking at a local
build; read it on <a href="https://aifaultline.com/paper/">the live
site</a>, or the source at
<a href="https://github.com/bob-rietveld/wemustactnow/tree/main/research/paper">research/paper/</a>.</p>
"""
    (d / "index.html").write_text(
        page("Living paper · AI Fault Line", "research", body), encoding="utf-8")


# --------------------------------------------------------------- today ---
# One short daily edition (Bob, 2026-11-14: "the best of the day, you visit,
# view this and be done"): the day's lead paper, the paper that reaches the
# opposite conclusion, and three news stories. The picks are frozen per day in
# the content/data/daily_editions.jsonl store (content/scripts/today.py,
# written by the Render build after the day's evaluation); this only renders
# them. A picked item that is no longer published is skipped. Labels only:
# no text here is written for the edition, and no score is shown.

TODAY_SIDES = {"supports": "supports the claim", "mixed": "it depends",
               "contradicts": "against the claim"}
TODAY_CSS = """<style>
.today-head .sub { margin: 0 0 32px; }
.today-list { list-style: none; padding: 0; margin: 0; border-top: 1px solid var(--grid); }
.today-list li { padding: 16px 0; border-bottom: 1px solid var(--grid); }
.today-list .kicker { display: block; font-size: 12px; color: var(--ink-2); margin-bottom: 4px; }
.today-list p { margin: 4px 0 0; font-size: 14px; color: var(--ink-2); }
.today-cols h3 { margin: 0 0 8px; }
.today-end { margin: 24px 0 0; font-size: 14px; color: var(--ink-2); }
.today-tabs { display: flex; gap: 24px; margin: 0 0 24px; border-bottom: 1px solid var(--grid); }
.today-tabs a { padding: 0 0 8px; margin-bottom: -1px; font-size: 14px; text-decoration: none; color: var(--ink-2); }
.today-tabs a[aria-current] { color: var(--ink); font-weight: 600; border-bottom: 2px solid var(--accent); }
.today-read { max-width: 46em; }
.today-read h3 { margin: 24px 0 4px; }
.today-read h3:first-child { margin-top: 0; }
.today-read p { margin: 0 0 16px; }
.today-read sup a { text-decoration: none; padding: 0 1px; }
.today-sources { margin: 40px 0 0; max-width: 46em; }
.today-sources h3 { margin: 0 0 8px; }
.today-refs { margin: 0; padding: 0 0 0 28px; font-size: 14px; border-top: 1px solid var(--grid); }
.today-refs li { padding: 8px 0; border-bottom: 1px solid var(--grid); }
.today-refs .kicker { display: block; font-size: 12px; color: var(--ink-2); }
</style>"""


def first_sentence(text, n=180):
    """The first sentence of a summary, clipped: one line per item."""
    t = (text or "").strip()
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    t = m.group(1) if m else t
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def load_editions(papers=None, news=None):
    """Stored editions, oldest first (the first stored for a date wins). With
    none stored (a local preview or a PR preview), today's picks are computed
    in memory so the page can be seen; nothing is written."""
    sys.path.insert(0, str(ROOT / "content" / "scripts"))
    import today as today_mod
    editions = today_mod.load_editions()
    if editions or papers is None:
        return editions
    pub, pub_news, ctx = today_mod.context(papers, news or [])
    rec = today_mod.pick(datetime.now(timezone.utc).date().isoformat(), pub, pub_news, ctx, [])
    return [rec] if (rec["lead"] or rec["news"] or rec["newsletters"]) else []


def today_items(ed, ctx):
    """[(kind, record, kicker)] for an edition: lead, other side, news. A
    picked item that is no longer published is skipped."""
    P, N, slugs, qs, stances = ctx["papers"], ctx["news"], ctx["slugs"], ctx["questions"], ctx["stances"]

    def side(key, only=None):
        coded = ((stances.get(key) or {}).get("stances")) or {}
        for q in CLAIMS_ORDER:
            st = (coded.get(q) or {}).get("stance")
            if q in (only or qs.get(("paper", key), [])) and st in TODAY_SIDES:
                return q, st
        return None, None

    def paper_kicker(p, label, only=None):
        q, st = side(p["key"], only)
        q = q or next(iter(qs.get(("paper", p["key"]), [])), None)
        what = QUESTION_LABELS.get(q, "") + (f": {TODAY_SIDES[st]}" if st else "")
        return " · ".join(x for x in (label, what, paper_standing(p)[1]) if x), q

    out, lead_q = [], None
    lp = P.get(ed.get("lead"))
    if lp and lp["key"] in slugs:
        kick, lead_q = paper_kicker(lp, "This week's paper" if ed.get("quiet") else "Today's paper")
        out.append(("paper", lp, kick))
    cp = P.get(ed.get("counter"))
    if cp and cp["key"] in slugs and lead_q:
        out.append(("paper", cp, paper_kicker(cp, "The other side", [lead_q])[0]))
    for kind, keys in (("news", ed.get("news")), ("newsletter", ed.get("newsletters"))):
        for k in keys or []:
            a = N.get(k)
            if a:
                aq = ", ".join(QUESTION_LABELS[q] for q in qs.get(("news", k), [])[:2] if q in QUESTION_LABELS)
                src = ITEM_SOURCE.get(("news", k), (news_source(a),))[0]
                out.append((kind, a, " · ".join(x for x in (aq, src) if x)))
    return out


def today_what(rows):
    """'research and news', 'research, news and newsletters', … for the
    sections an edition has."""
    names = [n for k, n in (("paper", "research"), ("news", "news"), ("newsletter", "newsletters"))
             if rows.get(k)]
    return " and ".join(names) if len(names) < 3 else f"{names[0]}, {names[1]} and {names[2]}"


def today_edition_html(ed, ctx, root):
    """One ruled list, one line per item. Returns (html, n_items)."""
    rows = {"paper": [], "news": [], "newsletter": []}
    for kind, it, kick in today_items(ed, ctx):
        href = f'{root}/{PAPER_HREF.get(it["key"], "research/p/" + ctx["slugs"].get(it["key"], "") + "/")}' \
            if kind == "paper" else (it.get("url") or "")
        line = first_sentence(it.get("summary"))
        rows[kind].append(f'<li data-related="today_{kind}"><span class="kicker">{esc(kick)}</span>'
                          f'<a href="{esc(href)}">{esc(it.get("title") or "")}</a>'
                          + (f'<p>{esc(line)}</p>' if line else "") + '</li>')
    return today_columns(rows), sum(len(r) for r in rows.values()), today_what(rows)


def today_columns(rows):
    """Research left, news right (Bob, 2026-11-14); newsletters in the left
    column below research (Bob, 2026-11-28); stacked on a phone. A section
    with no picks is left out."""
    def sec(k, label, cls=""):
        return f'<h3{cls}>{label}</h3><ul class="today-list">{"".join(rows[k])}</ul>' if rows.get(k) else ""
    left = sec("paper", "Research") + sec("newsletter", "Newsletters",
                                           ' class="today-next"' if rows.get("paper") else "")
    right = sec("news", "News")
    return '<div class="cols today-cols">' + "".join(f"<div>{c}</div>" for c in (left, right) if c) + '</div>'


def load_daily_summaries():
    """{date: summary record} (content/scripts/daily_summary.py)."""
    sys.path.insert(0, str(ROOT / "content" / "scripts"))
    import daily_summary
    return daily_summary.load_summaries()


def today_tabs(root, where, summary_on):
    """Picks | Summary, as two pages (no hidden panels): `where` is the
    edition's folder ("today" or "today/<date>")."""
    return ('<nav class="today-tabs" aria-label="Daily edition">'
            + "".join(f'<a href="{root}/{where}/{sub}"' + (' aria-current="page"' if on else "") + f'>{label}</a>'
                      for sub, label, on in (("", "Picks", not summary_on),
                                             ("summary/", "Summary of the day", summary_on)))
            + '</nav>')


MARKER_RE = re.compile(r"\[(\d+)\]")


def today_summary_html(sm, ctx, root):
    """The day's summary as one continuous read: the topics follow each other,
    their sentences citing numbered references, and one numbered Sources list
    closes the page (Bob, 2026-11-28: "read it in one go and have the sources
    at the bottom"). An item no longer published keeps its number but loses
    its link. Returns (html, n_items)."""
    P, N, slugs = ctx["papers"], ctx["news"], ctx["slugs"]
    blocks, refs, n = [], [], 0
    for g in sm.get("groups") or []:
        keys = g.get("items") or []
        nums = {i: n + i for i in range(1, len(keys) + 1)}
        n += len(keys)
        text = esc(g.get("text") or "")

        def cite(m):  # [1][2] -> one superscript "1, 2", each linked
            ns = [nums[int(x)] for x in MARKER_RE.findall(m.group(0)) if int(x) in nums]
            return ('<sup>' + ", ".join(f'<a href="#ref-{x}">{x}</a>' for x in ns) + '</sup>') if ns else ""
        text = re.sub(r"\s*(?:\[\d+\])+", cite, text)
        for i, k in enumerate(keys, 1):
            if k in P:
                it, kind = P[k], "Research"
                href = f'{root}/{PAPER_HREF.get(k, "research/p/" + slugs.get(k, "") + "/")}' if k in slugs else ""
                src = ITEM_SOURCE.get(("paper", k), (paper_source(it),))[0]
            elif k in N:
                it = N[k]
                kind = "Newsletter" if is_newsletter_item(it) else "News"
                href = it.get("url") or ""
                src = ITEM_SOURCE.get(("news", k), (news_source(it),))[0]
            else:
                refs.append(f'<li id="ref-{nums[i]}" class="muted">No longer listed</li>')
                continue
            title = esc(it.get("title") or "")
            refs.append(f'<li id="ref-{nums[i]}" data-related="today_summary_ref">'
                        f'<span class="kicker">{esc(" · ".join(x for x in (kind, src, fmt_date(it.get("date") or "")) if x))}</span>'
                        + (f'<a href="{esc(href)}">{title}</a>' if href else title) + '</li>')
        blocks.append(f'<h3>{esc(g.get("label") or "")}</h3><p>{text}</p>')
    if not blocks:
        return "", 0
    return (f'<article class="today-read">{"".join(blocks)}</article>'
            f'<section class="today-sources"><h3>Sources</h3>'
            f'<ol class="today-refs">{"".join(refs)}</ol></section>'), n


def build_today(editions, papers, news, slugs, datapoint_records, paper_stances, summaries=None):
    """/today/ (the newest edition), /today/<date>/ (every edition) and
    /today/feed.xml. Returns the newest edition's context for the home block."""
    if not editions:
        return None
    ctx = {"papers": {p["key"]: p for p in papers}, "news": {a["key"]: a for a in news},
           "slugs": slugs, "questions": item_questions(), "stances": paper_stances or {}}
    site = _url_env("SITE_URL", "https://aifaultline.com")
    feed_items = []
    summaries = load_daily_summaries() if summaries is None else summaries
    dates = [e["date"] for e in editions]
    for i, ed in enumerate(editions):
        newest = i == len(editions) - 1
        sm = summaries.get(ed["date"])
        for where in (["today", f"today/{ed['date']}"] if newest else [f"today/{ed['date']}"]):
            root = "/".join([".."] * len(where.split("/")))
            if sm:
                build_today_summary(ed, sm, ctx, where, i, dates, summaries)
            items, n, what = today_edition_html(ed, ctx, root)
            links = []
            if i:
                links.append(f'<a href="{root}/today/{dates[i - 1]}/">Previous</a>')
            if not newest:
                links.append(f'<a href="{root}/today/{dates[i + 1]}/">Next</a>')
            links.append(f'<a href="{root}/today/archive/">All editions</a>')
            links.append(f'<a href="{root}/today/feed.xml">RSS</a>')
            body = f"""{TODAY_CSS}
<header class="today-head">
<h1>Today, {fmt_date(ed['date'])}</h1>
<p class="sub">{n} picks from the new {what}. Read them and you're done.</p>
</header>
{today_tabs(root, where, False) if sm else ""}
{items}
<p class="today-end">That's today. {" · ".join(links)}<br>One-line summaries are
<a href="{root}/about/">AI-written</a>.</p>"""
            d = OUT / where
            d.mkdir(parents=True, exist_ok=True)
            title = f"Today on {SITE_NAME}, {fmt_date(ed['date'])}"
            html_text = page(title, "today", body, root=root).replace(
                "</style>", '</style>\n<link rel="alternate" type="application/rss+xml" '
                f'title="AI Fault Line: today" href="{root}/today/feed.xml">', 1)
            (d / "index.html").write_text(html_text, encoding="utf-8")
        desc = " · ".join(it.get("title") or "" for _, it, _ in today_items(ed, ctx))
        feed_items.append((ed["date"], f"Today, {fmt_date(ed['date'])}", f"{site}/today/{ed['date']}/", desc))
    # every edition in one list, newest first (Bob, 2026-11-17: "store the
    # today's update somewhere users can review them")
    rows = []
    for ed in reversed(editions):
        titles = [it.get("title") or "" for _, it, _ in today_items(ed, ctx)]
        rows.append(f'<li><a href="../{ed["date"]}/">{fmt_date(ed["date"])}</a><br>'
                    f'<span class="small muted">{esc(" · ".join(titles))}</span></li>')
    body = f"""<h1>Every daily edition</h1>
<p class="sub">Each day's picks stay as they were published. Newest first.</p>
<ul class="latest">{"".join(rows)}</ul>
<p class="small"><a href="../">Today's edition</a> · <a href="../feed.xml">RSS</a></p>"""
    d = OUT / "today" / "archive"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(page(f"Daily editions on {SITE_NAME}", "today", body, root="../.."),
                                  encoding="utf-8")
    body = "".join(
        f"<item><title>{esc(t)}</title><link>{esc(u)}</link><guid>{esc(u)}</guid>"
        f"<pubDate>{_rfc822(dd)}</pubDate><description>{esc(desc)}</description></item>\n"
        for dd, t, u, desc in reversed(feed_items[-30:]))
    (OUT / "today" / "feed.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
        f"<title>AI Fault Line: today</title><link>{esc(site)}/today/</link>"
        "<description>The day's best new research, news and newsletter posts on AI and the economy, in a few picks."
        "</description>\n"
        f"{body}</channel></rss>\n", encoding="utf-8")
    return {"edition": editions[-1], "ctx": ctx, "summary": editions[-1]["date"] in summaries}


def build_today_summary(ed, sm, ctx, where, i, dates, summaries):
    """/today/summary/ and /today/<date>/summary/: the Summary tab."""
    root = "/".join([".."] * (len(where.split("/")) + 1))
    blocks, n = today_summary_html(sm, ctx, root)
    c = sm.get("counts") or {}
    what = " and ".join(x for x in (
        f'{c["papers"]} new paper{"s" if c["papers"] != 1 else ""}' if c.get("papers") else "",
        f'{c["news"]} news item{"s" if c["news"] != 1 else ""}' if c.get("news") else "") if x) \
        or f"the {n} new items"

    def day_link(d, label):
        return f'<a href="{root}/today/{d}/{"summary/" if d in summaries else ""}">{label}</a>'

    links = []
    if i:
        links.append(day_link(dates[i - 1], "Previous"))
    if i < len(dates) - 1:
        links.append(day_link(dates[i + 1], "Next"))
    links.append(f'<a href="{root}/today/archive/">All editions</a>')
    more = (f' {c["left_out"]} more new items are in the <a href="{root}/research/">research</a> and '
            f'<a href="{root}/news/">news</a> libraries.') if c.get("left_out") else ""
    body = f"""{TODAY_CSS}
<header class="today-head">
<h1>Today, {fmt_date(ed['date'])}</h1>
<p class="sub">A short summary of the {what} the guide added, grouped by topic. Each number leads to its source.{more}</p>
</header>
{today_tabs(root, where, True)}
{blocks}
<p class="today-end">That's today. {" · ".join(links)}<br>This summary is
<a href="{root}/about/">AI-written</a> from the items' own titles and summaries; every number in it is stated by the items it cites.</p>"""
    d = OUT / where / "summary"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(
        page(f"Summary of the day on {SITE_NAME}, {fmt_date(ed['date'])}", "today", body, root=root),
        encoding="utf-8")


def _latest_list(items, href_of, meta_of, n=5):
    rows = []
    for it in items[:n]:
        url = href_of(it)
        t = esc(it.get("title") or "")
        t = f'<a href="{esc(url)}">{t}</a>' if url else t
        rows.append(f'<li>{t}<br><span class="small muted">{esc(meta_of(it))}</span></li>')
    return f'<ul class="latest">{"".join(rows)}</ul>' if rows else '<p class="muted">Nothing yet.</p>'


def build_index(papers, news, graph, claim_notes, stance_latest, slugs, crux_notes=None, today_ed=None):
    def paper_href(p):
        slug = slugs.get(p.get("key"))
        return f"research/p/{slug}/" if slug else p.get("url")

    # newest by publication date, not by the day our run found the item
    # (Bob, 2026-11-10); month- or year-only dates sort before dated items
    # of that month or year, and dates in the future are skipped
    today = date.today().isoformat()

    def pub_key(it):
        d = str(it.get("date") or "").strip()
        m = re.match(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$", d[:10])
        if m:
            return f"{m.group(1)}-{m.group(2) or '00'}-{m.group(3) or '00'}"
        m = re.match(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{4})$", d)
        if m and m.group(1).title() in MONTHS:
            return f"{m.group(2)}-{MONTHS.index(m.group(1).title()) + 1:02d}-00"
        m = re.search(r"\b(\d{4})\b", d)
        return f"{m.group(1)}-00-00" if m else ""

    # today's picks are shown once, in the Today block, so Latest leaves them
    # out, and any other outlet's headline on the same story (Bob, 2026-11-16:
    # "it feels that you are reading the same content twice")
    sys.path.insert(0, str(ROOT / "content" / "scripts"))
    from today import same_story
    picked = list(today_items(today_ed["edition"], today_ed["ctx"])) if today_ed else []
    picked_keys = {it.get("key") for _, it, _ in picked}
    picked_titles = [it.get("title") or "" for _, it, _ in picked]

    def shown_today(it):
        t = it.get("title") or ""
        return it.get("key") in picked_keys or any(same_story(t, x) for x in picked_titles)

    def by_publish(rows):
        return sorted((r for r in rows if pub_key(r) and pub_key(r) <= today
                       and not shown_today(r)),
                      key=pub_key, reverse=True)
    qs_of = item_questions()

    def kicker(kind, it, source, date):
        qs = [QUESTION_LABELS[q] for q in qs_of.get((kind, it.get("key")), []) if q in QUESTION_LABELS]
        return " · ".join(x for x in (", ".join(qs[:2]), source, fmt_date(date)) if x)

    def latest_rows(items, href_of, meta_of, n):
        # more prominent (Bob, 2026-11-10): kicker, title, and the first lines
        # of the AI-written summary, so a visitor sees what each item says
        rows = []
        for it in items[:n]:
            url = href_of(it)
            t = esc(it.get("title") or "")
            t = f'<a href="{esc(url)}">{t}</a>' if url else t
            summ = (it.get("summary") or "").strip()
            summ = f'<p class="home-sum">{esc(summ)}</p>' if summ else ""
            rows.append(f'<li><span class="kicker">{esc(meta_of(it))}</span>{t}{summ}</li>')
        return (f'<ul class="latest home-latest">{"".join(rows)}</ul>' if rows
                else '<p class="muted">Nothing yet.</p>')

    latest_papers = latest_rows(
        by_publish(papers), paper_href,
        lambda p: kicker("paper", p, paper_source(p), p.get("date")), n=5)
    latest_news = latest_rows(
        by_publish(news), lambda a: a.get("url"),
        lambda a: kicker("news", a, source_name(a.get("show") or a.get("outlet")),
                         (a.get("date") or "")[:10]), n=5)

    def section(key, label, heading, intro, content):
        return (f'<section class="home-sec" aria-labelledby="h-{key}">'
                f'<header class="home-head"><span class="label">{label}</span>'
                f'<h2 id="h-{key}">{heading}</h2><p class="sub">{intro}</p></header>'
                f'{content}</section>')

    # Calm by design (Bob, 2026-10-20): a few clearly separated sections,
    # each with one label, one heading and one line of context.
    questions = section(
        "questions", "The debate", "Five questions",
        "Researchers looking at the same developments reach very different answers. "
        "Each question has its own page: the short answer, why experts disagree, the numbers, "
        "who says what and what to read.",
        claim_rows(".", claim_notes, stance_latest, graph, crux_notes)
        + '<p class="small muted home-note">Counts are researchers with a documented, cited '
          'position, out of everyone on the co-authorship map: a curated network, not a '
          'representative survey.</p>')
    latest = section(
        "latest", "Latest", "More new research and news" if picked else "New research and news",
        "Collected and screened every day, and kept only when it bears on one of the five "
        "questions below" + (", leaving out today's picks" if picked else "")
        + '. Summaries are <a href="about/">AI-written and evidence-cited</a>.',
        f'''<div class="cols home-cols">
  <div><h3>Research</h3>{latest_papers}
    <p class="home-all"><a href="research/">All {len(papers):,} papers</a></p></div>
  <div><h3>News</h3>{latest_news}
    <p class="home-all"><a href="news/">All {len(news):,} news items</a></p></div>
</div>''')
    today_sec = ""
    if picked:  # the daily edition, first and set apart (Bob, 2026-11-14, 2026-11-16):
        ed = today_ed["edition"]  # kicker, title and the summary's first sentence per pick
        cols = {"paper": [], "news": [], "newsletter": []}
        for kind, it, kick in picked:
            line = first_sentence(it.get("summary"))
            cols[kind].append(
                f'<li data-related="home_today_{kind}"><span class="kicker">{esc(kick)}</span><a href="'
                + esc(PAPER_HREF.get(it["key"], "") if kind == "paper" else (it.get("url") or ""))
                + f'">{esc(it.get("title") or "")}</a>'
                + (f'<p class="home-sum">{esc(line)}</p>' if line else "") + '</li>')
        rows = today_columns(cols).replace('today-list', 'latest home-latest')
        n = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven",
             8: "Eight"}.get(len(picked), str(len(picked)))
        what = today_what(cols)
        today_sec = section(
            "today", "Daily edition", f"Today, {fmt_date(ed['date'])}",
            f"{n} picks from the new {what}, one of them a paper that "
            "reaches the other conclusion. Read them and you're done." if len(cols["paper"]) > 1
            else f"{n} picks from the new {what}. Read them and you're done.",
            rows + '<p class="home-all"><a href="today/">Open today\'s edition</a>'
            + (' · <a href="today/summary/">Summary of the day</a>' if today_ed.get("summary") else "")
            + ' · <a href="today/archive/">Past editions</a></p>'
        ).replace('class="home-sec"', 'class="home-sec home-today"', 1)
    ind = indicators_page.home(esc, ".")
    indicators = section(
        "indicators", "Indicators", "Is AI showing up in the economy?",
        "Three of the public statistics we track for the Netherlands, the EU and the United "
        "States. They show differences between economies and against their own past, not "
        "what caused them.",
        ind + '<p class="home-all"><a href="indicators/">All AI economic indicators</a></p>'
    ) if ind else ""
    body = f"""
{ux.search_html(hero=True, quiet=True)}
{ask_html(".", "home", hero=True)}
{today_sec}
{latest}
{indicators}
{questions}
{signup_html()}
"""
    (OUT / "index.html").write_text(
        page(f"{SITE_NAME}: {SITE_TAGLINE[0].lower() + SITE_TAGLINE[1:]}", "", body, root="."),
        encoding="utf-8",
    )


# ---------------------------------------------------------- essentials ---
# Key papers, figures, people and sources per debate question, sized to the
# reader's time (Bob, 2026-10-29). The picks and their reasons come from the
# content/data/essentials.jsonl store (content/scripts/essentials.py); the
# page only renders them. Picks whose paper, profile or newsletter is no
# longer published are skipped, so a held item never shows here.

ESS_BUDGETS = {  # time filter: label, what it shows, picks shown per list
    "10m": ("10 minutes", "Three papers with their short summaries, the headline numbers, "
            "three people and one source.", {"papers": 3, "figures": 5, "people": 3, "sources": 1}),
    "1h": ("1 hour", "Five papers, the numbers with their exact quotes, five people and three "
           "sources.", {"papers": 5, "figures": 5, "people": 5, "sources": 3}),
    "day": ("An afternoon", "Five papers with links to the full text, every number with its "
            "quote, five people with their key work, and five sources.",
            {"papers": 5, "figures": 5, "people": 5, "sources": 5}),
}
ESS_DEFAULT = "1h"
ESS_LISTS = [("papers", "Papers to read"), ("figures", "Figures to know"),
             ("people", "People to follow"), ("sources", "Newsletters and sources")]
PAPER_SIDES = {"supports": "evidence for the claim", "contradicts": "evidence against the claim",
               "mixed": "mixed evidence"}
ESS_CSS = """<style>
.ess-filters { display: grid; gap: 8px; margin: 0 0 8px; }
.ess-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.ess-row .label { margin: 0 8px 0 0; min-width: 72px; }
.ess-row .ux-filter { display: inline-flex; align-items: center; }
.ess-row a.ux-filter { text-decoration: none; color: var(--ink-1); }
.ess-row a.ux-filter[aria-current] { background: var(--accent-soft); border-color: var(--accent); }
@media (max-width: 520px) { .ess-row .label { flex-basis: 100%%; margin: 0; } }
.question-reading.ess h3 { margin: 24px 0 8px; }
.ess-note { color: var(--ink-2); font-size: 14px; margin: 8px 0 0; }
.ess-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%%, 300px), 1fr)); gap: 0 40px; }
.ess-grid section { min-width: 0; }
.ess-grid h2 { font-size: 22px; margin: 40px 0 12px; }
.ess li p { margin: 4px 0 0; max-width: var(--measure); }
.ess .why { color: var(--ink-1); }
.ess .num { display: block; font-size: 22px; font-weight: 300; line-height: 1.2; }
.ess blockquote { margin: 6px 0 0; padding-left: 12px; border-left: 2px solid var(--grid);
  color: var(--ink-2); font-size: 14px; }
.ess .balance { color: var(--ink-2); font-size: 14px; margin: 12px 0 0; }
.ess li > span.small { display: block; margin-top: 2px; }
.ess [data-only] { display: none !important; }
%s
</style>"""


def _ess_budget_css():
    rules = []
    for b, (_, _, counts) in ESS_BUDGETS.items():
        rules.append(f'.ess[data-t="{b}"] [data-only~="{b}"] {{ display: block !important; }}')
        for name, n in counts.items():
            rules.append(f'.ess[data-t="{b}"] .ess-{name} > li:nth-child(n+{n + 1}) {{ display: none; }}')
    return "\n".join(rules)


def _ess_per_budget(render_for):
    """One element per time budget, each shown only for its budget, for lines
    that count what is visible (balance lines, with their denominators)."""
    return "".join(f'<p class="balance" data-only="{b}">{render_for(counts)}</p>'
                   for b, (_, _, counts) in ESS_BUDGETS.items())


def _ess_tally(values, labels, of):
    counts = defaultdict(int)
    for v in values:
        counts[v] += 1
    parts = [f"{counts[k]} {lbl}" for k, lbl in labels if counts.get(k)]
    return f"Of these {of}: " + ", ".join(parts) + "." if parts else ""


def load_essentials():
    return latest_by(load_optional_jsonl(ROOT / "content" / "data" / "essentials.jsonl"), "id")


def essentials_items(rec, set_id, ctx):
    """The renderable picks of one set: dicts per list, unpublished refs dropped."""
    out = {name: [] for name, _ in ESS_LISTS}
    for it in rec.get("papers") or []:
        p = ctx["papers"].get(it.get("key"))
        if p and ctx["slugs"].get(p["key"]):
            out["papers"].append((it, p))
    for it in rec.get("figures") or []:
        p = ctx["papers"].get(it.get("key"))
        pts = (ctx["points"].get(it.get("key")) or {}).get("points") or []
        pt = next((x for x in pts if x.get("label") == it.get("label")), None)
        if p and pt:
            out["figures"].append((it, p, pt))
    for it in rec.get("people") or []:
        person = ctx["people"].get(it.get("author_id"))
        if person:
            out["people"].append((it, person))
    for it in rec.get("sources") or []:
        if it.get("resource"):
            r = ctx["resources"].get(it["resource"])
            if r and str(r.get("url", "")).startswith("http"):
                out["sources"].append((it, r))
        elif it.get("name") in ctx["newsletters"]:
            out["sources"].append((it, ctx["newsletters"][it["name"]]))
    return out


def _paper_side(key, set_id, ctx):
    st = (ctx["paper_stances"].get(key) or {}).get("stances") or {}
    claims = CLAIMS_ORDER if set_id == "all" else [set_id]
    for c in claims:
        s = (st.get(c) or {}).get("stance")
        if s in PAPER_SIDES:
            return c, s
    return None, None


def _short_authors(p):
    names = [a.get("name") for a in (p.get("authors") or []) if a.get("name")]
    if not names:
        return paper_source(p)
    return names[0] + (" et al." if len(names) > 2 else f" and {names[1]}" if len(names) == 2 else "")


def _ess_paper(it, p, set_id, ctx, root):
    claim, side = _paper_side(p["key"], set_id, ctx)
    side_txt = ""
    if side:
        side_txt = PAPER_SIDES[side]
        side_txt = f"{QUESTION_LABELS[claim]}: {side_txt}" if set_id == "all" else side_txt.capitalize()
    meta = " · ".join(x for x in (_short_authors(p), paper_source(p), (p.get("date") or "")[:4], side_txt) if x)
    summary = (f'<p class="small" data-only="10m">{esc(p["summary"])}</p>'
               if p.get("summary") else "")
    full = (f'<p class="small" data-only="day"><a href="{esc(p["url"])}">Full text at '
            f'{esc(paper_source(p))}</a></p>' if p.get("url") else "")
    lab = ' <span class="small muted">Not peer reviewed</span>' if p.get("lab") else ""
    return (f'<li><a href="{root}/research/p/{ctx["slugs"][p["key"]]}/">{esc(p.get("title") or "")}</a>{lab}'
            f'<span class="small muted">{esc(meta)}</span>'
            f'<p class="why">{esc(it.get("why") or "")}</p>{summary}{full}</li>'), side


def _ess_figure(it, p, pt, ctx, root):
    when = f', {esc(str(pt["horizon"]))}' if pt.get("horizon") else ""
    value = str(int(pt["value"])) if pt.get("unit") == "year" else viewpoints.fmt_value(pt)
    src = f'{_short_authors(p)}, {(p.get("date") or "")[:4]}'
    quote = (f'<blockquote data-only="1h day">“{esc(pt["quote"])}”</blockquote>'
             if pt.get("quote") else "")
    why = f'<p class="why">{esc(it["why"])}</p>' if it.get("why") else ""
    return (f'<li><span class="num">{esc(value)}</span>{esc(pt.get("label") or "")}{when}'
            f'<br><span class="small muted"><a href="{root}/research/p/{ctx["slugs"][p["key"]]}/">'
            f'{esc(src)}</a> · {esc(QUESTION_LABELS.get(pt.get("claim"), ""))}</span>{why}{quote}</li>')


def _ess_person(it, person, set_id, ctx, root):
    aid = person["author_id"]
    claims = CLAIMS_ORDER if set_id == "all" else [set_id]
    pos = {c: ctx["stances"][(aid, c)]["stance"] for c in claims
           if (ctx["stances"].get((aid, c)) or {}).get("stance") in STANCE_ORDER}
    if set_id == "all":
        badge = f'Documented positions on {len(pos)} of 5 questions'
    else:
        s = pos.get(set_id)
        badge = f'<span class="stance-badge {s}">{STANCE_LABELS[s]}</span>' if s else ""
    works = []
    for w in (person.get("notable_works") or [])[:2]:
        wp = ctx["papers_by_key"].get(w.get("paper_key")) if w.get("paper_key") else None
        if wp or w.get("title"):
            works.append(paper_link(wp or w, root))
    works_html = (f'<p class="small" data-only="day">Key work: {"; ".join(works)}</p>' if works else "")
    href = f"{root}/authors/{aid}/"
    name = (f'<a href="{href}">{esc(person.get("name") or aid)}</a>'
            if (OUT / "authors" / aid).exists() else esc(person.get("name") or aid))
    return (f'<li>{name} {badge if set_id != "all" else ""}'
            f'<span class="small muted">{esc(person.get("role_line") or "")}'
            f'{" · " + badge if set_id == "all" else ""}</span>'
            f'<p class="why">{esc(it.get("why") or "")}</p>{works_html}</li>'), pos


def _ess_source(it, src, root):
    if it.get("resource"):
        kicker = f'{esc(src.get("org") or "")} · {esc(src.get("kind") or "")} · outside this guide'
        link = f'<a href="{esc(src["url"])}">{esc(src.get("title") or "")}</a>'
    else:
        kicker = f'Newsletter · {src["count"]} posts in this guide'
        link = f'<a href="{root}/sources/{src["slug"]}/">{esc(src["name"])}</a>'
    return (f'<li>{link}<span class="small muted">{kicker}</span>'
            f'<p class="why">{esc(it.get("why") or "")}</p></li>')


def essentials_lists_html(set_id, items, ctx, root):
    """The four lists of one set, each with its balance line per budget."""
    secs = []
    papers = [_ess_paper(it, p, set_id, ctx, root) for it, p in items["papers"]]
    sides = [s for _, s in papers]
    paper_bal = _ess_per_budget(lambda c: _ess_tally(
        sides[:c["papers"]],
        [("supports", "with evidence for the claim"), ("contradicts", "with evidence against"),
         ("mixed", "mixed"), (None, "not coded on a side")],
        f'{min(c["papers"], len(sides))} papers'))
    people = [_ess_person(it, person, set_id, ctx, root) for it, person in items["people"]]
    if set_id != "all":
        stances = [pos.get(set_id) for _, pos in people]
        people_bal = _ess_per_budget(lambda c: _ess_tally(
            stances[:c["people"]], [(s, STANCE_LABELS[s]) for s in STANCE_ORDER],
            f'{min(c["people"], len(stances))} people') + " Documented, cited positions only.")
    else:
        people_bal = ('<p class="balance">Positions are documented and cited on each '
                      'question page, never inferred.</p>')
    bodies = {
        "papers": "".join(h for h, _ in papers),
        "figures": "".join(_ess_figure(it, p, pt, ctx, root) for it, p, pt in items["figures"]),
        "people": "".join(h for h, _ in people),
        "sources": "".join(_ess_source(it, s, root) for it, s in items["sources"]),
    }
    after = {"papers": paper_bal, "people": people_bal,
             "figures": '<p class="balance">Every number is quoted from its source and linked '
                        'to the paper; estimates differ in method and horizon, so they are not '
                        'directly comparable.</p>',
             "sources": ""}
    for name, heading in ESS_LISTS:
        if bodies[name]:
            secs.append(f'<section><h2>{heading}</h2><ul class="latest ess-{name}">{bodies[name]}</ul>'
                        f'{after[name]}</section>')
    return f'<div class="ess-grid">{"".join(secs)}</div>'


ESS_JS = """
(function () {
  var box = document.querySelector('.ess'), B = %s;
  if (!box) return;
  var btns = [].slice.call(document.querySelectorAll('.ess-time button'));
  function set(t, track) {
    if (!B[t]) t = '%s';
    box.setAttribute('data-t', t);
    btns.forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.t === t)); });
    document.getElementById('ess-note').textContent = B[t];
    document.querySelectorAll('.ess-q a').forEach(function (a) {
      a.href = a.href.split('?')[0] + (t === '%s' ? '' : '?t=' + t);
    });
    var u = new URL(location.href);
    if (t === '%s') u.searchParams.delete('t'); else u.searchParams.set('t', t);
    history.replaceState(null, '', u);
    if (track && window.__track) window.__track('filtered_essentials', {time: t, question: box.dataset.q});
  }
  btns.forEach(function (b) { b.addEventListener('click', function () { set(b.dataset.t, true); }); });
  set(new URLSearchParams(location.search).get('t') || '%s', false);
})();
"""


def build_essentials(sets, ctx):
    """/essentials/ (the whole debate) and /essentials/<question>/."""
    if not sets.get("all"):
        return {}
    notes = {b: note for b, (_, note, _) in ESS_BUDGETS.items()}
    blocks = {}
    for set_id in ["all"] + CLAIMS_ORDER:
        rec = sets.get(set_id)
        if not rec:
            continue
        depth = ".." if set_id == "all" else "../.."
        items = essentials_items(rec, set_id, ctx)
        d = OUT / "essentials" / ("" if set_id == "all" else set_id)
        d.mkdir(parents=True, exist_ok=True)
        time_btns = "".join(
            f'<button type="button" class="ux-filter" data-t="{b}" aria-pressed="{str(b == ESS_DEFAULT).lower()}">'
            f'{esc(label)}</button>' for b, (label, _, _) in ESS_BUDGETS.items())
        q_links = "".join(
            f'<a class="ux-filter" href="{depth}/essentials/{"" if q == "all" else q + "/"}"'
            f'{" aria-current=page" if q == set_id else ""}>{esc("All questions" if q == "all" else QUESTION_LABELS[q])}</a>'
            for q in ["all"] + CLAIMS_ORDER if sets.get(q))
        if set_id == "all":
            heading = "Essentials"
            intro = ("The papers, numbers, people and newsletters the debate on AI's economic impact "
                     "turns on, sized to the time you have.")
        else:
            heading = f"Essentials: {QUESTION_LABELS[set_id].lower()}"
            intro = (f'{esc(CLAIM_QUESTIONS[set_id])} The key papers, numbers, people and newsletters, '
                     f'sized to the time you have. <a href="../../debate/{set_id}/">The full question page</a>.')
        updated = fmt_date(rec.get("updated") or "")
        body = f"""
{ESS_CSS % _ess_budget_css()}
<h1>{esc(heading)}</h1>
<p class="sub">{intro} Picks are chosen for their weight in the debate and span its sides; they
are refreshed every two weeks{f", last on {esc(updated)}" if updated else ""}. The reasons are
{ai_chip(depth)} and evidence-cited; no rankings or scores.</p>
<div class="ess-filters">
<div class="ess-row ess-time" role="group" aria-label="Time you have"><span class="label">Time</span>{time_btns}</div>
<nav class="ess-row ess-q" aria-label="Debate question"><span class="label">Question</span>{q_links}</nav>
<p class="ess-note" id="ess-note">{esc(notes[ESS_DEFAULT])}</p>
</div>
<div class="ess" data-t="{ESS_DEFAULT}" data-q="{set_id}">
{essentials_lists_html(set_id, items, ctx, depth)}
</div>
<script>{ESS_JS % (embed_json(notes), ESS_DEFAULT, ESS_DEFAULT, ESS_DEFAULT, ESS_DEFAULT)}</script>
"""
        title = "Essentials · AI Fault Line" if set_id == "all" else \
            f"Essentials: {QUESTION_LABELS[set_id]} · AI Fault Line"
        (d / "index.html").write_text(page(title, "essentials", body, root=depth), encoding="utf-8")
        if set_id != "all":
            blocks[set_id] = (essentials_block(set_id, items, ctx),
                              [p for _, p in items["papers"][:3] if p.get("title")])
    return blocks


def essentials_block(set_id, items, ctx, root="../.."):
    """The short Essentials block on a question page: three papers, three
    figures, two people, one source, and a link to the full set."""
    def li(html_):
        return re.sub(r'<p class="small" data-only="[^"]*">.*?</p>|<blockquote.*?</blockquote>', "", html_)
    papers = "".join(li(_ess_paper(it, p, set_id, ctx, root)[0]) for it, p in items["papers"][:3])
    figures = "".join(li(_ess_figure(it, p, pt, ctx, root)) for it, p, pt in items["figures"][:3])
    people = "".join(li(_ess_person(it, x, set_id, ctx, root)[0]) for it, x in items["people"][:2])
    sources = "".join(_ess_source(it, s, root) for it, s in items["sources"][:1])
    return (f'{ESS_CSS % _ess_budget_css()}<section class="question-reading ess" data-t="1h"><h2>Essentials on {esc(QUESTION_LABELS[set_id].lower())}</h2>'
            f'<div class="ess-grid">'
            f'<div><h3>Studies</h3><ul class="latest">{papers}</ul></div>'
            f'<div><h3>Figures</h3><ul class="latest">{figures}</ul></div>'
            f'<div><h3>People &amp; sources</h3><ul class="latest">{people}{sources}</ul></div></div>'
            f'<p class="small"><a href="{root}/essentials/{set_id}/">All essentials on '
            f'{esc(QUESTION_LABELS[set_id].lower())}, for 10 minutes to an afternoon</a></p></section>')


def essentials_ctx(papers, slugs, people, stance_latest, datapoint_records, paper_stances,
                   papers_by_key, news):
    srcs = item_sources([], news)
    newsletters = {}
    for a in news:
        if not str(a.get("source_id") or "").startswith("rss:substack-"):
            continue
        name, sslug, _ = srcs[("news", a.get("key"))]
        n = newsletters.setdefault(a.get("outlet") or "", {"name": name, "slug": sslug, "count": 0})
        n["count"] += 1
    return {
        "papers": {p["key"]: p for p in papers}, "slugs": slugs, "people": people,
        "stances": stance_latest, "points": datapoint_records or {}, "paper_stances": paper_stances or {},
        "papers_by_key": papers_by_key, "newsletters": newsletters,
        "resources": latest_by(load_optional_jsonl(ROOT / "content" / "data" / "resources.jsonl"), "id"),
    }


# Old section URLs → where that content lives now, so inbound links keep working.
REDIRECTS = {
    "start": "essentials/", "learn": "", "resources": "", "briefing": "",
    "digests": "research/", "letter": "about/", "dashboard": "about/",
    "signatures": "about/", "network": "authors/network/", "people": "authors/",
    # The five questions live on the home page (Bob, 2026-10-20); the
    # question pages stay at /debate/<question>/. Runs after build_debate,
    # so it replaces the old /debate/ index.
    "debate": "",
}
if BACKEND_URL:  # the agent page moved under Data on 2026-10-20
    REDIRECTS["agents"] = "data/api/"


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


def build_redirects():
    for old, new in REDIRECTS.items():
        d = OUT / old
        d.mkdir(parents=True, exist_ok=True)
        target = f"../{new}"
        (d / "index.html").write_text(
            f'<!doctype html><meta charset="utf-8"><title>Moved</title>'
            f'<meta http-equiv="refresh" content="0; url={target}">'
            f'<link rel="canonical" href="{target}">'
            f'<p>This page has moved: <a href="{target}">continue</a>.</p>',
            encoding="utf-8")


SEARCH_JS = r"""
(function(){
  const API=%s, f=document.getElementById('sf'), out=document.getElementById('results'), st=document.getElementById('st');
  const kinds={paper:'Research',news:'News & podcasts',author:'Authors',claim:'Questions'};
  let seq=0, cursor=null, accumulated=[], timer;
  const more=document.createElement('button');more.type='button';more.className='ux-filter';more.textContent='Next results';more.hidden=true;out.after(more);
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const local=url=>{try{const u=new URL(url);if(!/^https?:$/.test(u.protocol))return '';const i=u.pathname.search(/\/(research|authors|debate)\//);return i>=0?'..'+u.pathname.slice(i):u.href;}catch(_){return '';}};
  const types=()=>[...f.querySelectorAll('input[name=t]:checked')].map(x=>x.value);
  // kw, region and kind come from the one-box router (ASK_JS: route): the
  // keywords it kept and the news filters it picked; typing clears them
  let kw='',region='',kind='';const qsel=f.querySelector('select[name=question]');
  function restore(){const p=new URLSearchParams(location.search);f.q.value=p.get('q')||'';kw=p.get('kw')||'';region=p.get('region')||'';kind=p.get('kind')||'';if(qsel)qsel.value=p.get('question')||'';const t=p.get('type');f.querySelectorAll('input[name=t]').forEach(x=>x.checked=t===null||t===''||t.split(',').includes(x.value));run(false);}
  window.__guideSearch=function(params){const u=new URL(location.href);['q','kw','type','region','kind','question','mode','via'].forEach(k=>u.searchParams.delete(k));Object.keys(params).forEach(k=>{if(params[k])u.searchParams.set(k,params[k]);});history.replaceState(null,'',u);restore();};
  async function run(push,append=false){
    if(f.getAttribute('data-mode')==='ask')return;
    const q=f.q.value.trim(),t=types(),mine=++seq,qs=new URLSearchParams({q,type:t.join(',')});
    const question=qsel?qsel.value:'';
    for(const [k,v] of [['kw',kw],['region',region],['kind',kind],['question',question]])if(v)qs.set(k,v);
    if(push)history.replaceState(null,'','?'+qs);
    if(!append){cursor=null;accumulated=[];out.innerHTML='';}more.hidden=true;
    if(!q){st.textContent='Enter a topic, title or researcher’s name.';return;}
    if(!t.length){st.textContent='Choose at least one result type.';return;}
    st.textContent='Searching…';
    try{
      const api=new URLSearchParams({q:kw||q,type:t.join(',')});if(region)api.set('region',region);if(kind)api.set('kind',kind);if(question)api.set('question',question);if(append&&cursor)api.set('cursor',cursor);
      const response=await fetch(API+'/api/search?'+api+'&limit=50&src=site');if(!response.ok)throw new Error('Search failed');
      const data=await response.json();if(mine!==seq)return;
      const results=data.results||[];cursor=data.nextCursor||null;accumulated=append?accumulated.concat(results):results;
      const ordered=[...accumulated].sort((a,b)=>(a.type==='claim'?-1:0)-(b.type==='claim'?-1:0));
      st.textContent=ordered.length?'Showing '+ordered.length+' results'+(cursor?' · more available':results.length===50?' · select one type to explore further':''):'No matches. Try fewer words or a different result type.';
      out.innerHTML=ordered.map(r=>{
        const href=local(r.url);if(!href)return '';
        const meta=[kinds[r.type],(r.authors||[]).slice(0,3).join(', '),r.venue||r.outlet,r.date?fmtDate(r.date):r.year].filter(Boolean).map(esc).join(' · ');
        return '<li class="paper'+(r.type==='claim'?' search-question':'')+'"><h2><a data-no-preview href="'+esc(href)+'">'+esc(r.title)+'</a></h2>'
          +(r.snippet?'<p class="snip">'+esc(r.snippet)+'</p>':'')+'<p class="meta">'+meta+'</p>'
          +(['paper','author'].includes(r.type)?'<a data-preview class="ux-preview-trigger" href="'+esc(href)+'" aria-label="Quick read: '+esc(r.title)+'">Quick read</a>':'')+'</li>';
      }).join('');
      more.hidden=!cursor;
      if(results.length===50&&!cursor){const route=t.length===1&&t[0]==='news'?'news':t.length===1&&t[0]==='author'?'authors':'research';out.insertAdjacentHTML('beforeend','<li><a href="../'+route+'/?'+(route==='authors'?'aq':'q')+'='+encodeURIComponent(q)+'">Browse the full '+route+' collection with these keywords</a></li>');}
    }catch(_){if(mine===seq){st.textContent='Search is unavailable. Try again, or browse Research and Questions from the menu.';more.hidden=!cursor;}}
  }
  f.addEventListener('submit',e=>{e.preventDefault();clearTimeout(timer);run(true);});
  // with the one-box router on, Enter decides between search and ask, so typing waits for it
  f.q.addEventListener('input',()=>{++seq;clearTimeout(timer);kw='';if(f.hasAttribute('data-router'))return;timer=setTimeout(()=>run(true),250);});
  f.querySelectorAll('input[name=t]').forEach(x=>x.addEventListener('change',()=>{clearTimeout(timer);run(true);}));
  if(qsel)qsel.addEventListener('change',()=>{clearTimeout(timer);run(true);});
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
  var KIND = {paper: 'Research', news: 'News', claim: 'Debate', page: 'Guide', indicator: 'Indicator', author: 'Researcher'};
  var TYPES = {paper: 'Research', news: 'News & podcasts', author: 'Authors', claim: 'Questions'},
      REGIONS = {us: 'US', eu: 'EU', global: 'Global'},
      DEBATES = {productivity: 'Productivity', jobs: 'Jobs', inequality: 'Inequality', regulation: 'Regulation', pace: 'Pace'};
  var boxes = document.querySelectorAll('.ask');
  if (!boxes.length) return;
  fetch(API + '/api/ask/status').then(function(r){ return r.json(); }).then(function(d){
    if (d && d.enabled) boxes.forEach(setup);
  }).catch(function(){});

  function setup(box){
    var root = box.getAttribute('data-root') || '..', page = box.getAttribute('data-page') || '';
    var form = box.querySelector('form'), input = form && form.querySelector('input'),
        modes = document.querySelector('[data-ask-modes]');
    box.hidden = false;
    document.querySelectorAll('a[href="#ask"]').forEach(function(a){ a.hidden = false; });
    // /search/: one box, two clearly named modes. Search lists matching records;
    // Ask writes a cited answer. The mode sets the button, placeholder and help line.
    if (modes) setupModes(modes);
    if (box.hasAttribute('data-hero')) setupHero();
    if (form) form.addEventListener('submit', function(e){ e.preventDefault();
      var q = input.value.trim(); if (q.length >= 3) { ask(q, null); input.value = ''; } });

    // One box, two functions (Bob, 2026-10-31): Jev reads what the visitor
    // typed and says whether it is a keyword search, with which filters, or a
    // question for the guide (GET /api/route, convex/route.ts). If the router
    // is slow or down, a question mark or a question word decides.
    function guess(q){
      var w = q.trim().split(/\s+/).length;
      return w >= 3 && (/\?\s*$/.test(q) || (w >= 4 && /^(how|why|what|when|who|which|will|would|should|can|could|does|do|is|are|explain)\b/i.test(q.trim())))
        ? 'ask' : 'search';
    }
    function route(q){
      var t0 = Date.now(), ctl = window.AbortController ? new AbortController() : null,
          timer = setTimeout(function(){ ctl && ctl.abort(); }, 4000);
      return fetch(API + '/api/route?src=site&q=' + encodeURIComponent(q), ctl ? {signal: ctl.signal} : {})
        .then(function(r){ if (!r.ok) throw 0; return r.json(); })
        .catch(function(){ return {route: guess(q), query: q, keywords: q, filters: {}, by: 'browser'}; })
        .then(function(d){ clearTimeout(timer);
          track('routed_query', {route: d.route, by: d.by, ms: Date.now() - t0, page: page});
          return d; });
    }
    function filterText(f){
      var bits = [];
      if (f.kind === 'podcast') bits.push('Podcasts');
      else (f.type || []).forEach(function(t){ bits.push(TYPES[t] || t); });
      if (f.region) bits.push(REGIONS[f.region] || f.region);
      if (f.question) bits.push('the ' + (DEBATES[f.question] || f.question) + ' question');
      return bits.join(' · ');
    }
    function searchParams(d, via){
      var f = d.filters || {}, p = {q: d.query, mode: 'search', via: via || d.by || ''};
      if (d.keywords && d.keywords !== d.query) p.kw = d.keywords;
      if (f.type && f.type.length) p.type = f.type.join(',');
      if (f.region) p.region = f.region;
      if (f.kind) p.kind = f.kind;
      if (f.question) p.question = f.question;
      return p;
    }
    // the line that says how the box read the query, with the one-click switch
    function showNote(mode, d, onSwitch){
      var note = document.getElementById('route-note'); if (!note) return;
      var f = filterText((d && d.filters) || {}), html;
      if (mode === 'ask') html = 'Read as a question, so the guide answers it. ';
      else html = 'Read as a keyword search' + (d && d.keywords && d.keywords !== d.query ? ' for “' + esc(d.keywords) + '”' : '')
        + (f ? ', showing ' + esc(f) : '') + '. ';
      html += '<button type="button" class="linkish" data-switch>' + (mode === 'ask' ? 'Search by keyword instead' : 'Ask the guide instead') + '</button>';
      if (mode === 'search' && f) html += ' <button type="button" class="linkish" data-clear>Show everything</button>';
      note.innerHTML = html; note.hidden = false;
      note.onclick = function(e){
        var b = e.target.closest('button'); if (!b) return;
        if (b.hasAttribute('data-switch')) { track('switched_search_mode', {mode: mode === 'ask' ? 'search' : 'ask', from: 'route_note', page: page}); onSwitch(mode === 'ask' ? 'search' : 'ask', false); }
        else if (b.hasAttribute('data-clear')) { track('cleared_route_filters', {page: page}); onSwitch('search', true); }
      };
    }

    // Home: the hero box takes anything. A question is answered here; a
    // keyword search opens /search/ with the filters Jev picked. Without the
    // backend or JavaScript it stays the plain search form that opens /search/.
    function setupHero(){
      var hf = document.querySelector('.ux-search'); if (!hf) return;
      var hq = hf.querySelector('input'), go = hf.querySelector('button[type=submit]'),
          lbl = hf.querySelector('label');
      hf.setAttribute('data-ask', 'on');
      if (lbl) lbl.textContent = 'Ask a question or search by keyword';
      hq.type = 'text'; hq.maxLength = 400; hq.name = '';
      hq.placeholder = 'e.g. How much will AI add to growth? or Acemoglu';
      hq.setAttribute('aria-label', 'Ask a question or search'); hq.removeAttribute('aria-describedby');
      go.textContent = 'Go';
      function toSearch(d, via){ location.href = root + '/search/?' + new URLSearchParams(searchParams(d, via)); }
      hf.addEventListener('submit', function(e){ e.preventDefault(); e.stopImmediatePropagation();
        var v = hq.value.trim(); if (v.length < 2) return;
        go.disabled = true;
        route(v).then(function(d){
          go.disabled = false;
          if (d.route !== 'ask') return toSearch(d);
          hq.blur(); ask(v, null);
          showNote('ask', d, function(){ toSearch({query: v, keywords: d.keywords, filters: d.filters}, 'switch'); });
        });
      }, true);
    }

    // /search/: the same one box. Enter routes the query; the route note
    // says which way it went and switches with one click (no mode buttons).
    function setupModes(modes){
      var sf = document.getElementById(modes.getAttribute('data-ask-modes')),
          q = sf.querySelector('input[name=q]'), go = sf.querySelector('button[type=submit]'),
          help = document.getElementById('mode-help'), hide = document.querySelectorAll('[data-search-only]'),
          last = null;
      sf.setAttribute('data-router', 'on');
      go.textContent = 'Go';
      q.placeholder = 'A question, or keywords, e.g. Acemoglu';
      q.setAttribute('aria-label', 'Ask a question or search');
      help.textContent = 'Type keywords to find papers, news and researchers, or a full question for a short answer that cites its sources.';
      var sub = document.querySelector('.search-page .sub');
      if (sub) sub.textContent = 'One box: keywords find the published papers, news, researchers and debates; '
        + 'a question gets a short AI-written answer from the guide, citing what it used.';
      function set(mode){
        sf.setAttribute('data-mode', mode);
        hide.forEach(function(el){ el.hidden = mode === 'ask'; });
        box.querySelector('.ask-out').hidden = mode !== 'ask';
      }
      function go_(mode, d, plain){
        var v = q.value.trim();
        if (!d || d.query !== v) d = {query: v, keywords: v, filters: {}, by: 'switch'};
        if (plain) d = {query: d.query, keywords: d.query, filters: {}, by: d.by};
        last = d; set(mode);
        showNote(mode, d, function(m, clear){ go_(m, last, clear); });
        if (mode === 'ask') {
          var u = new URL(location.href); ['kw', 'type', 'region', 'kind', 'question', 'via'].forEach(function(k){ u.searchParams.delete(k); });
          u.searchParams.set('q', v); u.searchParams.set('mode', 'ask'); history.replaceState(null, '', u);
          if (v.length >= 3) ask(v, null);
        } else if (window.__guideSearch) window.__guideSearch(searchParams(d));
      }
      sf.addEventListener('submit', function(e){
        e.preventDefault(); e.stopImmediatePropagation();
        var v = q.value.trim(); if (v.length < 2) return;
        go.disabled = true;
        route(v).then(function(d){ go.disabled = false; go_(d.route === 'ask' ? 'ask' : 'search', d, false); });
      }, true);
      // arriving from home (mode=search&via=…) or a shared link: show how it was read
      var p = new URLSearchParams(location.search), m0 = p.get('mode') === 'ask' ? 'ask' : 'search';
      set(m0);
      if (p.get('q')) {
        last = {query: p.get('q'), keywords: p.get('kw') || p.get('q'), by: p.get('via') || '',
          filters: {type: p.get('type') ? p.get('type').split(',') : null, region: p.get('region') || '', kind: p.get('kind') || '', question: p.get('question') || ''}};
        if (p.get('via') || m0 === 'ask') showNote(m0, last, function(m, clear){ go_(m, last, clear); });
        if (m0 === 'ask' && p.get('q').length >= 3) ask(p.get('q'), null);
      }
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
          ans.innerHTML = blocks(raw.replace(/\[[PNDSIR]-[a-z0-9,; PNDSIR-]*\]?/g, ''), null, function(x){ return x; });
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
        var ns = srcs.length;
        status.innerHTML = '<a class="ai-chip" href="' + root + '/about/">AI-written</a> answer from '
          + ns + (ns === 1 ? ' source' : ' sources') + ' in this guide. Check the sources.';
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
            + e.turnsLeft + ' left)"><button type="submit" class="btn primary">Ask</button>';
          f.addEventListener('submit', function(ev){ ev.preventDefault(); var q = f.querySelector('input').value.trim();
            if (q.length >= 3) { f.remove(); ask(q, e.thread); } });
          turn.appendChild(f);
        }
      }
    }
  }
})();
"""


def ask_html(root, page="", modes_for="", hero=False):
    """The Ask the guide box: hidden until the backend reports it's enabled,
    so pages read the same with it switched off or without JavaScript."""
    if not BACKEND_URL:
        return ""
    if hero:  # home: the hero search form asks; this holds the help line and answer
        return (f'<section class="ask ask-hero" id="ask" hidden data-hero data-root="{root}" '
                f'data-page="{esc(page)}">'
                '<p class="small muted route-note" id="route-note" role="status" hidden></p>'
                f'<div class="ask-out"></div></section>'
                f'<script>{ASK_JS.replace("%s", json.dumps(BACKEND_URL), 1)}</script>')
    # on /search/ the page's own box asks (modes_for = the search form's id)
    form = ("" if modes_for else
            '<form><input type="text" maxlength="400" aria-label="Ask a question about this debate" '
            'placeholder="Type a full question"><button type="submit" class="btn primary">Ask</button></form>')
    intro = ("" if modes_for else
             '<h2>Ask the guide</h2><p class="small muted">Type a question and get a short AI-written answer '
             'that cites the papers and news it used. It covers the five debate questions only. To find '
             f'papers or news by keyword, <a href="{root}/search/">search</a> instead.</p>')
    return (f'<section class="ask" id="ask" hidden data-root="{root}" data-page="{esc(page)}">{intro}{form}'
            f'<div class="ask-out"></div></section>'
            f'<script>{ASK_JS.replace("%s", json.dumps(BACKEND_URL), 1)}</script>')


def build_search():
    """/search/: one box over papers, news, authors and the debate, answered
    live by the Convex backend's full-text index (published content only)."""
    if not BACKEND_URL:
        d = OUT / "search"
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(page("Search · AI Fault Line", "", '<h1>Search the guide</h1>' + ux.search_html() + '<p><a href="../research/">Browse research</a> · <a href="../authors/">Browse researchers</a></p>'), encoding="utf-8")
        return
    d = OUT / "search"
    d.mkdir(parents=True, exist_ok=True)
    boxes = "".join(
        f'<label><input type="checkbox" name="t" value="{v}" checked> {lbl}</label>'
        for v, lbl in (("paper", "Research"), ("news", "News &amp; podcasts"),
                       ("author", "Authors"), ("claim", "Questions")))
    boxes += ('<label class="qsel">Debate question <select name="question"><option value="">All</option>'
              + "".join(f'<option value="{k}">{lbl}</option>' for k, lbl in (
                  ("productivity", "Productivity"), ("jobs", "Jobs"), ("inequality", "Inequality"),
                  ("regulation", "Regulation"), ("pace", "Pace"))) + '</select></label>')
    body = f"""<div class="search-page">
<h1>Search</h1>
<p class="sub">Every published paper, news item, podcast episode, researcher profile and debate
claim on the site.</p>
<div data-ask-modes="sf" hidden></div>
<form id="sf" role="search" action="./">
<label for="guide-search">Search the guide</label><input id="guide-search" type="search" name="q" aria-label="Search" placeholder="Keywords, e.g. productivity call centers">
<button type="submit">Search</button>
<p class="small muted mode-help" id="mode-help">Search across the published collection.</p>
<div class="filters" data-search-only>{boxes}</div>
</form>
<p class="small muted route-note" id="route-note" role="status" hidden></p>
{ask_html("..", "search", "sf")}
<p class="small muted" id="st" role="status" data-search-only></p>
<ol id="results" data-search-only></ol>
<noscript><p>Search needs JavaScript. Browse <a href="../research/">research</a>,
<a href="../news/">news</a> and <a href="../authors/">authors</a> instead.</p></noscript>
<p class="small muted" data-search-only>Agents can use the same search through the
<a href="../data/api/">API and MCP server</a>.</p>
</div>
<script>{LIST_JS}{SEARCH_JS % json.dumps(BACKEND_URL)}</script>"""
    (d / "index.html").write_text(page("Search · AI Fault Line", "search", body),
                                  encoding="utf-8")


# The MCP tools as convex/mcp.ts (TOOLS) defines them; keep the two in step.
AGENT_TOOLS = [
    ("search", "query (required); types: paper, news, author, claim, page, indicator; limit 1–50",
     "Full-text search over papers, news and podcasts, researcher profiles, the five claims, "
     "the text of every page and the AI economic indicators."),
    ("get_paper", "id (required): a paper key from search, or its site slug",
     "Bibliographic data, abstract, AI-written summary and explainer when there is one."),
    ("get_author", "id (required), e.g. daron-acemoglu",
     "Role, documented-facts-only bio with sources, links, and documented positions with evidence."),
    ("list_claims", "none",
     "The five debate claims with how many coded researchers agree, are mixed or disagree."),
    ("get_claim", "id (required): productivity, jobs, inequality, regulation or pace",
     "The claim, its state-of-the-debate note with sources, and the coded positions."),
    ("list_recent_news", "kind: article or podcast; topic; region (e.g. US, EU); limit 1–50",
     "The newest published news articles and podcast episodes."),
    ("get_page", "path (required), e.g. /debate/jobs/ or /essentials/inequality/",
     "The full text of any page: why experts disagree, Essentials, researcher and source pages, dashboards."),
    ("list_indicators", "region: NL, EU, US or another country code; kind: series, canary or evidence",
     "The AI economic indicators for the Netherlands, the EU and the US, latest values and tests."),
    ("get_indicator", "id (required), e.g. NL.canary_tier.Y15-24.high",
     "One indicator series with every observation, or one transformation test."),
    ("get_letter", "none", "The wemustactnow.ai letter: verbatim text and a labeled AI summary."),
]

AGENT_ENDPOINTS = [
    ("/api/search?q=…", "type (paper,news,author,claim), limit, theme, topic, region, kind",
     "Search everything published"),
    ("/api/papers", "limit", "Published papers, newest first"),
    ("/api/papers/{id}", "", "One paper by key or slug"),
    ("/api/news", "limit, kind, topic, region", "Published news and podcast episodes"),
    ("/api/authors", "", "Every profiled researcher"),
    ("/api/authors/{id}", "", "One profile with documented positions"),
    ("/api/claims", "", "The five debate claims with stance counts"),
    ("/api/claims/{id}", "", "One claim with its note and coded positions"),
    ("/api/indicators", "region, kind", "The AI economic indicators: series, canary lines, transformation tests"),
    ("/api/indicators/{id}", "", "One indicator with every observation"),
    ("/api/page?path=…", "path, e.g. /debate/jobs/", "The full text of any published page, as markdown"),
    ("/api/letter", "", "The open letter"),
    ("/api/status", "", "Record counts and the time of the last sync, per table"),
    ("/export/", "", "The CSV and JSON downloads: files, record counts, sizes, build time"),
]


def build_agents():
    """/data/api/: how an AI agent or developer connects to the MCP server and
    the JSON API (was /agents/, which redirects here). Every snippet here was
    run against the live backend."""
    if not BACKEND_URL:
        return
    mcp = f"{BACKEND_URL}/mcp"
    cfg = esc(json.dumps({"mcpServers": {"ai-fault-line": {"url": mcp}}}, indent=2))
    cfg_vscode = esc(json.dumps({"servers": {"ai-fault-line": {"type": "http", "url": mcp}}}, indent=2))
    cfg_bridge = esc(json.dumps({"mcpServers": {"ai-fault-line": {
        "command": "npx", "args": ["-y", "mcp-remote", mcp]}}}, indent=2))
    tools = "".join(
        f"<tr><td class=\"nowrap\"><code>{n}</code></td><td>{esc(a)}</td><td>{esc(d)}</td></tr>"
        for n, a, d in AGENT_TOOLS)
    eps = "".join(
        f"<tr><td class=\"nowrap\"><code>{esc(e)}</code></td><td>{esc(q) or '—'}</td><td>{esc(d)}</td></tr>"
        for e, q, d in AGENT_ENDPOINTS)
    d = OUT / "data" / "api"
    d.mkdir(parents=True, exist_ok=True)
    body = f"""<h1>API &amp; MCP</h1>
<p class="sub">Everything published in this guide can be read by an AI agent or a program: the
same papers, news, researcher profiles and debate claims, with the same sources and AI-written
labels. It is read-only, free, and needs no key or account.</p>

<h2>Connect over MCP</h2>
<p>The guide runs a <a href="https://modelcontextprotocol.io">Model Context Protocol</a>
server. Any MCP client can add it by URL:</p>
<pre class="code"><code>{esc(mcp)}</code></pre>
<p class="small muted">Streamable HTTP transport, stateless, no sign-in.</p>

<h3>Claude Code</h3>
<pre class="code"><code>claude mcp add --transport http ai-fault-line {esc(mcp)}</code></pre>

<h3>Claude (claude.ai and the desktop app)</h3>
<p>Open Settings, then Connectors, choose <em>Add custom connector</em>, and paste the URL
above. Leave the authentication fields empty.</p>

<h3>Cursor, Windsurf and other clients that take a URL</h3>
<pre class="code"><code>{cfg}</code></pre>

<h3>VS Code</h3>
<p class="small">In <code>.vscode/mcp.json</code>:</p>
<pre class="code"><code>{cfg_vscode}</code></pre>

<h3>Clients that only run local servers</h3>
<p class="small">Bridge the URL with <code>mcp-remote</code> (needs Node.js):</p>
<pre class="code"><code>{cfg_bridge}</code></pre>

<h2>Tools</h2>
<div class="table-scroll"><table class="db">
<thead><tr><th>Tool</th><th>Arguments</th><th>Returns</th></tr></thead>
<tbody>{tools}</tbody></table></div>
<p class="small">Results are JSON. A typical session searches first, then fetches the full
record with <code>get_paper</code>, <code>get_author</code> or <code>get_claim</code>.</p>

<h2>JSON API</h2>
<p>The same content over plain HTTP GET, at <code>{esc(BACKEND_URL)}</code>. There is an
<a href="{BACKEND_URL}/api/openapi.json">OpenAPI description</a>, and CORS is open, so it
works from a browser too.</p>
<div class="table-scroll"><table class="db">
<thead><tr><th>Endpoint</th><th>Parameters</th><th>What it returns</th></tr></thead>
<tbody>{eps}</tbody></table></div>
<pre class="code"><code>curl "{esc(BACKEND_URL)}/api/search?q=productivity&amp;type=paper,claim&amp;limit=5"</code></pre>

<h2>Calling the MCP server by hand</h2>
<p class="small">Each request is one JSON-RPC message in a POST:</p>
<pre class="code"><code>curl {esc(mcp)} \\
  -H "Content-Type: application/json" \\
  -H "Accept: application/json, text/event-stream" \\
  -d '{{"jsonrpc":"2.0","id":1,"method":"tools/call",
       "params":{{"name":"get_claim","arguments":{{"id":"jobs"}}}}}}'</code></pre>

<h2>Using what you get</h2>
<p>Summaries, explainers, claim notes and researcher bios are AI-written; each record says so
in its <code>labels</code>. Researcher positions are documented positions with citations, not
characterizations. When you quote the guide, keep the source links, say where text is
AI-written, and give stance counts with their denominator (“n of N coded researchers”). The scores used to curate the collection are internal and not exposed.</p>
<p class="small">A plain-text overview for crawlers and language models is at
<a href="../../llms.txt">llms.txt</a>. Calls are logged anonymously to see which tools are
used (<a href="../../about/#analytics">usage statistics</a>). Whole-collection CSV and JSON
files are on <a href="../">Download</a>.</p>"""
    (d / "index.html").write_text(page("API & MCP · AI Fault Line", "data/api", body, root="../.."),
                                  encoding="utf-8")


# Redirect pages and held-paper stubs (meta refresh / noindex) stay out of the sitemap.
SITEMAP_SKIP_RE = re.compile(r'http-equiv="refresh"|name="robots" content="noindex"')


# Content Signals (contentsignals.org) in every robots.txt group: appear in
# search and in AI answers, opt out of model training (Bob, 2026-11-01).
CONTENT_SIGNAL = "search=yes, ai-input=yes, ai-train=no"

# AI crawlers named in robots.txt, each allowed to fetch everything (Bob,
# 2026-11-01: the guide is meant to be read and cited by AI assistants); the
# ai-train=no signal states the training preference. To block training
# crawlers outright, give the training group "Disallow: /".
AI_CRAWLERS = [
    ("AI search crawlers (pages AI assistants cite in answers)",
     ["OAI-SearchBot", "Claude-SearchBot", "PerplexityBot"]),
    ("AI training crawlers",
     ["GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended", "CCBot",
      "Bytespider", "Amazonbot", "Claude-Web"]),
    ("Fetches made when a user asks an assistant",
     ["ChatGPT-User", "Claude-User", "Perplexity-User"]),
]


def build_robots_and_sitemap():
    """/robots.txt (RFC 9309, with Content Signals) and /sitemap.xml
    (sitemaps.org), rebuilt every
    build from the pages actually written, so published and removed content
    is always current. The site is meant to be read by agents too (llms.txt,
    API, MCP), so every crawler, AI crawlers included, may read every page.
    /paper/ is listed from its placeholder; the Quarto step later fills it."""
    site = _url_env("SITE_URL", "https://aifaultline.com")
    urls = []
    for f in sorted(OUT.rglob("index.html")):
        head = f.read_text(encoding="utf-8", errors="ignore")[:4000]
        if SITEMAP_SKIP_RE.search(head):
            continue
        rel = f.parent.relative_to(OUT).as_posix()
        urls.append(f"{site}/" if rel == "." else f"{site}/{urllib.parse.quote(rel)}/")
        agent_md.write_page(f, urls[-1])  # index.md for agents (Accept: text/markdown)
    body = "".join(f"  <url><loc>{html.escape(u)}</loc></url>\n" for u in urls)
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{body}</urlset>\n", encoding="utf-8")
    groups = "".join(
        f"# {label}\n" + "".join(f"User-agent: {b}\n" for b in bots)
        + f"Content-Signal: {CONTENT_SIGNAL}\nAllow: /\n\n"
        for label, bots in AI_CRAWLERS)
    (OUT / "robots.txt").write_text(
        "# AI Fault Line: a field guide to the debate on AI's economic impact.\n"
        "# Every page is public and may be read by search engines and AI agents.\n"
        f"# Agent map: {site}/llms.txt\n\n"
        f"{groups}"
        f"# Everyone else\nUser-agent: *\nContent-Signal: {CONTENT_SIGNAL}\nAllow: /\n\n"
        f"Sitemap: {site}/sitemap.xml\n", encoding="utf-8")
    return urls


def build_llms():
    """/llms.txt: a plain-text map of the site and its agent interfaces."""
    if not BACKEND_URL:
        return
    site = _url_env("SITE_URL", "https://aifaultline.com")
    tools = "\n".join(f"  - {n}({a}): {d}" for n, a, d in AGENT_TOOLS)
    eps = "\n".join(f"  - GET {BACKEND_URL}{e}" + (f" [{q}]" if q else "") + f": {d}"
                     for e, q, d in AGENT_ENDPOINTS)
    exports = "\n".join(f"  - {BACKEND_URL}/export/{f}: {what}, {desc}" for f, what, desc in EXPORTS)
    (OUT / "llms.txt").write_text(f"""# AI Fault Line: a field guide

> A neutral, evidence-cited learning resource about the debate on AI's economic impact,
> around the wemustactnow.ai open letter. Neutral on the debate itself, opinionated only
> about curation. Summaries, explainers, claim notes and researcher bios are AI-written
> and labeled; researcher positions are documented positions with citations. When you
> quote this content, keep its source links, say where it is AI-written, and report
> stance counts with their denominator.

## Agent interfaces (read-only, no key)

- MCP server (streamable HTTP, stateless): {BACKEND_URL}/mcp
  Claude Code: claude mcp add --transport http ai-fault-line {BACKEND_URL}/mcp
{tools}
- JSON API: {BACKEND_URL}/api/openapi.json
{eps}
- Setup for other clients: {site}/data/api/
- Downloads, rebuilt daily (published records only):
{exports}

## Pages

- [Home]({site}/): the five debate questions (productivity, jobs, inequality, regulation, pace), each with its own page under {site}/debate/<question>/
- [Research]({site}/research/): the curated paper library, one overview page per paper
- [Authors]({site}/authors/): researcher profiles and the co-authorship network
- [News]({site}/news/): curated news and podcast episodes
- [Sources]({site}/sources/): every research and news item grouped by who published it
- [About]({site}/about/): the letter, methods and AI-labeling rules
- [Data]({site}/data/): CSV and JSON downloads of the annotated papers and researchers
- [API & MCP]({site}/data/api/): MCP and API setup, tools and endpoints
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
    all_papers, all_news = papers, news   # full stores, for a preview edition
    news_published = news_assess.published_keys(news)
    news = [a for a in news if a.get("key") in news_published]
    graph = datastore.read_json(ROOT / "network" / "graph.json")
    if graph:  # recompute every build (<1 s) so the stats always match the graph
        per_node, graph["netstats"] = graph_stats.compute(graph["nodes"], graph["links"])
        graph_stats.match_labels(graph["netstats"], per_node, graph_stats.load_labels())
        for n in graph["nodes"]:
            n.update(per_node[n["id"]])
        net_fields.node_fields(graph["nodes"])  # economist / computer scientist / other

    # papers_by_key resolves {"paper_key": ...} citations from both stores
    works = load_optional_jsonl(ROOT / "network" / "data" / "works.jsonl")
    papers_by_key = {w.get("key"): w for w in works if w.get("key")}
    papers_by_key.update({p.get("key"): p for p in papers if p.get("key")})

    cdata = ROOT / "content" / "data"
    claim_notes = latest_by(load_optional_jsonl(cdata / "claim_notes.jsonl"), "claim")
    crux_notes = latest_by(load_optional_jsonl(cdata / "crux_notes.jsonl"), "claim")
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
    # each paper's coded assumptions and Claude screen, for "Why they disagree"
    import assumptions as assumptions_mod
    sys.path.insert(0, str(ROOT / "content" / "scripts"))
    import debate
    assumption_ctx = {"coded": assumptions_mod.coded() if crux_notes else {},
                      "screens": debate.latest_scoped(
                          load_optional_jsonl(ROOT / "research" / "data" / "paper_screens.jsonl"))}
    papers = [p for p in papers if p.get("key") in published]
    # each published paper's coded arguments per question, for "The main arguments"
    arg_recs = arguments_mod.load()
    arg_ctx = {q: arguments_mod.by_question(q, arg_recs, published) for q in arguments_mod.ARGUMENTS}
    project_refs = build_project_refs(claim_notes, stance_latest, evidence_rows, graph)

    PAPER_HREF.update({k: f"research/p/{slugs[k]}/" for k in published if k in slugs})
    PAPER_TITLE.update({p["key"]: p.get("title") or "" for p in papers if p.get("key") in published})
    ITEM_SOURCE.update(item_sources(papers, news))
    ux.configure(papers, news, graph, people, stance_latest, claim_notes, paper_explainers, slugs, papers_by_key, evidence_rows, CLAIM_QUESTIONS, api=BACKEND_URL)
    light_authors = plan_author_pages(papers, people, graph)
    mentions, news_by_path, news_by_paper = news_mentions(news, papers, graph)
    build_research(papers, slugs, arg_ctx)
    if news:
        build_news(news, mentions)
    build_sources(papers, news, slugs)
    build_about(sigs)
    blend = None
    if graph:  # economist x computer scientist papers among the published ones
        blend = net_fields.blended(published)
        by_key = {p["key"]: p for p in papers}
        blend["papers"] = sorted(
            ({**b, "title": by_key[b["key"]].get("title") or "",
              "date": by_key[b["key"]].get("date") or "",
              "href": f'research/p/{slugs[b["key"]]}/'}
             for b in blend["papers"] if b["key"] in by_key and b["key"] in slugs),
            key=lambda b: b["date"], reverse=True)
    build_authors(people, graph, stance_latest, papers, papers_by_key, news, blend, news_by_path)
    build_light_author_pages(light_authors, papers, news_by_path)
    ess_blocks = build_essentials(load_essentials(), essentials_ctx(
        papers, slugs, people, stance_latest, datapoint_records, paper_stances, papers_by_key, news))
    build_debate(claim_notes, stance_latest, graph, papers, papers_by_key, evidence_rows, slugs,
                 datapoint_records, paper_stances, ess_blocks, crux_notes, assumption_ctx, arg_ctx,
                 {**paper_map_mod.load(), "_labels": paper_map_mod.load_labels()})
    build_paper_pages(papers, slugs, paper_explainers, project_refs, paper_stances, news_by_paper, arg_ctx)
    build_held_paper_stubs(slugs, published)
    build_paper_placeholder()
    build_data()
    indicators_page.build(page, OUT, esc)
    today_ed = build_today(load_editions(all_papers, all_news), papers, news, slugs,
                           datapoint_records, paper_stances)
    build_index(papers, news, graph, claim_notes, stance_latest, slugs, crux_notes, today_ed)
    build_search()
    build_agents()
    build_llms()
    build_redirects()
    build_robots_and_sitemap()
    shutil.copyfile(Path(__file__).parent / "og.png", OUT / "og.png")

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
