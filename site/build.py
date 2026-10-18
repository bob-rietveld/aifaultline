#!/usr/bin/env python3
"""Build the GitHub Pages site into _site/.

Stdlib only — no dependencies. Reads the data stores (signatures, papers,
news, network graph, editorial content) and emits a static field-guide site:

  _site/
    index.html            landing page (persona entries + debate at a glance)
    start/                per-persona learning paths
    learn/                explainers + glossary
    debate/               one page per debate claim + state of the debate
    people/               thought-leader profiles
    briefing/             weekly briefings
    letter/               the open letter, annotated
    about/                methods, AI-labeling and editorial rules
    dashboard/ signatures/ research/ network/ news/ digests/  data views
    data/                 raw database downloads (jsonl/json/csv) + docs
"""
import csv
import hashlib
import html
import io
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"

# the paper decision models (validity / usefulness) live with the research
# pipeline; the site renders them, it doesn't re-implement them
sys.path.insert(0, str(ROOT / "research" / "scripts"))
import assess  # noqa: E402

esc = html.escape


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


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

# Same token set as report/index.html so the whole site reads as one system.
BASE_CSS = """
:root {
  color-scheme: light;
  --surface-1:#fcfcfb; --page:#f9f9f7;
  --ink-1:#0b0b0b; --ink-2:#52514e; --ink-3:#898781;
  --grid:#e1e0d9; --border:rgba(11,11,11,0.10);
  --accent:#2a78d6; --accent-soft:rgba(42,120,214,0.16);
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    color-scheme: dark;
    --surface-1:#1a1a19; --page:#0d0d0d;
    --ink-1:#ffffff; --ink-2:#c3c2b7; --ink-3:#898781;
    --grid:#2c2c2a; --border:rgba(255,255,255,0.10);
    --accent:#3987e5; --accent-soft:rgba(57,135,229,0.22);
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --surface-1:#1a1a19; --page:#0d0d0d;
  --ink-1:#ffffff; --ink-2:#c3c2b7; --ink-3:#898781;
  --grid:#2c2c2a; --border:rgba(255,255,255,0.10);
  --accent:#3987e5; --accent-soft:rgba(57,135,229,0.22);
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--page); color: var(--ink-1);
  font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
  font-size: 15px; line-height: 1.55;
}
.wrap { max-width: 960px; margin: 0 auto; padding: 0 16px; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
a, code { overflow-wrap: anywhere; }
.md, .paper, .card .d, table.db td { overflow-wrap: break-word; }
h1 { font-size: 24px; margin: 28px 0 6px; }
h2 { font-size: 18px; margin: 32px 0 10px; }
.sub { color: var(--ink-2); margin: 0 0 20px; font-size: 14px; }
.muted { color: var(--ink-3); }
.small { font-size: 13px; }

.site-nav { border-bottom: 1px solid var(--border); background: var(--surface-1); }
.site-nav .row { max-width: 960px; margin: 0 auto; padding: 10px 16px;
  display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.site-nav .brand { font-weight: 650; color: var(--ink-1); font-size: 15px; }
.site-nav a.item { color: var(--ink-2); font-size: 14px; padding: 2px 0; }
.site-nav a.item:hover { color: var(--ink-1); text-decoration: none; }
.site-nav a.item.on { color: var(--ink-1); font-weight: 600;
  box-shadow: inset 0 -2px 0 var(--accent); }
.site-nav .theme-btn { margin-left: auto; cursor: pointer; border: 1px solid var(--border);
  background: transparent; color: var(--ink-2); border-radius: 6px;
  padding: 3px 9px; font-size: 13px; font-family: inherit; }
.site-nav .theme-btn:hover { color: var(--ink-1); }
.site-nav .nav-toggle { display: none; cursor: pointer; border: 1px solid var(--border);
  background: transparent; color: var(--ink-2); border-radius: 6px;
  padding: 3px 9px; font-size: 13px; font-family: inherit; }
.site-nav .nav-toggle:hover { color: var(--ink-1); }
.site-nav .items { display: contents; }
@media (max-width: 980px) {
  .site-nav .nav-toggle { display: inline-block; margin-left: auto; }
  .site-nav .theme-btn { margin-left: 0; }
  .site-nav .items { display: none; order: 10; flex: 1 0 100%;
    flex-direction: column; gap: 2px; margin-top: 8px; padding: 6px 0 4px;
    border-top: 1px solid var(--border); }
  .site-nav.open .items { display: flex; }
  .site-nav .items a.item { padding: 9px 8px; font-size: 15px; border-radius: 6px; }
  .site-nav .items a.item.on { box-shadow: none; background: var(--accent-soft);
    border-left: 3px solid var(--accent); }
}
@media (max-width: 480px) {
  .site-nav .bt { display: none; }
}

.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px; margin: 18px 0; }
.tile { background: var(--surface-1); border: 1px solid var(--border);
  border-radius: 10px; padding: 14px 16px; }
.tile .label { font-size: 12px; color: var(--ink-3); text-transform: uppercase;
  letter-spacing: 0.04em; margin-bottom: 4px; }
.tile .value { font-size: 30px; font-weight: 650; line-height: 1.1;
  font-variant-numeric: tabular-nums; }
.tile .ctx { font-size: 12.5px; color: var(--ink-2); margin-top: 4px; }

.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 12px; margin: 16px 0; }
.card { display: block; background: var(--surface-1); border: 1px solid var(--border);
  border-radius: 10px; padding: 16px; color: inherit; }
.card:hover { border-color: var(--accent); text-decoration: none; }
.card .t { font-weight: 650; margin-bottom: 4px; color: var(--ink-1); }
.card .d { font-size: 13.5px; color: var(--ink-2); }

.controls { display: flex; gap: 8px; flex-wrap: wrap; align-items: center;
  margin: 16px 0 12px; }
.controls input[type=search], .controls select {
  font: inherit; font-size: 14px; color: var(--ink-1);
  background: var(--surface-1); border: 1px solid var(--grid);
  border-radius: 8px; padding: 6px 10px; }
.controls input[type=search] { flex: 1 1 220px; min-width: 180px; }
.controls label.chk { font-size: 13.5px; color: var(--ink-2); display: inline-flex;
  align-items: center; gap: 5px; }
.count-line { font-size: 13px; color: var(--ink-3); margin: 0 0 10px; }

table.db { width: 100%; border-collapse: collapse; font-size: 13.5px; }
table.db th { text-align: left; font-size: 12px; color: var(--ink-3);
  text-transform: uppercase; letter-spacing: 0.03em; font-weight: 600;
  padding: 6px 10px 6px 0; border-bottom: 1px solid var(--grid); white-space: nowrap; }
table.db td { padding: 6px 10px 6px 0; border-bottom: 1px solid var(--grid);
  vertical-align: top; }
table.db td.nowrap { white-space: nowrap; }
.table-scroll { overflow-x: auto; }

.badge { display: inline-block; font-size: 11.5px; padding: 1px 7px;
  border-radius: 99px; background: var(--accent-soft); color: var(--ink-1);
  white-space: nowrap; }
.badge.gray { background: transparent; border: 1px solid var(--grid); color: var(--ink-2); }

.btn { font: inherit; font-size: 13.5px; cursor: pointer; color: var(--ink-1);
  background: var(--surface-1); border: 1px solid var(--grid); border-radius: 8px;
  padding: 7px 14px; margin: 14px 0; }
.btn:hover { border-color: var(--accent); }

.paper { background: var(--surface-1); border: 1px solid var(--border);
  border-radius: 10px; padding: 13px 16px; margin: 0 0 10px; }
.paper .t { font-weight: 600; font-size: 15px; }
.paper .meta { font-size: 13px; color: var(--ink-2); margin: 3px 0 6px; }
.paper details { font-size: 13.5px; color: var(--ink-2); }
.paper details summary { cursor: pointer; color: var(--ink-3); font-size: 12.5px; }
.paper details p { margin: 6px 0 0; }

.md blockquote { margin: 8px 0 16px; padding: 2px 14px; border-left: 3px solid var(--grid);
  color: var(--ink-2); font-size: 14px; }
.md h1 { font-size: 22px; }
.md h2 { border-bottom: 1px solid var(--grid); padding-bottom: 4px; }
.md h4 { margin: 20px 0 2px; font-size: 15px; }
.md p { margin: 6px 0; }
.md hr { border: 0; border-top: 1px solid var(--grid); margin: 20px 0; }

footer { margin: 48px 0 32px; padding-top: 14px; border-top: 1px solid var(--grid);
  font-size: 12.5px; color: var(--ink-3); }

:root { --agree:#1c5cab; --disagree:#b3261e; --mixed:#8a6d1f; --unknown:#a5a49d; }
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    --agree:#4a90e8; --disagree:#e05a58; --mixed:#c9a53a; --unknown:#6b6a64; }
}
:root[data-theme="dark"] { --agree:#4a90e8; --disagree:#e05a58; --mixed:#c9a53a; --unknown:#6b6a64; }

.ai-chip { display: inline-block; font-size: 11px; padding: 1px 7px; border-radius: 99px;
  border: 1px dashed var(--grid); color: var(--ink-3); white-space: nowrap;
  vertical-align: 2px; }
.ai-chip:hover { color: var(--ink-1); text-decoration: none; border-color: var(--accent); }

.stance-badge { display: inline-block; font-size: 11.5px; font-weight: 600;
  padding: 1px 8px; border-radius: 99px; color: #fff; white-space: nowrap; }
.stance-badge.agree, .stance-badge.lean_agree { background: var(--agree); }
.stance-badge.disagree, .stance-badge.lean_disagree { background: var(--disagree); }
.stance-badge.mixed { background: var(--mixed); }
.stance-badge.unknown { background: var(--unknown); }

.keyfact { background: var(--surface-1); border: 1px solid var(--border);
  border-left: 3px solid var(--accent); border-radius: 10px; padding: 12px 16px; }
.keyfact .num { font-size: 24px; font-weight: 650; font-variant-numeric: tabular-nums; }
.keyfact .what { font-size: 12.5px; color: var(--ink-2); margin-top: 2px; }
.keyfacts { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 10px; margin: 14px 0; }

.path-step { display: flex; gap: 14px; background: var(--surface-1);
  border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px;
  margin: 0 0 10px; }
.path-step .n { flex: 0 0 auto; width: 28px; height: 28px; border-radius: 50%;
  background: var(--accent-soft); color: var(--ink-1); font-weight: 650;
  display: flex; align-items: center; justify-content: center; font-size: 14px; }
.path-step .t { font-weight: 650; }
.path-step .why { font-size: 13.5px; color: var(--ink-2); margin-top: 2px; }
.path-step .min { font-size: 12px; color: var(--ink-3); margin-top: 3px; }
.path-step details { font-size: 13.5px; color: var(--ink-2); margin-top: 6px; }
.path-step details summary { cursor: pointer; color: var(--ink-3); font-size: 12.5px; }

.storyboard .path-step { margin-bottom: 0; }
.storyboard .connector { width: 2px; height: 14px; margin-left: 29px;
  background: var(--grid); }
.venue-note { font-size: 13px; color: var(--ink-2); background: var(--surface-1);
  border: 1px solid var(--border); border-radius: 10px; padding: 10px 14px;
  margin: 10px 0; }
.svg-chart { display: block; width: 100%; height: auto; margin: 8px 0 2px;
  color: var(--ink-2); }

.assess-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 10px; margin: 10px 0; }
.assess-card { background: var(--surface-1); border: 1px solid var(--border);
  border-radius: 10px; padding: 12px 16px; }
.assess-card .head { display: flex; justify-content: space-between; align-items: baseline; }
.assess-card .head .num { font-size: 22px; font-weight: 650; font-variant-numeric: tabular-nums; }
.crit { margin: 8px 0 0; font-size: 12.5px; }
.crit .row { display: flex; justify-content: space-between; gap: 8px; color: var(--ink-1); }
.crit .row .w { color: var(--ink-3); font-variant-numeric: tabular-nums; white-space: nowrap; }
.crit .track { height: 5px; border-radius: 3px; background: var(--grid); margin: 3px 0 2px; }
.crit .fill { height: 5px; border-radius: 3px; background: var(--accent); }
.crit .why { color: var(--ink-2); }
.crit.na .row, .crit.na .why { color: var(--ink-3); }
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

NAV_ITEMS = [
    ("Home", "index.html", ""),
    ("Start here", "start/", "start"),
    ("Learn", "learn/", "learn"),
    ("The debate", "debate/", "debate"),
    ("People", "people/", "people"),
    ("Evidence", "research/", "research"),
    ("Briefing", "briefing/", "briefing"),
    ("The letter", "letter/", "letter"),
    ("Data", "data/", "data"),
]


def nav_html(active, root):
    items = []
    for label, href, key in NAV_ITEMS:
        cls = "item on" if key == active else "item"
        items.append(f'<a class="{cls}" href="{root}/{href}">{label}</a>')
    return (
        '<nav class="site-nav"><div class="row">'
        f'<a class="brand" href="{root}/index.html" title="AI &amp; the Economy — a field guide">✊ AI &amp; the Economy</a>'
        f'<div class="items" id="site-menu">{"".join(items)}</div>'
        '<button class="nav-toggle" aria-expanded="false" aria-controls="site-menu" aria-label="Menu" '
        'onclick="__toggleNav(this)"><span aria-hidden="true">☰</span><span class="bt"> menu</span></button>'
        '<button class="theme-btn" onclick="__toggleTheme()" title="Toggle light/dark" '
        'aria-label="Toggle light/dark">◐<span class="bt"> theme</span></button>'
        '<noscript><style>.site-nav .items{display:flex!important}'
        '.site-nav .nav-toggle{display:none!important}</style></noscript>'
        "</div></nav>"
    )


def page(title, active, body, root=".."):
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<link rel="icon" href="{FAVICON}">
<style>{BASE_CSS}</style>
<script>{THEME_JS}</script>
<body>
{nav_html(active, root)}
<div class="wrap">
{body}
<footer>An unofficial field guide to the debate around the
<a href="https://wemustactnow.ai">wemustactnow.ai</a> open letter. Data updated daily by an
automated pipeline. Editorial content is AI-written, evidence-cited, and labeled —
see <a href="{root}/about/">about &amp; methods</a> ·
<a href="https://github.com/bob-rietveld/wemustactnow">source &amp; data on GitHub</a></footer>
</div>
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

def build_dashboard():
    src = (ROOT / "report" / "index.html").read_text(encoding="utf-8")
    marker = '<div class="viz-root">'
    injected = (
        f"<title>Signature dashboard · AI &amp; the Economy</title>\n"
        f'<link rel="icon" href="{FAVICON}">\n'
        f"<style>{BASE_CSS}</style>\n"
        f"<script>{THEME_JS}</script>\n"
        + nav_html("letter", "..")
        + "\n"
        + marker
    )
    if marker in src:
        out = src.replace(marker, injected, 1)
    else:  # fallback: prepend nav
        out = injected + src
    d = OUT / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(out, encoding="utf-8")


def build_signatures(sigs):
    slim = [
        {
            "n": s["name"],
            "a": s.get("affiliation") or "",
            "c": s.get("category") or "Unknown",
            "co": s.get("country") or "Unknown",
            "s": s.get("source") or "",
            "f": s.get("first_seen") or "",
            "x": bool(s.get("active", True)),
        }
        for s in sigs
    ]
    body = f"""
<h1>Signature database</h1>
<p class="sub">Every signature tracked from wemustactnow.ai, with AI-classified
affiliation category and country. Signatures that disappear from the site are
kept and marked inactive. Raw files on the <a href="../data/">data page</a>.</p>

<div class="controls">
  <input type="search" id="q" placeholder="Search name or affiliation…">
  <select id="cat"><option value="">All categories</option></select>
  <select id="country"><option value="">All countries</option></select>
  <select id="source"><option value="">All sources</option>
    <option value="featured">Featured</option><option value="public">Public list</option></select>
  <select id="sort">
    <option value="name">Sort: name</option>
    <option value="newest">Sort: newest</option>
    <option value="country">Sort: country</option>
    <option value="category">Sort: category</option>
  </select>
  <label class="chk"><input type="checkbox" id="activeonly" checked> active only</label>
</div>
<p class="count-line" id="count"></p>
<div class="table-scroll">
<table class="db">
  <thead><tr><th>Name</th><th>Affiliation</th><th>Category</th><th>Country</th>
  <th>Source</th><th>First seen</th></tr></thead>
  <tbody id="rows"></tbody>
</table>
</div>
<button class="btn" id="more" hidden>Show more</button>

<script id="data" type="application/json">{embed_json(slim)}</script>
<script>
var DATA = JSON.parse(document.getElementById('data').textContent);
var PAGE = 200, shown = PAGE, filtered = DATA;
var $ = function (id) {{ return document.getElementById(id); }};
function esc(s) {{ return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}

function fillSelect(id, key) {{
  var counts = {{}};
  DATA.forEach(function (r) {{ counts[r[key]] = (counts[r[key]] || 0) + 1; }});
  var sel = $(id);
  Object.keys(counts).sort().forEach(function (v) {{
    var o = document.createElement('option');
    o.value = v; o.textContent = v + ' (' + counts[v] + ')';
    sel.appendChild(o);
  }});
}}
fillSelect('cat', 'c'); fillSelect('country', 'co');

function apply() {{
  var q = $('q').value.trim().toLowerCase(),
      cat = $('cat').value, co = $('country').value, src = $('source').value,
      act = $('activeonly').checked, sort = $('sort').value;
  filtered = DATA.filter(function (r) {{
    if (act && !r.x) return false;
    if (cat && r.c !== cat) return false;
    if (co && r.co !== co) return false;
    if (src && r.s !== src) return false;
    if (q && (r.n + ' ' + r.a).toLowerCase().indexOf(q) === -1) return false;
    return true;
  }});
  var cmp = {{
    name: function (a, b) {{ return a.n.localeCompare(b.n); }},
    newest: function (a, b) {{ return b.f.localeCompare(a.f) || a.n.localeCompare(b.n); }},
    country: function (a, b) {{ return a.co.localeCompare(b.co) || a.n.localeCompare(b.n); }},
    category: function (a, b) {{ return a.c.localeCompare(b.c) || a.n.localeCompare(b.n); }}
  }}[sort];
  filtered.sort(cmp);
  shown = PAGE;
  render();
}}

function render() {{
  var rows = filtered.slice(0, shown).map(function (r) {{
    return '<tr><td class="nowrap"><strong>' + esc(r.n) + '</strong>' +
      (r.x ? '' : ' <span class="badge gray">inactive</span>') + '</td>' +
      '<td>' + esc(r.a) + '</td>' +
      '<td class="nowrap"><span class="badge">' + esc(r.c) + '</span></td>' +
      '<td class="nowrap">' + esc(r.co) + '</td>' +
      '<td class="nowrap muted">' + esc(r.s) + '</td>' +
      '<td class="nowrap muted">' + esc(r.f) + '</td></tr>';
  }}).join('');
  $('rows').innerHTML = rows;
  $('count').textContent = Math.min(shown, filtered.length) + ' shown of ' +
    filtered.length + ' matching (' + DATA.length + ' total)';
  $('more').hidden = shown >= filtered.length;
}}

['q', 'cat', 'country', 'source', 'sort', 'activeonly'].forEach(function (id) {{
  $(id).addEventListener('input', apply);
}});
$('more').addEventListener('click', function () {{ shown += PAGE; render(); }});
apply();
</script>
"""
    d = OUT / "signatures"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(
        page("Signatures · AI & the Economy", "letter", body), encoding="utf-8"
    )


def build_research(papers, slugs, assessments):
    slim = []
    for p in papers:
        seed_authors = p.get("seed_authors") or []
        a = assessments.get(p.get("key")) or {}
        slim.append({
            "dc": assess.DECISION_LABELS[a["decision"]][0] if a else "",
            "vs": a["validity"]["score"] if a else 0,
            "us": a["usefulness"]["score"] if a else 0,
            "k": slugs.get(p.get("key")) or "",
            "t": p.get("title") or "",
            "au": [a.get("name", "") for a in (p.get("authors") or [])][:12],
            "sa": seed_authors,
            "si": p.get("seed_institutions") or [],
            "d": p.get("date") or "",
            "v": p.get("venue") or "",
            "u": p.get("url") or (("https://doi.org/" + p["doi"]) if p.get("doi") else ""),
            "s": p.get("source") or "",
            "th": p.get("theme") or "Other",
            "c": p.get("cited_by") or 0,
            "sc": p.get("score") or 0,
            "sum": p.get("summary") or "",
            "ab": (p.get("abstract") or "")[:1200],
        })
    body = f"""
<h1>AI &amp; Economy research database</h1>
<p class="sub">Academic papers on AI's impact on the economy, productivity, and
policy — collected daily from OpenAlex, arXiv, and NBER, seeded from the
wemustactnow.ai signatories' universities and authors. ⭐ marks papers with a
signatory as author. Each paper also carries a transparent
<a href="../about/#decision-models">validity &amp; usefulness assessment</a> —
a curation aid scored from design, outlet and fit, not a verdict on the authors.
Raw files on the <a href="../data/">data page</a>.</p>

<div class="controls">
  <input type="search" id="q" placeholder="Search title, author, venue, abstract…">
  <select id="theme"><option value="">All themes</option></select>
  <select id="source"><option value="">All sources</option></select>
  <select id="decision"><option value="">All assessments</option></select>
  <select id="sort">
    <option value="newest">Sort: newest</option>
    <option value="cites">Sort: citations</option>
    <option value="score">Sort: relevance score</option>
    <option value="validity">Sort: validity</option>
    <option value="usefulness">Sort: usefulness</option>
  </select>
  <label class="chk"><input type="checkbox" id="seedonly"> ⭐ signatory authors only</label>
</div>
<p class="count-line" id="count"></p>
<div id="list"></div>
<button class="btn" id="more" hidden>Show more</button>

<script id="data" type="application/json">{embed_json(slim)}</script>
<script>
var DATA = JSON.parse(document.getElementById('data').textContent);
var PAGE = 50, shown = PAGE, filtered = DATA;
var $ = function (id) {{ return document.getElementById(id); }};
function esc(s) {{ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}

function fillSelect(id, key) {{
  var counts = {{}};
  DATA.forEach(function (r) {{ counts[r[key]] = (counts[r[key]] || 0) + 1; }});
  var sel = $(id);
  Object.keys(counts).sort().forEach(function (v) {{
    var o = document.createElement('option');
    o.value = v; o.textContent = v + ' (' + counts[v] + ')';
    sel.appendChild(o);
  }});
}}
fillSelect('theme', 'th'); fillSelect('source', 's'); fillSelect('decision', 'dc');

function apply() {{
  var q = $('q').value.trim().toLowerCase(),
      th = $('theme').value, src = $('source').value, dc = $('decision').value,
      seed = $('seedonly').checked, sort = $('sort').value;
  filtered = DATA.filter(function (r) {{
    if (th && r.th !== th) return false;
    if (src && r.s !== src) return false;
    if (dc && r.dc !== dc) return false;
    if (seed && !r.sa.length) return false;
    if (q) {{
      var hay = (r.t + ' ' + r.au.join(' ') + ' ' + r.v + ' ' + r.ab).toLowerCase();
      if (hay.indexOf(q) === -1) return false;
    }}
    return true;
  }});
  var cmp = {{
    newest: function (a, b) {{ return String(b.d).localeCompare(String(a.d)); }},
    cites: function (a, b) {{ return b.c - a.c; }},
    score: function (a, b) {{ return b.sc - a.sc; }},
    validity: function (a, b) {{ return b.vs - a.vs; }},
    usefulness: function (a, b) {{ return b.us - a.us; }}
  }}[sort];
  filtered.sort(cmp);
  shown = PAGE;
  render();
}}

function authorsHtml(r) {{
  return r.au.map(function (a) {{
    var isSeed = r.sa.some(function (s) {{ return s.toLowerCase() === a.toLowerCase(); }});
    return isSeed ? '<strong>' + esc(a) + '</strong>' : esc(a);
  }}).join(', ');
}}

function render() {{
  var htmlOut = filtered.slice(0, shown).map(function (r) {{
    var star = r.sa.length ? '⭐ ' : '';
    var inst = r.si.length ? ' · 🏛 ' + esc(r.si.join(', ')) : '';
    var noteText = r.sum || r.ab;
    var note = noteText
      ? '<details><summary>' + (r.sum ? 'summary' : 'abstract') + '</summary><p>' +
        esc(noteText) + '</p></details>'
      : '';
    return '<div class="paper">' +
      '<div class="t">' + star + (r.u ? '<a href="' + esc(r.u) + '">' + esc(r.t) + '</a>' : esc(r.t)) + '</div>' +
      '<div class="meta">' + authorsHtml(r) +
      (r.v ? ' · <em>' + esc(r.v) + '</em>' : '') +
      (r.d ? ' · ' + esc(r.d) : '') + inst + '</div>' +
      '<div class="meta"><span class="badge">' + esc(r.th) + '</span> ' +
      '<span class="badge gray">' + esc(r.s) + '</span>' +
      (r.dc ? ' <span class="badge gray" title="validity ' + r.vs + ' · usefulness ' + r.us +
        ' (0-100, automated rubric)">' + esc(r.dc) + ' · V' + r.vs + ' U' + r.us + '</span>' : '') +
      (r.c ? ' <span class="muted small">' + r.c + ' citation' + (r.c === 1 ? '' : 's') + '</span>' : '') +
      (r.k ? ' · <a class="small" href="p/' + r.k + '/">3-minute overview →</a>' : '') +
      '</div>' + note + '</div>';
  }}).join('');
  $('list').innerHTML = htmlOut;
  $('count').textContent = Math.min(shown, filtered.length) + ' shown of ' +
    filtered.length + ' matching (' + DATA.length + ' total)';
  $('more').hidden = shown >= filtered.length;
}}

['q', 'theme', 'source', 'decision', 'sort', 'seedonly'].forEach(function (id) {{
  $(id).addEventListener('input', apply);
}});
$('more').addEventListener('click', function () {{ shown += PAGE; render(); }});
apply();
</script>
"""
    d = OUT / "research"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(
        page("Evidence · AI & the Economy", "research", body), encoding="utf-8"
    )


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


CRITERION_LABELS = {
    "identification": "Study design", "outlet": "Outlet", "sample": "Sample & data",
    "transparency": "Transparency", "scrutiny": "Scrutiny (citations / year)",
    "generalizability": "Generalizability", "topical": "Economic focus",
    "debate": "Debate linkage", "quantified": "Quantified findings",
    "recency": "Recency", "connection": "Signatory connection",
    "used": "Used in this guide",
}


def _assessment_html(a, root):
    """The paper's validity / usefulness assessment, every criterion shown."""
    def card(title, part, extra=""):
        rows = []
        for c in part["criteria"]:
            label = CRITERION_LABELS.get(c["criterion"], c["criterion"])
            src = " · AI appraisal" if c["basis"] == "appraisal" else ""
            if c["rating"] is None:
                rows.append(f'<div class="crit na"><div class="row"><span>{esc(label)}</span>'
                            f'<span class="w">n/a</span></div>'
                            f'<div class="why">{esc(c["reason"])}</div></div>')
                continue
            pct = round(100 * c["rating"])
            rows.append(f'<div class="crit"><div class="row"><span>{esc(label)}</span>'
                        f'<span class="w">{pct}/100 · weight {c["weight"]}{src}</span></div>'
                        f'<div class="track"><div class="fill" style="width:{pct}%"></div></div>'
                        f'<div class="why">{esc(c["reason"])}</div></div>')
        return (f'<div class="assess-card"><div class="head"><strong>{title}</strong>'
                f'<span><span class="num">{part["score"]}</span>'
                f'<span class="muted small"> /100 · {esc(part["tier"])}</span></span></div>'
                f'{"".join(rows)}{extra}</div>')

    flags = a["validity"].get("red_flags") or []
    flag_html = (f'<p class="small muted" style="margin:8px 0 0">Caveats flagged '
                 f'(−5 each): {esc(", ".join(f.replace("-", " ") for f in flags))}</p>'
                 if flags else "")
    label, meaning = assess.DECISION_LABELS[a["decision"]]
    appraised = a["basis"] != "rules"
    chip = f" {ai_chip(root)}" if appraised else ""
    note = (f'<div class="venue-note"><strong>Appraisal note.</strong> '
            f'{esc(a["appraisal_note"])}</div>' if a.get("appraisal_note") else "")
    basis = ("Rule-based scores, refined by an AI appraisal of the abstract."
             if appraised else
             "Scored by fixed rules from the abstract and metadata — no AI appraisal yet.")
    return f"""
<h2>Validity &amp; usefulness{chip}</h2>
<div class="venue-note"><span class="badge">{esc(label)}</span>
{esc(meaning)} <span class="muted">Design read as: {esc(assess.DESIGN_LABELS[a["design"]])}.</span></div>
<div class="assess-grid">
{card("Validity", a["validity"], flag_html)}
{card("Usefulness", a["usefulness"])}
</div>
{note}
<p class="small muted">{basis} A curation aid that rates what the study's design and
outlet can support, not a judgment of its authors or conclusions; criteria marked n/a
don't count for or against.
<a href="{root}/about/#decision-models">How the decision models work</a>.</p>
"""


def build_paper_pages(papers, slugs, paper_explainers, project_refs, assessments):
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
        seed_authors = [a.lower() for a in (p.get("seed_authors") or [])]

        authors = []
        for a in (p.get("authors") or [])[:10]:
            name = a.get("name") or ""
            authors.append(f"⭐ <strong>{esc(name)}</strong>"
                           if name.lower() in seed_authors else esc(name))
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
        cites_fact = str(cited) if p.get("source") == "openalex" else "n/a"
        facts = [
            (vt_label, "type of publication"),
            (str(year or "?"), f"published {age}" if age else "publication year"),
            (cites_fact, "citations (OpenAlex)" if cites_fact != "n/a"
             else "citations not recorded for this source"),
            (p.get("theme") or "Other", "theme in this collection"),
        ]
        facts_html = '<div class="keyfacts">' + "".join(
            f'<div class="keyfact"><div class="num">{esc(n)}</div>'
            f'<div class="what">{esc(w)}</div></div>' for n, w in facts) + "</div>"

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
<p class="small muted">Written by an AI agent from the paper's abstract — the
abstract below is the primary source.</p>
<div class="storyboard">{step_html}</div>
<div class="venue-note"><span class="badge">{esc(mt)}</span>
{esc(METHOD_NOTES.get(mt, METHOD_NOTES["other"]))}</div>
<h2>Limitations &amp; counterpoints {ai_chip(root)}</h2>
<div class="venue-note">{esc(ex.get("limitations") or "")}</div>
"""
        else:
            explainer_html = ('<p class="small muted">A structured explainer for this '
                              'paper hasn\'t been written yet — the abstract below is '
                              'the primary source for what it asks and finds.</p>')

        # --- citations in context --------------------------------------
        cites_html = ""
        if p.get("source") == "openalex" and year:
            cohort = cohorts.get(year) or []
            if len(cohort) >= 8:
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
        elif p.get("source") in ("arxiv", "nber"):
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
            claim_html = (f'<p><span class="badge">{esc(p.get("theme"))}</span> '
                          f'This paper sits in the evidence pool for the claim '
                          f'<a href="{root}/debate/{claim}/">“{esc(CLAIM_QUESTIONS[claim])}”</a></p>')

        seed_html = ""
        if p.get("seed_authors") or p.get("seed_institutions"):
            bits = []
            if p.get("seed_authors"):
                bits.append("⭐ " + esc(", ".join(p["seed_authors"])) +
                            " signed the wemustactnow.ai letter")
            if p.get("seed_institutions"):
                bits.append("author affiliation matches seed institution"
                            + ("s" if len(p["seed_institutions"]) > 1 else "")
                            + " " + esc(", ".join(p["seed_institutions"])))
            seed_html = ('<p class="small">' + " · ".join(bits) +
                         ' — part of why this paper is in the collection.</p>')

        refs_html = ""
        refs = project_refs.get(key) or []
        if refs:
            items = "".join(f'<li><a href="{root}/{href}">{esc(label)}</a></li>'
                            for label, href in refs)
            refs_html = (f'<h2>Cited elsewhere in this guide</h2>'
                         f'<ul class="small">{items}</ul>')

        related = [r for r in by_theme.get(p.get("theme") or "Other", [])
                   if r.get("key") != key]
        related.sort(key=lambda r: -(r.get("score") or 0))
        rel_items = "".join(
            f'<li><a href="../{slugs[r["key"]]}/">{esc(r.get("title") or "")}</a> '
            f'<span class="muted small">({esc(r.get("venue") or r.get("source") or "")}'
            f'{", " + str(paper_year(r.get("date"))) if paper_year(r.get("date")) else ""})</span></li>'
            for r in related[:4] if r.get("key") in slugs)
        related_html = (f'<h2>Related papers in this collection</h2>'
                        f'<ul class="small">{rel_items}</ul>') if rel_items else ""

        summary_html = ""
        if p.get("summary"):
            summary_html = (f'<h2>Summary {ai_chip(root)}</h2>'
                            f'<p>{esc(p["summary"])}</p>')
        abstract_html = ""
        if p.get("abstract"):
            abstract_html = f'<h2>Abstract</h2><p class="small">{esc(p["abstract"])}</p>'

        oa = ' · <span class="badge gray">open access</span>' if p.get("open_access") else ""
        read_link = (f'<p><a href="{esc(url)}"><strong>Read the paper →</strong></a>{oa}</p>'
                     if url else "")

        body = f"""
<h1>{esc(title)}</h1>
<p class="sub">{author_line}{' · <em>' + esc(p.get("venue")) + '</em>' if p.get("venue") else ''}
{' · ' + esc(p.get("date")) if p.get("date") else ''}</p>
{read_link}
{facts_html}
<div class="venue-note"><strong>{esc(vt_label)}.</strong> {esc(vt_note)}</div>
{explainer_html}
{_assessment_html(assessments[key], root) if key in assessments else ""}
{cites_html}
{timeline_html}
{claim_html}
{seed_html}
{refs_html}
{summary_html}
{abstract_html}
{related_html}
<p><a href="../../">← Evidence database</a> ·
<span class="small muted">Overview assembled automatically from collected metadata —
<a href="{root}/about/">how this site is built</a>.</span></p>
"""
        pd = OUT / "research" / "p" / slug
        pd.mkdir(parents=True, exist_ok=True)
        (pd / "index.html").write_text(
            page(f"{title} · AI & the Economy", "research", body, root=root),
            encoding="utf-8")


def build_digests():
    src_dir = ROOT / "research" / "digests"
    d = OUT / "digests"
    d.mkdir(parents=True, exist_ok=True)
    digests = sorted(src_dir.glob("*.md"), reverse=True)
    links = []
    for md_file in digests:
        name = md_file.stem  # e.g. 2026-07-16
        content = md_to_html(md_file.read_text(encoding="utf-8"))
        body = f'<div class="md">{content}</div>\n<p><a href="./">← All digests</a></p>'
        (d / f"{name}.html").write_text(
            page(f"Digest {name} · AI & the Economy", "briefing", body), encoding="utf-8"
        )
        links.append(f'<li><a href="{name}.html">{name}</a></li>')
    body = f"""
<h1>Daily research digests</h1>
<p class="sub">Each day the pipeline collects new papers and an AI agent
summarizes the most relevant ones into a digest.</p>
<ul>{''.join(links) or '<li class="muted">No digests yet.</li>'}</ul>
"""
    (d / "index.html").write_text(
        page("Digests · AI & the Economy", "briefing", body), encoding="utf-8"
    )
    return [p.stem for p in digests]


def build_news(articles):
    d = OUT / "news"
    d.mkdir(parents=True, exist_ok=True)

    # per-day digest pages (news digests live under /news/, separate from the
    # research digests at /digests/)
    dig_dir = d / "digests"
    dig_dir.mkdir(parents=True, exist_ok=True)
    digests = sorted((ROOT / "news" / "digests").glob("*.md"), reverse=True)
    for md_file in digests:
        content = md_to_html(md_file.read_text(encoding="utf-8"))
        body = f'<div class="md">{content}</div>\n<p><a href="../">← News database</a></p>'
        (dig_dir / f"{md_file.stem}.html").write_text(
            page(f"News digest {md_file.stem} · AI & the Economy", "briefing", body, root="../.."),
            encoding="utf-8",
        )
    digest_links = "".join(
        f'<a class="badge" href="digests/{p.stem}.html">{p.stem}</a> '
        for p in digests[:7]
    )

    slim = []
    for a in articles:
        slim.append({
            "t": a.get("title") or "",
            "u": a.get("url") or "",
            "o": a.get("outlet") or "",
            "d": a.get("date") or "",
            "r": a.get("region") or "global",
            "tp": a.get("topic") or "Other",
            "sc": a.get("score") or 0,
            "sum": a.get("summary") or "",
            "ds": (a.get("description") or "")[:500],
        })
    body = f"""
<h1>AI economy &amp; society news</h1>
<p class="sub">Daily-collected US and EU news coverage of AI's impact on jobs,
the economy, and regulation — aggregated from geo-targeted news search and
curated feeds, filtered for relevance and tagged by topic and region.
Recent digests: {digest_links or '<span class="muted">none yet</span>'}</p>

<div class="controls">
  <input type="search" id="q" placeholder="Search title, outlet, summary…">
  <select id="topic"><option value="">All topics</option></select>
  <select id="region"><option value="">All regions</option></select>
  <select id="sort">
    <option value="newest">Sort: newest</option>
    <option value="score">Sort: relevance score</option>
  </select>
</div>
<p class="count-line" id="count"></p>
<div id="list"></div>
<button class="btn" id="more" hidden>Show more</button>

<script id="data" type="application/json">{embed_json(slim)}</script>
<script>
var DATA = JSON.parse(document.getElementById('data').textContent);
var RLABEL = {{us: 'US', eu: 'EU', global: 'Global'}};
var PAGE = 50, shown = PAGE, filtered = DATA;
var $ = function (id) {{ return document.getElementById(id); }};
function esc(s) {{ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}

function fillSelect(id, key, label) {{
  var counts = {{}};
  DATA.forEach(function (r) {{ counts[r[key]] = (counts[r[key]] || 0) + 1; }});
  var sel = $(id);
  Object.keys(counts).sort().forEach(function (v) {{
    var o = document.createElement('option');
    o.value = v; o.textContent = (label ? label[v] : v) + ' (' + counts[v] + ')';
    sel.appendChild(o);
  }});
}}
fillSelect('topic', 'tp'); fillSelect('region', 'r', RLABEL);

function apply() {{
  var q = $('q').value.trim().toLowerCase(),
      tp = $('topic').value, rg = $('region').value, sort = $('sort').value;
  filtered = DATA.filter(function (r) {{
    if (tp && r.tp !== tp) return false;
    if (rg && r.r !== rg) return false;
    if (q) {{
      var hay = (r.t + ' ' + r.o + ' ' + r.sum + ' ' + r.ds).toLowerCase();
      if (hay.indexOf(q) === -1) return false;
    }}
    return true;
  }});
  var cmp = {{
    newest: function (a, b) {{ return String(b.d).localeCompare(String(a.d)); }},
    score: function (a, b) {{ return b.sc - a.sc; }}
  }}[sort];
  filtered.sort(cmp);
  shown = PAGE;
  render();
}}

function render() {{
  var htmlOut = filtered.slice(0, shown).map(function (r) {{
    var noteText = r.sum || r.ds;
    var note = noteText
      ? '<details' + (r.sum ? ' open' : '') + '><summary>' +
        (r.sum ? 'summary' : 'snippet') + '</summary><p>' +
        esc(noteText) + '</p></details>'
      : '';
    return '<div class="paper">' +
      '<div class="t">' + (r.u ? '<a href="' + esc(r.u) + '">' + esc(r.t) + '</a>' : esc(r.t)) + '</div>' +
      '<div class="meta">' + esc(r.o) + (r.d ? ' · ' + esc(r.d) : '') + '</div>' +
      '<div class="meta"><span class="badge">' + esc(RLABEL[r.r] || r.r) + '</span> ' +
      '<span class="badge gray">' + esc(r.tp) + '</span></div>' + note + '</div>';
  }}).join('');
  $('list').innerHTML = htmlOut;
  $('count').textContent = Math.min(shown, filtered.length) + ' shown of ' +
    filtered.length + ' matching (' + DATA.length + ' total)';
  $('more').hidden = shown >= filtered.length;
}}

['q', 'topic', 'region', 'sort'].forEach(function (id) {{
  $(id).addEventListener('input', apply);
}});
$('more').addEventListener('click', function () {{ shown += PAGE; render(); }});
apply();
</script>
"""
    (d / "index.html").write_text(
        page("News · AI & the Economy", "briefing", body), encoding="utf-8"
    )
    return [p.stem for p in digests]


NETWORK_CSS = """
.net-root { position: relative;
  --agree:#1c5cab; --disagree:#b3261e; --unknown:#a5a49d; }
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .net-root {
    --agree:#4a90e8; --disagree:#e05a58; --unknown:#6b6a64; }
}
:root[data-theme="dark"] .net-root {
  --agree:#4a90e8; --disagree:#e05a58; --unknown:#6b6a64; }
.net-claim-row { display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin:14px 0 4px; }
.net-claim-row .lead { font-size:15px; color:var(--ink-2); }
.net-claim-row select { font:inherit; font-size:14.5px; font-weight:600; color:var(--ink-1);
  background:var(--surface-1); border:1px solid var(--grid); border-radius:8px; padding:6px 10px;
  max-width:100%; min-width:0; }
.net-claimtext { font-size:14px; color:var(--ink-2); margin:2px 0 10px; }
.net-claimtext .known { color:var(--ink-3); }
.net-legend { display:flex; gap:16px; flex-wrap:wrap; font-size:12.5px; color:var(--ink-2);
  margin:8px 0 10px; align-items:center; }
.net-legend .it { display:inline-flex; align-items:center; gap:6px; }
.net-legend .dot { width:11px; height:11px; border-radius:50%; display:inline-block; }
.net-legend .line { width:20px; height:0; border-top:2.5px solid; display:inline-block; }
.net-stage { position:relative; background:var(--surface-1); border:1px solid var(--border);
  border-radius:10px; overflow:hidden; height:min(72vh,620px); }
.net-stage canvas { display:block; width:100%; height:100%; cursor:grab; touch-action:pan-y; }
.net-tip { position:absolute; pointer-events:none; background:var(--surface-1);
  border:1px solid var(--grid); border-radius:8px; padding:7px 10px; font-size:12.5px;
  max-width:240px; box-shadow:0 2px 10px rgba(0,0,0,.12); display:none; z-index:3; }
.net-tip .n { font-weight:650; }
.net-tip .m { color:var(--ink-2); }
.net-card { position:absolute; top:10px; right:10px; width:310px; max-width:calc(100% - 20px);
  max-height:calc(100% - 20px); overflow:auto; background:var(--surface-1);
  border:1px solid var(--grid); border-radius:10px; padding:12px 14px;
  box-shadow:0 4px 18px rgba(0,0,0,.15); font-size:13px; z-index:2; display:none; }
.net-card .x { float:right; cursor:pointer; border:0; background:none; color:var(--ink-3);
  font-size:16px; padding:0 2px; }
.net-card h3 { margin:0 0 2px; font-size:15.5px; }
.net-card .meta { color:var(--ink-2); font-size:12.5px; margin-bottom:8px; }
.net-card .st { margin:7px 0; padding-top:7px; border-top:1px solid var(--grid); }
.net-card .st .dot { width:10px; height:10px; border-radius:50%; display:inline-block;
  margin-right:5px; vertical-align:-1px; }
.net-card .st .cl { font-weight:600; }
.net-card .st .ph { color:var(--ink-2); }
.net-card .st .why { color:var(--ink-2); margin:3px 0 0; font-size:12.5px; }
.net-card .st .ev { margin:2px 0 0; font-size:12px; }
.net-card .co a { white-space:nowrap; }
@media (max-width:720px) {
  .net-card { position:static; width:auto; max-height:260px; margin-top:8px;
    box-shadow:none; display:none; }
  .net-stage { height:min(60vh,480px); }
}
.net-stories { display:grid; grid-template-columns:repeat(auto-fit,minmax(230px,1fr));
  gap:10px; margin:12px 0; }
.net-story { text-align:left; font:inherit; cursor:pointer; background:var(--surface-1);
  border:1px solid var(--border); border-radius:10px; padding:11px 13px; color:var(--ink-1); }
.net-story:hover { border-color:var(--accent); }
.net-story .t { font-weight:650; font-size:13.5px; margin-bottom:3px; }
.net-story .d { font-size:12.5px; color:var(--ink-2); }
.net-note { font-size:12.5px; color:var(--ink-3); margin:10px 0 0; }
"""


def build_network_page(graph):
    """Interactive co-authorship map with the agreement/disagreement overlay.

    Self-contained: graph.json is embedded, the force layout is ~100 lines of
    vanilla canvas JS. Stance colors are the validated blue/red diverging
    pair; 'mixed' renders as a half/half split circle so no third hue is
    needed, and unknown stays deliberately gray.
    """
    js = r"""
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

var claim = 'productivity', sigOnly = false, showIso = false;
var selected = null, hovered = null;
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
    unknown: cs.getPropertyValue('--unknown').trim(),
    ink1: cs.getPropertyValue('--ink-1').trim(),
    ink3: cs.getPropertyValue('--ink-3').trim(),
    surface: cs.getPropertyValue('--surface-1').trim()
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
function nodeFill(n) {
  var s = side(n);
  if (s === 1) return colors.agree;
  if (s === -1) return colors.disagree;
  return colors.unknown;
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
    var p = polarity(l);
    var touch = selected && (l.a === selected.id || l.b === selected.id);
    ctx.globalAlpha = selected ? (touch ? 0.9 : 0.06)
                               : (p === 0 ? 0.16 : 0.5);
    ctx.strokeStyle = p === 1 ? colors.agree : p === -1 ? colors.disagree : colors.ink3;
    ctx.lineWidth = Math.min(4.5, 0.7 + 0.85 * Math.log2(1 + l.w)) * view.k;
    var a = toScreen(l.na), b = toScreen(l.nb);
    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
  });
  vis.forEach(function (n) {
    var p = toScreen(n), rad = radius(n) * view.k, s = side(n);
    ctx.globalAlpha = selected && n !== selected && !neigh[n.id] ? 0.18 : 1;
    if (s === 0) {   // mixed: half agree / half disagree
      ctx.fillStyle = colors.agree;
      ctx.beginPath(); ctx.arc(p.x, p.y, rad, Math.PI / 2, 3 * Math.PI / 2); ctx.fill();
      ctx.fillStyle = colors.disagree;
      ctx.beginPath(); ctx.arc(p.x, p.y, rad, -Math.PI / 2, Math.PI / 2); ctx.fill();
    } else {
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
  ctx.font = '11px system-ui, sans-serif';
  ctx.textBaseline = 'middle'; ctx.globalAlpha = 1;
  vis.forEach(function (n) {
    var show = n === hovered || n === selected || (neigh && neigh[n.id]) ||
               (!selected && (degree[n.id] || 0) >= labelMin && view.k > 0.55);
    if (!show) return;
    var p = toScreen(n);
    ctx.strokeStyle = colors.surface; ctx.lineWidth = 3;
    ctx.fillStyle = colors.ink1;
    var lx = p.x + radius(n) * view.k + 4;
    ctx.strokeText(n.name, lx, p.y); ctx.fillText(n.name, lx, p.y);
  });
}
var labelMin = 8;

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
  } else if (panning || dragNode) { userAdjusted = true; }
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
  userAdjusted = true;
  render();
}, { passive: false });

function tip(n, p) {
  var el = $('tip');
  if (!n) { el.style.display = 'none'; return; }
  var s = n.stances[claim];
  el.innerHTML = '<div class="n">' + esc(n.name) + '</div>' +
    (n.inst ? '<div class="m">' + esc(n.inst) + '</div>' : '') +
    '<div class="m">' + (s ? esc(SHORT[claim]) + ': ' + PHRASE[s.stance]
                           : 'position not yet reviewed') + '</div>';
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
function select(n) {
  selected = n;
  var card = $('card');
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
    var dotColor = s.stance === 'mixed'
      ? 'background:linear-gradient(90deg,var(--agree) 50%,var(--disagree) 50%)'
      : 'background:' + (s.stance === 'unknown' ? 'var(--unknown)'
        : (s.stance === 'agree' || s.stance === 'lean_agree')
          ? 'var(--agree)' : 'var(--disagree)');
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
    (stHtml || '<div class="st muted">Positions not yet reviewed for this researcher.</div>') +
    (coHtml ? '<div class="st co"><strong>Writes with:</strong> ' + coHtml + '</div>' : '');
  card.style.display = 'block';
  card.querySelector('.x').onclick = function () { select(null); };
  card.querySelectorAll('a[data-id]').forEach(function (a) {
    a.onclick = function (e) { e.preventDefault(); focusNode(byId[a.dataset.id]); };
  });
  render();
}
function focusNode(n) {
  if (!n) return;
  userAdjusted = true;
  view.x = -n.x; view.y = -n.y; view.k = Math.max(view.k, 1.1);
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
  stories(); table(); render();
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
    t: '⚡ Collaborators who disagree',
    d: disB.na.name + ' and ' + disB.nb.name + ' wrote ' + disB.w +
       ' paper' + (disB.w > 1 ? 's' : '') +
       ' together — but land on opposite sides of “' + SHORT[claim] + '”.',
    n: disB.na
  });
  if (agrB) out.push({
    t: '🤝 Allies in print and in view',
    d: agrB.na.name + ' and ' + agrB.nb.name + ' collaborate (' + agrB.w +
       ' papers) and agree on “' + SHORT[claim] + '”.',
    n: agrB.na
  });
  if (hub) out.push({
    t: '🔗 The connector',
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
function table() {
  var rows = vis.slice().sort(function (a, b) {
    return (degree[b.id] || 0) - (degree[a.id] || 0);
  }).map(function (n) {
    var s = n.stances[claim];
    return '<tr><td class="nowrap"><strong>' + esc(n.name) + '</strong>' +
      (n.sig ? ' <span class="badge">signed</span>' : '') + '</td>' +
      '<td>' + esc(n.inst || '') + '</td>' +
      '<td class="nowrap">' + (s ? PHRASE[s.stance] : '<span class="muted">not reviewed</span>') + '</td>' +
      '<td class="nowrap">' + (degree[n.id] || 0) + '</td></tr>';
  }).join('');
  $('trows').innerHTML = rows;
}

/* ---- search + controls ---- */
$('claim').addEventListener('input', function () { claim = this.value; updateClaim(); });
$('q').addEventListener('input', function () {
  var q = this.value.trim().toLowerCase();
  if (q.length < 2) return;
  var n = vis.find(function (n) { return n.name.toLowerCase().indexOf(q) !== -1; });
  if (n) focusNode(n);
});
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
"""
    claim_opts = "".join(
        f'<option value="{esc(cid)}"{" selected" if cid == "productivity" else ""}>'
        f'{esc(label)}</option>'
        for cid, label in {
            "productivity": "AI boosting productivity",
            "jobs": "AI destroying more jobs than it creates",
            "inequality": "AI increasing inequality",
            "regulation": "the need to regulate AI now",
            "pace": "how fast the impact will arrive",
        }.items()
    )
    stats = graph["stats"]
    body = f"""
<h1>The author network</h1>
<p class="sub">Who works with whom among the researchers behind
<a href="https://wemustactnow.ai">wemustactnow.ai</a> — and where they agree or
disagree. Every dot is a researcher; a line means they have written papers
together. Pick a question, and the colors show each person's documented
position on it. Built from {stats['nodes']} researchers and
{stats['edges']} co-authorships; method &amp; caveats below.</p>

<div id="netroot" class="net-root">
<div class="net-claim-row">
  <span class="lead">What do these researchers think about…</span>
  <select id="claim">{claim_opts}</select>
</div>
<p class="net-claimtext" id="claimtext"></p>

<div id="stories" class="net-stories"></div>

<div class="net-legend">
  <span class="it"><span class="dot" style="background:var(--agree)"></span> agrees</span>
  <span class="it"><span class="dot" style="background:linear-gradient(90deg,var(--agree) 50%,var(--disagree) 50%)"></span> it's complicated</span>
  <span class="it"><span class="dot" style="background:var(--disagree)"></span> disagrees</span>
  <span class="it"><span class="dot" style="background:var(--unknown)"></span> no documented position</span>
  <span class="it"><span class="line" style="border-color:var(--agree)"></span> they agree with each other</span>
  <span class="it"><span class="line" style="border-color:var(--disagree)"></span> they disagree</span>
  <span class="it">thicker line = more papers together</span>
</div>

<div class="controls">
  <input type="search" id="q" placeholder="Find a researcher…">
  <label class="chk"><input type="checkbox" id="sigonly"> signatories only</label>
  <label class="chk"><input type="checkbox" id="showiso"> <span id="isolabel"></span></label>
</div>

<div class="net-stage" id="stage">
  <canvas id="cv"></canvas>
  <div class="net-tip" id="tip"></div>
  <div class="net-card" id="card"></div>
</div>

<p class="net-note">Drag to pan, scroll to zoom, click a researcher for their
positions with sources. Positions are <strong>documented stances on the
stated question</strong>, classified by an AI agent from each researcher's
papers and public statements, always with cited evidence — never a claim
about personal relationships. Gray means we haven't found (or haven't yet
reviewed) evidence — absence of a color is not neutrality. Agreement lines
compare two researchers' positions on the question you selected.
Co-authorships come from OpenAlex and the
<a href="../research/">research database</a>; data files on the
<a href="../data/">data page</a> · updated {esc(graph["generated"])}.</p>

<details style="margin-top:14px"><summary class="muted small">View as a table</summary>
<div class="table-scroll" style="margin-top:8px">
<table class="db">
<thead><tr><th>Researcher</th><th>Affiliation</th><th>Position (selected question)</th>
<th>Collaborators</th></tr></thead>
<tbody id="trows"></tbody>
</table>
</div>
</details>
</div>

<script id="graph" type="application/json">{embed_json(graph)}</script>
<script>{js}</script>
"""
    d = OUT / "network"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(
        page("Author network · AI & the Economy", "people", body)
        .replace("<style>", "<style>" + NETWORK_CSS, 1),
        encoding="utf-8",
    )


def build_data(sigs, papers, graph, news, assessments):
    d = OUT / "data"
    d.mkdir(parents=True, exist_ok=True)
    # raw copies
    shutil.copy(ROOT / "data" / "signatures.jsonl", d / "signatures.jsonl")
    shutil.copy(ROOT / "data" / "history.csv", d / "history.csv")
    shutil.copy(ROOT / "research" / "data" / "papers.jsonl", d / "papers.jsonl")
    research_files = []
    pe_src = ROOT / "research" / "data" / "paper_explainers.jsonl"
    if pe_src.exists():
        shutil.copy(pe_src, d / "paper_explainers.jsonl")
        research_files.append(("paper_explainers.jsonl",
                               "per-paper structured explainers: question / approach / "
                               "findings / limitations (AI-written, append-only)"))
    pa_src = assess.APPRAISALS
    if pa_src.exists():
        shutil.copy(pa_src, d / "paper_appraisals.jsonl")
        research_files.append(("paper_appraisals.jsonl",
                               "per-paper AI appraisals of design and fit, from the abstract "
                               "(append-only; feed the validity / usefulness scores)"))
    (d / "paper_assessments.json").write_text(json.dumps(
        [{"key": a["key"], "design": a["design"], "decision": a["decision"],
          "validity": a["validity"]["score"], "usefulness": a["usefulness"]["score"],
          "red_flags": a["validity"]["red_flags"], "basis": a["basis"]}
         for a in assessments.values()], ensure_ascii=False), encoding="utf-8")
    research_files.append(("paper_assessments.json",
                           "derived validity / usefulness scores and curation decision per "
                           "paper (regenerated each build by research/scripts/assess.py)"))
    news_files = []
    if news:
        shutil.copy(ROOT / "news" / "data" / "articles.jsonl", d / "articles.jsonl")
        news_files.append(("articles.jsonl", "news article database, one JSON record per line (canonical)"))
    network_files = []
    if graph:
        shutil.copy(ROOT / "network" / "graph.json", d / "graph.json")
        network_files.append(("graph.json", "author network: nodes, co-authorships, stances (feeds the network page)"))
        for name, desc in [
            ("works.jsonl", "seed authors' back-catalog works from OpenAlex (edge evidence)"),
            ("stances.jsonl", "per-author stances on the debate claims, with evidence (append-only)"),
            ("people.jsonl", "researcher profiles: role, bio, links — sourced, append-only (feeds /people/)"),
        ]:
            src = ROOT / "network" / "data" / name
            if src.exists():
                shutil.copy(src, d / name)
                network_files.append((name, desc))
    content_files = []
    for name, desc in [
        ("glossary.jsonl", "glossary terms (editorial layer, AI-written, append-only)"),
        ("explainers.jsonl", "explainer articles with sources (editorial layer, append-only)"),
        ("paths.jsonl", "persona learning paths and reading lists (editorial layer, append-only)"),
        ("claim_notes.jsonl", "per-claim state-of-the-debate notes with sources (append-only)"),
        ("resources.jsonl", "curated external resource directory (append-only)"),
    ]:
        src = ROOT / "content" / "data" / name
        if src.exists():
            shutil.copy(src, d / name)
            content_files.append((name, desc))
    shutil.copy(ROOT / "research" / "paper" / "evidence_table.csv", d / "evidence_table.csv")
    # JSON arrays (fetch-friendly)
    (d / "signatures.json").write_text(
        json.dumps(sigs, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "papers.json").write_text(
        json.dumps(papers, ensure_ascii=False, indent=1), encoding="utf-8")
    # CSV for spreadsheet users
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "name", "affiliation", "source", "first_seen", "active", "category", "country"])
    for s in sigs:
        w.writerow([s.get("id"), s.get("name"), s.get("affiliation"), s.get("source"),
                    s.get("first_seen"), s.get("active"), s.get("category"), s.get("country")])
    (d / "signatures.csv").write_text(buf.getvalue(), encoding="utf-8")

    def size(name):
        kb = (d / name).stat().st_size / 1024
        return f"{kb / 1024:.1f} MB" if kb >= 1024 else f"{max(kb, 1):.0f} KB"

    files = [
        ("signatures.jsonl", "signature database, one JSON record per line (canonical)"),
        ("signatures.json", "same records as a single JSON array"),
        ("signatures.csv", "same records as CSV for spreadsheets"),
        ("history.csv", "per-run counts: date, on-site, tracked, new, deactivated"),
        ("papers.jsonl", "research paper database, one JSON record per line (canonical)"),
        ("papers.json", "same records as a single JSON array"),
        ("evidence_table.csv", "living paper's coded study database (69+ studies, one row each)"),
    ] + research_files + news_files + network_files + content_files
    rows = "".join(
        f'<tr><td class="nowrap"><a href="{f}">{f}</a></td><td>{esc(desc)}</td>'
        f'<td class="nowrap muted">{size(f)}</td></tr>'
        for f, desc in files
    )
    body = f"""
<h1>Data downloads</h1>
<p class="sub">The full databases behind this site, republished on every update.
All files are static — fetch them directly from this page's URL path
(e.g. <code>data/signatures.json</code>). CORS-friendly, no key needed.</p>
<div class="table-scroll">
<table class="db">
<thead><tr><th>File</th><th>Contents</th><th>Size</th></tr></thead>
<tbody>{rows}</tbody>
</table>
</div>

<h2>Signature record schema</h2>
<p class="small muted">id · name · affiliation · source (featured | public) ·
first_seen (YYYY-MM-DD) · active (bool) · category (Academia | Industry | Nonprofit |
Government | Independent | Student | Retired | Unknown) · country</p>

<h2>Paper record schema</h2>
<p class="small muted">source (openalex | arxiv | nber | manual) · source_id · doi · title ·
authors[{{name, institutions}}] · abstract · date · venue · url · cited_by ·
open_access · theme · seed_authors · seed_institutions · score · summary</p>

<h2>Paper explainer record schema</h2>
<p class="small muted">key (→ papers.jsonl) · question · approach · findings ·
limitations · method_type (theory | experiment | observational | macro-projection |
survey | review | policy-analysis | dataset-or-tool | commentary | other) ·
added · updated · ai_generated</p>

<h2>Paper appraisal record schema</h2>
<p class="small muted">key (→ papers.jsonl) · design ({" | ".join(assess.DESIGNS)}) ·
identification · sample · transparency · generalizability · relevance ·
decision_relevance (each high | medium | low | unclear) · red_flags[] · rationale ·
added · updated · ai_generated</p>

<h2>News article record schema</h2>
<p class="small muted">source (firecrawl | rss) · source_id · title · url · outlet ·
description · date · topic (Jobs &amp; Labor | Policy &amp; Regulation | Economy &amp;
Growth | Business &amp; Industry | Inequality &amp; Society | Other) ·
region (us | eu | global) · score · collected · summary</p>
"""
    (d / "index.html").write_text(
        page("Data · AI & the Economy", "data", body), encoding="utf-8"
    )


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

PERSONAS = [
    ("layperson", "Just curious", "A plain-language route through what the fuss is about — about an hour, no jargon."),
    ("policymaker", "Policymaker or analyst", "Straight to the claims, the evidence behind each, and the policy toolkit."),
    ("academic", "Researcher", "Skip the scaffolding: the living paper, the coded evidence table, the raw corpus."),
    ("journalist", "Journalist", "Who to quote, what they have actually documented, and the numbers worth citing."),
    ("educator", "Student or teacher", "A structured route with self-check questions along the way."),
]

STRAND_LABELS = {
    "theory-foundational": "Theory",
    "micro-experimental": "Lab & field experiments",
    "micro-observational": "Firm & worker data",
    "macro-projection": "Macro projections",
}

LEVELS = [("intro", "Start with these"), ("intermediate", "Going deeper"), ("advanced", "Advanced")]

PAGE_LABELS = {
    "paper": "The living paper", "research": "Evidence database",
    "network": "The author network", "signatures": "Signature database",
    "dashboard": "Signature dashboard", "news": "News feed",
    "digests": "Daily digests", "data": "Data downloads",
    "learn/glossary": "Glossary", "letter": "The open letter",
    "debate": "The debate", "people": "People", "briefing": "Weekly briefing",
}


def load_optional_jsonl(path):
    return load_jsonl(path) if path.exists() else []


def latest_by(records, *keys):
    """Append-only stores: the last record per key wins.
    Single key → plain-keyed dict; multiple keys → tuple-keyed."""
    out = {}
    for r in records:
        k = r.get(keys[0]) if len(keys) == 1 else tuple(r.get(k) for k in keys)
        out[k] = r
    return out


def root_links(html_text, root):
    """Editorial markdown writes internal links site-root-relative
    (e.g. debate/jobs/ or learn/glossary/#term); resolve them for the
    rendering page's depth. External, anchor, and already-relative links
    pass through untouched."""
    def fix(m):
        url = m.group(1)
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
    return (f'<details class="small"><summary>{esc(heading)} ({len(items)})</summary>'
            f'<ul>{"".join(items)}</ul></details>')


def load_evidence_rows():
    path = ROOT / "research" / "paper" / "evidence_table.csv"
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build_project_refs(claim_notes, stance_latest, evidence_rows, explainers, graph):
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
    for e in explainers.values():
        add(e.get("sources"), f"Explainer: {e.get('title') or e.get('id')}",
            f"learn/{e.get('slug') or ''}/")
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


def build_letter(sigs):
    d = OUT / "letter"
    d.mkdir(parents=True, exist_ok=True)
    md_path = ROOT / "content" / "letter.md"
    if md_path.exists():
        content = md_to_html(md_path.read_text(encoding="utf-8"))
    else:
        content = '<p class="muted">Letter text not collected yet.</p>'
    active = [s for s in sigs if s.get("active", True)]
    countries = {s.get("country") for s in active if s.get("country") and s.get("country") != "Unknown"}
    featured = sum(1 for s in active if s.get("source") == "featured")
    body = f"""
<div class="md">{content}</div>

<h2>Who signed</h2>
<div class="tiles">
  <div class="tile"><div class="label">Signatures</div><div class="value">{len(active):,}</div>
    <div class="ctx">currently on the letter</div></div>
  <div class="tile"><div class="label">Countries</div><div class="value">{len(countries)}</div>
    <div class="ctx">of affiliation, where classified</div></div>
  <div class="tile"><div class="label">Featured</div><div class="value">{featured}</div>
    <div class="ctx">signatories highlighted by the letter itself</div></div>
</div>
<div class="cards">
  <a class="card" href="../signatures/"><div class="t">✍️ Browse every signature</div>
    <div class="d">Search and filter all tracked signatories by name, affiliation,
    category, and country.</div></a>
  <a class="card" href="../dashboard/"><div class="t">📊 Signature dashboard</div>
    <div class="d">Charts: category and country breakdowns, world map,
    representation analysis.</div></a>
</div>
"""
    (d / "index.html").write_text(
        page("The letter · AI & the Economy", "letter", body), encoding="utf-8")


def build_about():
    d = OUT / "about"
    d.mkdir(parents=True, exist_ok=True)
    body = """
<h1>About this site</h1>
<p class="sub">An unofficial field guide to the debate about AI's economic impact,
grown out of tracking the <a href="https://wemustactnow.ai">wemustactnow.ai</a> open letter.
Not affiliated with the letter's organizers.</p>

<h2>What this is</h2>
<p>The site is neutral on the debate itself and opinionated only about curation:
it maps who the researchers are, what they have publicly documented, what the
evidence says, and where to go next. It takes no position on whether any claim
is right.</p>

<h2>Where the data comes from</h2>
<p class="small">Signatures are scraped daily from wemustactnow.ai (removed names are kept,
marked inactive). Papers are collected daily from OpenAlex, arXiv, and NBER, seeded from the
signatories' institutions and names. News comes from geo-targeted news search and public RSS
feeds. The co-authorship network is built from the seed authors' OpenAlex back-catalogs. All
raw stores are downloadable on the <a href="../data/">data page</a>.</p>

<h2>How the AI is used — and labeled</h2>
<p class="small">Collection scripts never call AI models. Instead, a scheduled AI agent
(a Claude session) runs the pipeline: it classifies signatures, summarizes papers and news,
codes researcher stances, and writes the editorial layer — explainers, the glossary, learning
paths, claim notes, profiles, per-paper structured explainers (the question / approach /
findings breakdowns on paper overview pages), and weekly briefings. Everything it writes
passes a validating merge script before it can appear here, and is marked with an
<span class="ai-chip">AI-written</span> chip.</p>

<h2 id="decision-models">Decision models: validity &amp; usefulness</h2>
<p class="small">Every collected paper gets two transparent scores (0–100) and a curation
decision, computed by <a
href="https://github.com/bob-rietveld/wemustactnow/blob/main/research/scripts/assess.py">research/scripts/assess.py</a>.
<strong>Validity</strong> asks how much weight the study can bear: its design (randomized
trials and quasi-experiments rate highest, loosely following the Maryland Scientific Methods
Scale), its outlet (journal, working paper, preprint, report), its sample, transparency
(preregistration, open data), citations per year, and generalizability.
<strong>Usefulness</strong> asks how much it helps a reader here: its focus on economic
outcomes, its link to a debate claim, whether it reports quantified estimates, recency, a
signatory connection, and whether the guide already cites it. A fixed matrix turns the two
into core, supporting, use-with-caution, background, or low-priority.</p>
<p class="small">Scores start from fixed rules over the abstract and metadata. The scheduled AI
agent then appraises papers from their abstracts, rating each criterion from a fixed scale and
flagging caveats such as convenience samples or outcomes that aren't economic; those
appraisals pass a validating merge script and are marked <span class="ai-chip">AI-written</span>.
Criteria that can't be judged are shown as n/a and don't count for or against a paper. The
scores are a curation aid for weighting evidence, not a verdict on any author or finding.</p>

<h2>Editorial rules</h2>
<ul class="small">
<li><strong>Evidence-cited.</strong> Editorial records without sources are rejected at merge time.</li>
<li><strong>Documented positions only.</strong> A researcher's stance is coded solely from what
they have published or publicly said, always with a citation — never inferred from their
signature alone, and never a judgment about them as a person.</li>
<li><strong>Unknown by default.</strong> Absence of a coded position means we found no documented
evidence — it is not neutrality, and it is not agreement. Every stance display shows its
denominator.</li>
<li><strong>Fixed taxonomies.</strong> Claims, stance values, sectors, themes, and topics are
frozen so daily updates stay comparable over time.</li>
<li><strong>Append-only.</strong> Records are never silently rewritten; revisions append a new
dated record, so every change is in the <a
href="https://github.com/bob-rietveld/wemustactnow">public git history</a>.</li>
</ul>

<h2>Corrections</h2>
<p class="small">If something about you or your work is wrong, please
<a href="https://github.com/bob-rietveld/wemustactnow/issues">open an issue</a> — corrections
are applied as new dated records, and the history stays auditable.</p>
"""
    (d / "index.html").write_text(
        page("About · AI & the Economy", "", body), encoding="utf-8")


def build_learn(explainers, glossary, papers_by_key):
    d = OUT / "learn"
    d.mkdir(parents=True, exist_ok=True)
    exps = sorted(explainers.values(), key=lambda e: e.get("title") or "")
    terms = sorted(glossary.values(), key=lambda g: (g.get("term") or "").lower())

    # index
    sections = []
    for level, label in LEVELS:
        cards = []
        for e in exps:
            if e.get("level") != level:
                continue
            mins = e.get("reading_min") or 5
            cards.append(
                f'<a class="card" href="{esc(e["slug"])}/"><div class="t">{esc(e["title"])}</div>'
                f'<div class="d">{esc(e.get("summary") or "")}</div>'
                f'<div class="d muted">{mins} min read</div></a>')
        if cards:
            sections.append(f'<h2>{esc(label)}</h2><div class="cards">{"".join(cards)}</div>')
    glossary_card = (
        f'<h2>Glossary</h2><div class="cards"><a class="card" href="glossary/">'
        f'<div class="t">📖 Glossary</div><div class="d">{len(terms)} terms, from plain-language '
        'basics to the technical vocabulary the papers use.</div></a></div>' if terms else "")
    empty = ('<p class="muted">Explainers are being written by the daily pipeline — '
             'check back soon.</p>' if not exps else "")
    body = f"""
<h1>Learn</h1>
<p class="sub">Short, plain-language explainers of the ideas behind the debate — each one
evidence-cited and {ai_chip()}. Start at the top; each level assumes the one before it.</p>
{empty}{"".join(sections)}{glossary_card}
"""
    (d / "index.html").write_text(page("Learn · AI & the Economy", "learn", body), encoding="utf-8")

    # explainer pages
    for e in exps:
        ed = d / e["slug"]
        ed.mkdir(parents=True, exist_ok=True)
        mins = e.get("reading_min") or 5
        srcs = render_sources(e.get("sources"), papers_by_key)
        body = f"""
<h1>{esc(e["title"])} {ai_chip("../..")}</h1>
<p class="sub">{esc(e.get("summary") or "")} · {mins} min read</p>
<div class="md">{emd(e.get("body_md"), "../..")}</div>
{srcs}
<p><a href="../">← All explainers</a></p>
"""
        (ed / "index.html").write_text(
            page(f'{e["title"]} · AI & the Economy', "learn", body, root="../.."), encoding="utf-8")

    # glossary
    if terms:
        gd = d / "glossary"
        gd.mkdir(parents=True, exist_ok=True)
        sections = []
        for level, label in LEVELS:
            entries = []
            for g in terms:
                if g.get("level") != level:
                    continue
                long_def = g.get("long_def_md") or ""
                more = (f'<details class="small"><summary>more</summary>'
                        f'<div class="md">{root_links(md_to_html(long_def), "../..")}</div></details>' if long_def else "")
                entries.append(
                    f'<h4 id="{esc(g["id"])}">{esc(g["term"])}</h4>'
                    f'<p class="small">{esc(g.get("short_def") or "")}</p>{more}')
            if entries:
                sections.append(f"<h2>{esc(label)}</h2>{''.join(entries)}")
        body = f"""
<h1>Glossary {ai_chip("../..")}</h1>
<p class="sub">The vocabulary of the debate, in plain language first. Link to any term
directly with its anchor (e.g. <code>#productivity</code>).</p>
{"".join(sections)}
<p><a href="../">← Learn</a></p>
"""
        (gd / "index.html").write_text(
            page("Glossary · AI & the Economy", "learn", body, root="../.."), encoding="utf-8")


def _step_target(step, ctx):
    """Resolve a path step to (href, label) from the depth-2 path page."""
    kind, ref = step.get("kind"), str(step.get("ref") or "")
    root = "../.."
    if kind == "explainer":
        e = ctx["explainers"].get(ref)
        return (f"{root}/learn/{e['slug']}/", e["title"]) if e else (None, ref)
    if kind == "glossary":
        g = ctx["glossary"].get(ref)
        return (f"{root}/learn/glossary/#{ref}", g["term"] if g else ref)
    if kind == "claim":
        return (f"{root}/debate/{ref}/", CLAIM_QUESTIONS.get(ref, ref))
    if kind == "paper":
        p = ctx["papers_by_key"].get(ref)
        if p:
            return (p.get("url") or f"{root}/research/", p.get("title") or ref)
        return (None, ref)
    if kind == "profile":
        person = ctx["people"].get(ref)
        return (f"{root}/people/{ref}/", person["name"]) if person else (f"{root}/network/", ref)
    if kind == "page":
        key = ref.strip("/")
        return (f"{root}/{ref.lstrip('/')}", PAGE_LABELS.get(key, key or "page"))
    if kind == "external":
        return (ref, step.get("title") or ref)
    return (None, ref)


def build_start(paths, ctx):
    d = OUT / "start"
    d.mkdir(parents=True, exist_ok=True)
    by_persona = {}
    lists = []
    for p in paths.values():
        if p.get("persona") == "list":
            lists.append(p)
        else:
            by_persona[p.get("persona")] = p

    persona_cards = []
    for pid, label, blurb in PERSONAS:
        target = f"{pid}/" if pid in by_persona else None
        if target:
            persona_cards.append(
                f'<a class="card" href="{target}"><div class="t">{esc(label)}</div>'
                f'<div class="d">{esc(blurb)}</div></a>')
        else:
            persona_cards.append(
                f'<div class="card"><div class="t">{esc(label)}</div>'
                f'<div class="d">{esc(blurb)}</div>'
                '<div class="d muted">Path coming soon.</div></div>')
    list_cards = "".join(
        f'<a class="card" href="{esc(p["id"])}/"><div class="t">📚 {esc(p["title"])}</div>'
        f'<div class="d">{esc((p.get("intro_md") or "").split(chr(10))[0][:160])}</div></a>'
        for p in lists)
    lists_html = f'<h2>Reading lists</h2><div class="cards">{list_cards}</div>' if list_cards else ""
    body = f"""
<h1>Start here</h1>
<p class="sub">Pick the route that matches you — each is a short, ordered path through this
site and the primary sources, with honest time estimates. Curation is {ai_chip()}.</p>
<div class="cards">{"".join(persona_cards)}</div>
{lists_html}
"""
    (d / "index.html").write_text(page("Start here · AI & the Economy", "start", body), encoding="utf-8")

    def write_path_page(slug, p):
        pd = d / slug
        pd.mkdir(parents=True, exist_ok=True)
        steps_html = []
        for i, st in enumerate(p.get("steps") or [], 1):
            href, label = _step_target(st, ctx)
            title = (f'<a href="{esc(href)}">{esc(label)}</a>' if href
                     else f'{esc(label)} <span class="muted">(coming soon)</span>')
            mins = st.get("minutes")
            mins_html = f'<div class="min">~{mins} min</div>' if mins else ""
            why = st.get("why_md") or ""
            steps_html.append(
                f'<div class="path-step"><div class="n">{i}</div><div>'
                f'<div class="t">{title}</div>'
                f'<div class="why">{einline(why, "../..")}</div>{mins_html}</div></div>')
        checks = ""
        qs = p.get("check_questions") or []
        if qs:
            items = "".join(
                f'<details><summary>{esc(q.get("q") or "")}</summary>'
                f'<p class="small">{einline(q.get("a"), "../..")}</p></details>' for q in qs)
            checks = f'<h2>Check yourself</h2>{items}'
        total = sum(st.get("minutes") or 0 for st in p.get("steps") or [])
        total_html = f' · about {total} minutes in total' if total else ""
        body = f"""
<h1>{esc(p.get("title") or slug)} {ai_chip("../..")}</h1>
<div class="sub md">{emd(p.get("intro_md"), "../..")}</div>
<p class="small muted">{len(p.get("steps") or [])} steps{total_html}.</p>
{"".join(steps_html)}
{checks}
<p><a href="../">← All paths</a> · <a href="../../resources/">Where to go next →</a></p>
"""
        (pd / "index.html").write_text(
            page(f'{p.get("title") or slug} · AI & the Economy', "start", body, root="../.."),
            encoding="utf-8")

    for pid, p in by_persona.items():
        if pid:
            write_path_page(pid, p)
    for p in lists:
        write_path_page(p["id"], p)


def build_resources(resources):
    d = OUT / "resources"
    d.mkdir(parents=True, exist_ok=True)
    kinds = ["report", "book", "course", "podcast", "newsletter", "dataset", "organization"]
    kind_labels = {
        "report": "Reports & series", "book": "Books & essays", "course": "Courses",
        "podcast": "Podcasts", "newsletter": "Newsletters", "dataset": "Datasets",
        "organization": "Organizations",
    }
    entries = sorted(resources.values(), key=lambda r: (r.get("title") or "").lower())
    sections = []
    for kind in kinds:
        cards = []
        for r in entries:
            if r.get("kind") != kind:
                continue
            org = f' · {esc(r["org"])}' if r.get("org") else ""
            cards.append(
                f'<a class="card" href="{esc(r.get("url") or "")}">'
                f'<div class="t">{esc(r.get("title") or "")}</div>'
                f'<div class="d">{einline(r.get("note_md"), "..")}</div>'
                f'<div class="d muted">{esc(r.get("level") or "")}{org}</div></a>')
        if cards:
            sections.append(f'<h2>{kind_labels[kind]}</h2><div class="cards">{"".join(cards)}</div>')
    empty = ('<p class="muted">The resource directory is being curated — check back soon.</p>'
             if not entries else "")
    body = f"""
<h1>Where to go next</h1>
<p class="sub">Hand-picked external starting points — the durable reports, books, courses, and
organizations worth your time once you outgrow this site. Curation is {ai_chip()}.</p>
{empty}{"".join(sections)}
"""
    (d / "index.html").write_text(
        page("Resources · AI & the Economy", "start", body), encoding="utf-8")


def build_debate(claim_notes, stance_latest, graph, papers, papers_by_key, evidence_rows, slugs):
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

    # ---- index: state of the debate
    rows = []
    cards = []
    for c in CLAIMS_ORDER:
        groups = stances_for(c)
        coded = sum(len(v) for v in groups.values())
        counts = " · ".join(
            f'<span class="stance-badge {s}">{len(groups[s])}</span> {STANCE_LABELS[s]}'
            for s in STANCE_ORDER if groups[s])
        counts = counts or '<span class="muted">no positions coded yet</span>'
        note = claim_notes.get(c)
        blurb = einline(note.get("summary_md"), "..") if note else esc(claim_texts.get(c, ""))
        rows.append(
            f'<tr><td><a href="{c}/">{esc(CLAIM_QUESTIONS[c])}</a></td>'
            f'<td>{counts}</td><td class="nowrap muted">{coded} of {n_nodes}</td></tr>')
        cards.append(
            f'<a class="card" href="{c}/"><div class="t">{esc(CLAIM_QUESTIONS[c])}</div>'
            f'<div class="d">{blurb}</div></a>')
    body = f"""
<h1>The debate</h1>
<p class="sub">Researchers genuinely disagree about AI's economic impact. This section maps the
five recurring claims: what each side has documented, what the evidence shows, and who stands
where — always with citations, never inferred. Claim summaries are {ai_chip()}.</p>
<div class="cards">{"".join(cards)}</div>

<h2>State of the debate</h2>
<div class="table-scroll"><table class="db">
<thead><tr><th>Claim</th><th>Documented positions</th><th>Coded</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>
<p class="small muted">"Coded" counts researchers whose <em>published, documented</em> position an
AI agent has classified, with cited evidence, out of the {n_nodes} researchers mapped in
<a href="../network/">the author network</a>. Uncoded means no documented evidence has been
reviewed yet — not agreement, and not neutrality. Positions are append-only and dated, so this
table will show movement over time.</p>
"""
    (d / "index.html").write_text(
        page("The debate · AI & the Economy", "debate", body), encoding="utf-8")

    # ---- per-claim pages
    for c in CLAIMS_ORDER:
        cd = d / c
        cd.mkdir(parents=True, exist_ok=True)
        note = claim_notes.get(c)
        groups = stances_for(c)
        coded = sum(len(v) for v in groups.values())

        note_html = ""
        if note:
            parts = [f'<div class="md">{emd(note.get("summary_md"), "../..")}</div>']
            if note.get("agree_md"):
                parts.append(f'<h2>The case for <span class="stance-badge agree">agree</span></h2>'
                             f'<div class="md">{emd(note["agree_md"], "../..")}</div>')
            if note.get("disagree_md"):
                parts.append(f'<h2>The case against <span class="stance-badge disagree">disagree</span></h2>'
                             f'<div class="md">{emd(note["disagree_md"], "../..")}</div>')
            if note.get("open_questions_md"):
                parts.append(f'<h2>Open questions</h2>'
                             f'<div class="md">{emd(note["open_questions_md"], "../..")}</div>')
            parts.append(render_sources(note.get("sources"), papers_by_key))
            note_html = "".join(parts)

        # evidence section
        facts = []
        ev_html = ""
        if c == "productivity" and evidence_rows:
            micro = [r for r in evidence_rows if r.get("strand") == "micro-experimental"]
            effects = _floats(micro, "effect_pct")
            med = _median(effects)
            if med is not None:
                facts.append((f"+{med:.0f}%", "median task-level gain in controlled experiments"))
            facts.append((str(len(evidence_rows)), "studies coded in the living paper"))
        if c == "pace" and evidence_rows:
            macro = [r for r in evidence_rows if r.get("strand") == "macro-projection"]
            lows, highs = _floats(macro, "macro_pp_low"), _floats(macro, "macro_pp_high")
            if lows and highs:
                facts.append((f"{min(lows):g}–{max(highs):g} pp",
                              "range of annual growth-effect projections — the disagreement itself"))
        facts_html = "".join(
            f'<div class="keyfact"><div class="num">{esc(n)}</div><div class="what">{esc(w)}</div></div>'
            for n, w in facts)
        if facts_html:
            facts_html = f'<div class="keyfacts">{facts_html}</div>'

        if c in ("productivity", "pace") and evidence_rows:
            strands = ["micro-experimental", "micro-observational", "macro-projection"] \
                if c == "productivity" else ["macro-projection"]
            blocks = []
            for strand in strands:
                srows = [r for r in evidence_rows if r.get("strand") == strand]
                srows.sort(key=lambda r: -(int(r.get("cited_by") or 0)))
                items = []
                for r in srows[:4]:
                    url = r.get("url") or ""
                    t = f'<a href="{esc(url)}">{esc(r.get("title") or "")}</a>' if url else esc(r.get("title") or "")
                    items.append(f'<li>{t} <span class="muted">({esc(r.get("authors_short") or "")}, '
                                 f'{esc(r.get("year") or "")})</span><br>'
                                 f'<span class="small muted">{esc(r.get("effect_summary") or "")}</span></li>')
                if items:
                    blocks.append(f'<h4>{STRAND_LABELS.get(strand, strand)}</h4><ul class="small">{"".join(items)}</ul>')
            ev_html = (f'<h2>What the evidence says</h2>{facts_html}{"".join(blocks)}'
                       f'<p class="small muted">From the coded studies in '
                       f'<a href="../../paper/">the living paper</a> — see its evidence table for all rows.</p>')
        else:
            theme = CLAIM_THEME[c]
            tp = [p for p in papers if p.get("theme") == theme]
            tp.sort(key=lambda p: -(p.get("score") or 0))
            items = []
            for p in tp[:6]:
                url = p.get("url") or ""
                t = f'<a href="{esc(url)}">{esc(p.get("title") or "")}</a>' if url else esc(p.get("title") or "")
                venue = p.get("venue") or p.get("source") or ""
                slug = slugs.get(p.get("key"))
                ov = (f' · <a class="small" href="../../research/p/{slug}/">overview</a>'
                      if slug else "")
                items.append(f'<li>{t} <span class="muted">({esc(venue)}, {esc((p.get("date") or "")[:4])})</span>{ov}</li>')
            if items:
                ev_html = (f'<h2>What the research covers</h2>{facts_html}<ul class="small">{"".join(items)}</ul>'
                           f'<p class="small muted">The most relevant papers tagged '
                           f'"{esc(theme)}" — <a href="../../research/">browse all of them</a>.</p>')

        # who stands where
        who = []
        for s in STANCE_ORDER:
            for aid, r in sorted(groups[s], key=lambda x: x[0]):
                node = nodes.get(aid) or {}
                name = node.get("name") or aid
                person_dir = OUT / "people" / aid
                link = f"../../people/{aid}/" if person_dir.exists() else "../../network/"
                ev = render_sources(r.get("evidence"), papers_by_key, heading="Evidence")
                who.append(
                    f'<div class="paper"><span class="stance-badge {s}">{STANCE_LABELS[s]}</span> '
                    f'<a href="{link}"><strong>{esc(name)}</strong></a>'
                    f'<span class="muted small"> · {esc(node.get("inst") or "")}</span>'
                    f'<p class="small" style="margin:6px 0 4px">{esc(r.get("rationale") or "")}</p>{ev}</div>')
        who_html = "".join(who) or '<p class="muted">No positions coded for this claim yet.</p>'

        body = f"""
<h1>{esc(CLAIM_QUESTIONS[c])}</h1>
<p class="sub">The claim, as coded: <em>“{esc(claim_texts.get(c, c))}”</em></p>
{note_html}
{ev_html}
<h2>Who stands where</h2>
<p class="small muted">Documented positions only, coded with cited evidence by an AI agent —
{coded} of {n_nodes} mapped researchers so far. Everyone else is <em>unknown</em>: no reviewed
evidence, which is neither agreement nor neutrality.</p>
{who_html}
<p><a href="../../network/">See this claim on the author network →</a> ·
<a href="../">← All claims</a></p>
"""
        (cd / "index.html").write_text(
            page(f"{CLAIM_QUESTIONS[c]} · AI & the Economy", "debate", body, root="../.."),
            encoding="utf-8")


def build_people(people, graph, stance_latest, papers, papers_by_key, sigs):
    d = OUT / "people"
    d.mkdir(parents=True, exist_ok=True)
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
    n_nodes = (graph or {}).get("stats", {}).get("nodes", len(nodes))
    profiled = [p for p in people.values() if p.get("author_id") in nodes]
    profiled.sort(key=lambda p: (p.get("name") or "").lower())

    # profile pages first (so build_debate's existence check sees them if reordered later)
    for p in profiled:
        aid = p["author_id"]
        node = nodes.get(aid) or {}
        pd = d / aid
        pd.mkdir(parents=True, exist_ok=True)
        badges = []
        if node.get("sig"):
            badges.append('<span class="badge">signatory</span>')
        if node.get("sector"):
            badges.append(f'<span class="badge gray">{esc(node["sector"])}</span>')
        if node.get("country") and node.get("country") != "Unknown":
            badges.append(f'<span class="badge gray">{esc(node["country"])}</span>')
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
                    f'<div class="paper"><div class="small muted">{esc(CLAIM_QUESTIONS[c])}</div>'
                    f'<span class="stance-badge {esc(s)}">{STANCE_LABELS.get(s, s)}</span>'
                    f'<p class="small" style="margin:6px 0 4px">{why}</p>{ev}</div>')
            else:
                stances_html.append(
                    f'<div class="paper"><div class="small muted">{esc(CLAIM_QUESTIONS[c])}</div>'
                    f'<span class="stance-badge unknown">unknown</span> '
                    f'<span class="small muted">no documented evidence reviewed</span></div>')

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
            works.append(f'<li>{t} <span class="muted small">tracked in the evidence database</span></li>')
        works_html = f'<h2>Selected work</h2><ul class="small">{"".join(works)}</ul>' if works else ""

        meta = []
        if node.get("works"):
            meta.append(f'{node["works"]} works in the co-authorship map')
        if node.get("cites"):
            meta.append(f'{node["cites"]:,} citations across them')
        meta_html = f'<p class="small muted">{" · ".join(meta)}</p>' if meta else ""

        body = f"""
<h1>{esc(p.get("name") or aid)}</h1>
<p class="sub">{esc(p.get("role_line") or node.get("inst") or "")} {"".join(badges)}</p>
{links_html}
<div class="md">{emd(p.get("bio_md"), "../..")}</div>
<p class="small">{ai_chip("../..")} — documented facts only; sources below.</p>
{render_sources(p.get("sources"), papers_by_key)}
{meta_html}
<h2>Documented positions</h2>
{"".join(stances_html)}
{works_html}
<p><a href="../../network/">See them on the author network →</a> · <a href="../">← All profiles</a> ·
<span class="small muted">Something wrong? <a
href="https://github.com/bob-rietveld/wemustactnow/issues">Request a correction</a>.</span></p>
"""
        (pd / "index.html").write_text(
            page(f'{p.get("name") or aid} · AI & the Economy', "people", body, root="../.."),
            encoding="utf-8")

    # index
    rows = []
    for p in profiled:
        aid = p["author_id"]
        node = nodes.get(aid) or {}
        n_stances = sum(1 for c in CLAIMS_ORDER
                        if (stance_latest.get((aid, c)) or {}).get("stance") not in (None, "unknown"))
        sig = "✓" if node.get("sig") else ""
        rows.append(
            f'<tr><td><a href="{aid}/">{esc(p.get("name") or aid)}</a></td>'
            f'<td>{esc(p.get("role_line") or node.get("inst") or "")}</td>'
            f'<td class="nowrap">{sig}</td><td class="nowrap">{n_stances} of 5</td></tr>')
    table = (f'<div class="table-scroll"><table class="db">'
             f'<thead><tr><th>Name</th><th>Role</th><th>Signatory</th><th>Positions coded</th></tr></thead>'
             f'<tbody>{"".join(rows)}</tbody></table></div>' if rows else
             '<p class="muted">Profiles are being written by the weekly pipeline — check back soon. '
             'Meanwhile, the full cast is on <a href="../network/">the author network</a>.</p>')
    body = f"""
<h1>People</h1>
<p class="sub">Profiles of the researchers behind the debate — who they are, what they have
documented, and where they stand on the five claims. {len(profiled)} of {n_nodes} mapped
researchers profiled so far; profiles are {ai_chip()}, built from cited sources only.</p>
{table}
<div class="cards" style="margin-top:20px">
  <a class="card" href="../network/"><div class="t">🕸️ The author network</div>
    <div class="d">All {n_nodes} researchers: who works with whom, and who agrees or disagrees,
    claim by claim.</div></a>
  <a class="card" href="../signatures/"><div class="t">✍️ Every signatory</div>
    <div class="d">The full signature database behind the seed set.</div></a>
</div>
"""
    (d / "index.html").write_text(
        page("People · AI & the Economy", "people", body), encoding="utf-8")


def build_briefings():
    src_dir = ROOT / "briefing" / "briefings"
    d = OUT / "briefing"
    d.mkdir(parents=True, exist_ok=True)
    briefs = sorted(src_dir.glob("*.md"), reverse=True) if src_dir.exists() else []
    for md_file in briefs:
        content = md_to_html(md_file.read_text(encoding="utf-8"))
        body = f'<div class="md">{content}</div>\n<p><a href="./">← All briefings</a></p>'
        (d / f"{md_file.stem}.html").write_text(
            page(f"Briefing {md_file.stem} · AI & the Economy", "briefing", body), encoding="utf-8")
    latest_html = ""
    if briefs:
        latest_html = (f'<div class="md">{md_to_html(briefs[0].read_text(encoding="utf-8"))}</div>')
        archive = "".join(f'<a class="badge" href="{p.stem}.html">{p.stem}</a> ' for p in briefs[1:13])
        if archive:
            latest_html += f'<h2>Earlier briefings</h2><p>{archive}</p>'
    else:
        latest_html = '<p class="muted">The first weekly briefing is on its way.</p>'
    body = f"""
<h1>Weekly briefing</h1>
<p class="sub">One readable update a week: what changed in the research, the news, and the
debate — so you can stay current without following the daily feeds. The narrative is
{ai_chip()} from that week's collected data.</p>
{latest_html}
<h2>Want the daily firehose?</h2>
<div class="cards">
  <a class="card" href="../digests/"><div class="t">📰 Daily research digests</div>
    <div class="d">Every day's new papers, summarized.</div></a>
  <a class="card" href="../news/"><div class="t">🗞️ News feed</div>
    <div class="d">US &amp; EU coverage of AI, jobs, and regulation, tagged daily.</div></a>
</div>
"""
    (d / "index.html").write_text(
        page("Briefing · AI & the Economy", "briefing", body), encoding="utf-8")
    return [p.stem for p in briefs]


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
build; read it on <a href="https://bob-rietveld.github.io/wemustactnow/paper/">the live
site</a>, or the source at
<a href="https://github.com/bob-rietveld/wemustactnow/tree/main/research/paper">research/paper/</a>.</p>
"""
    (d / "index.html").write_text(
        page("Living paper · AI & the Economy", "research", body), encoding="utf-8")


def build_index(sigs, papers, digest_names, graph, news,
                claim_notes, stance_latest, briefing_names, n_profiles, built_personas):
    active = [s for s in sigs if s.get("active", True)]
    countries = {s.get("country") for s in active if s.get("country") and s.get("country") != "Unknown"}
    latest_digest = digest_names[0] if digest_names else None
    latest_brief = briefing_names[0] if briefing_names else None
    n_nodes = (graph or {}).get("stats", {}).get("nodes", 0)
    claim_texts = (graph or {}).get("claims", {})
    last_paper = max(((p.get("collected") or p.get("date") or "")[:10] for p in papers), default="")

    persona_cards = "".join(
        f'<a class="card" href="start/{pid}/"><div class="t">{esc(label)}</div>'
        f'<div class="d">{esc(blurb)}</div></a>'
        if pid in built_personas else
        f'<a class="card" href="start/"><div class="t">{esc(label)}</div>'
        f'<div class="d">{esc(blurb)}</div></a>'
        for pid, label, blurb in PERSONAS)

    claim_cards = []
    for c in CLAIMS_ORDER:
        note = claim_notes.get(c)
        blurb = (einline(note.get("summary_md"), ".") if note
                 else esc(claim_texts.get(c, "")))
        coded = sum(1 for (aid, cl), r in stance_latest.items()
                    if cl == c and r.get("stance") in STANCE_ORDER)
        meta = (f'<div class="d muted">{coded} of {n_nodes} positions coded</div>'
                if n_nodes else "")
        claim_cards.append(
            f'<a class="card" href="debate/{c}/"><div class="t">{esc(CLAIM_QUESTIONS[c])}</div>'
            f'<div class="d">{blurb}</div>{meta}</a>')

    week_cards = []
    if latest_brief:
        week_cards.append(
            f'<a class="card" href="briefing/"><div class="t">🗓️ Weekly briefing — {latest_brief}</div>'
            '<div class="d">What changed this week in the research, the news, and the debate — '
            'one readable update.</div></a>')
    if latest_digest:
        week_cards.append(
            f'<a class="card" href="digests/{latest_digest}.html">'
            f'<div class="t">📰 Latest research digest — {latest_digest}</div>'
            '<div class="d">AI-written summaries of the most relevant new papers, published daily.</div></a>')
    if news:
        week_cards.append(
            '<a class="card" href="news/"><div class="t">🗞️ News feed</div>'
            '<div class="d">Daily US &amp; EU news on AI\'s impact on jobs, the economy, '
            'and regulation.</div></a>')
    week_html = (f'<h2>Staying current</h2><div class="cards">{"".join(week_cards)}</div>'
                 if week_cards else "")

    network_card = (
        '<a class="card" href="network/">'
        '<div class="t">🕸️ Author network</div>'
        '<div class="d">An interactive map of who works with whom — and who agrees or '
        'disagrees, claim by claim.</div></a>'
        if graph else ""
    )
    body = f"""
<h1>What is AI actually doing to the economy?</h1>
<p class="sub">Researchers genuinely disagree — about productivity, jobs, inequality, regulation,
and how fast any of it arrives. This site is a field guide to that debate: the evidence, the
people behind it, and where they part ways. It grew out of tracking the
<a href="https://wemustactnow.ai">wemustactnow.ai</a> open letter and its
{len(active):,} signatories.</p>

<h2>I am…</h2>
<div class="cards">{persona_cards}</div>

<h2>The debate at a glance</h2>
<div class="cards">{"".join(claim_cards)}</div>
{week_html}

<h2>Under the hood</h2>
<div class="tiles">
  <div class="tile"><div class="label">Signatures</div>
    <div class="value">{len(active):,}</div>
    <div class="ctx">from {len(countries)} countries — <a href="letter/">the letter</a></div></div>
  <div class="tile"><div class="label">Research papers</div>
    <div class="value">{len(papers):,}</div>
    <div class="ctx">tracked, updated {last_paper}</div></div>
  <div class="tile"><div class="label">Researchers mapped</div>
    <div class="value">{n_nodes}</div>
    <div class="ctx">{n_profiles} profiled so far</div></div>
</div>
<div class="cards">
  {network_card}
  <a class="card" href="paper/">
    <div class="t">📄 Living paper</div>
    <div class="d">A weekly-updated meta-overview of the AI-productivity evidence:
    coded studies, micro vs. macro tiers, regenerated stats and figures.</div></a>
  <a class="card" href="dashboard/">
    <div class="t">📊 Signature dashboard</div>
    <div class="d">Charts: category and country breakdowns, world map,
    representation analysis.</div></a>
  <a class="card" href="data/">
    <div class="t">⬇️ Data downloads</div>
    <div class="d">Every database behind this site (JSONL, JSON, CSV) — fetch directly, no key needed.</div></a>
</div>

<h2>How it works</h2>
<p class="small">A scheduled AI agent (a Claude session) runs the pipeline daily: it scrapes the
letter's signatories, collects new papers from OpenAlex, arXiv, and NBER, gathers news, and
writes the editorial layer — summaries, explainers, profiles, stance codings, and briefings.
Everything editorial is evidence-cited, validated before merge, and labeled
<span class="ai-chip">AI-written</span>; see <a href="about/">about &amp; methods</a>. This site is
rebuilt and redeployed on every push. Everything — code, data, and history — lives in
<a href="https://github.com/bob-rietveld/wemustactnow">the repository</a>.</p>
"""
    (OUT / "index.html").write_text(
        page("AI & the Economy — a field guide", "", body, root="."),
        encoding="utf-8",
    )


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    (OUT / ".nojekyll").write_text("")

    sigs = load_jsonl(ROOT / "data" / "signatures.jsonl")
    papers = load_jsonl(ROOT / "research" / "data" / "papers.jsonl")
    news_path = ROOT / "news" / "data" / "articles.jsonl"
    news = load_jsonl(news_path) if news_path.exists() else []
    graph_path = ROOT / "network" / "graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8")) if graph_path.exists() else None

    # papers_by_key resolves {"paper_key": ...} citations from both stores
    works = load_optional_jsonl(ROOT / "network" / "data" / "works.jsonl")
    papers_by_key = {w.get("key"): w for w in works if w.get("key")}
    papers_by_key.update({p.get("key"): p for p in papers if p.get("key")})

    cdata = ROOT / "content" / "data"
    glossary = latest_by(load_optional_jsonl(cdata / "glossary.jsonl"), "id")
    explainers = latest_by(load_optional_jsonl(cdata / "explainers.jsonl"), "id")
    paths = latest_by(load_optional_jsonl(cdata / "paths.jsonl"), "id")
    claim_notes = latest_by(load_optional_jsonl(cdata / "claim_notes.jsonl"), "claim")
    resources = latest_by(load_optional_jsonl(cdata / "resources.jsonl"), "id")
    people = latest_by(load_optional_jsonl(ROOT / "network" / "data" / "people.jsonl"), "author_id")
    stance_latest = latest_by(
        load_optional_jsonl(ROOT / "network" / "data" / "stances.jsonl"), "author_id", "claim")
    evidence_rows = load_evidence_rows()
    paper_explainers = latest_by(
        load_optional_jsonl(ROOT / "research" / "data" / "paper_explainers.jsonl"), "key")
    slugs = paper_slugs(papers)
    assessments = assess.assess_all(papers)
    project_refs = build_project_refs(claim_notes, stance_latest, evidence_rows,
                                      explainers, graph)

    build_dashboard()
    build_signatures(sigs)
    build_research(papers, slugs, assessments)
    if graph:
        build_network_page(graph)
    digest_names = build_digests()
    if news:
        build_news(news)

    build_letter(sigs)
    build_about()
    build_learn(explainers, glossary, papers_by_key)
    ctx = {"explainers": explainers, "glossary": glossary,
           "papers_by_key": papers_by_key, "people": people}
    build_start(paths, ctx)
    build_resources(resources)
    build_people(people, graph, stance_latest, papers, papers_by_key, sigs)
    build_debate(claim_notes, stance_latest, graph, papers, papers_by_key, evidence_rows, slugs)
    build_paper_pages(papers, slugs, paper_explainers, project_refs, assessments)
    briefing_names = build_briefings()
    build_paper_placeholder()

    build_data(sigs, papers, graph, news, assessments)
    built_personas = {p.get("persona") for p in paths.values() if p.get("persona") != "list"}
    build_index(sigs, papers, digest_names, graph, news,
                claim_notes, stance_latest, briefing_names, len(people), built_personas)

    n_files = sum(1 for _ in OUT.rglob("*") if _.is_file())
    total = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    for f in sorted(OUT.rglob("*.html")):
        mb = f.stat().st_size / 1024 / 1024
        if mb > 1.5:
            print(f"warning: {f.relative_to(OUT)} is {mb:.1f} MB — keep pages self-contained but slim")
    print(f"built _site/ — {n_files} files, {total / 1024 / 1024:.1f} MB "
          f"({len(sigs)} signatures, {len(papers)} papers "
          f"({len(paper_explainers)} with explainers), {len(news)} news articles, "
          f"{len(digest_names)} digests, {len(explainers)} explainers, {len(glossary)} terms, "
          f"{len(people)} profiles, {len(briefing_names)} briefings)")


if __name__ == "__main__":
    main()
