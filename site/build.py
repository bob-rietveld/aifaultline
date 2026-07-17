#!/usr/bin/env python3
"""Build the GitHub Pages site into _site/.

Stdlib only — no dependencies. Reads the two databases
(data/signatures.jsonl, research/data/papers.jsonl), the generated chart
dashboard (report/index.html) and the research digests, and emits a static
site:

  _site/
    index.html            landing page (stats + section links)
    dashboard/index.html  chart dashboard (copy of report/index.html + nav)
    signatures/index.html searchable signature database browser
    research/index.html   searchable research paper browser
    digests/index.html    digest index + one page per digest
    data/                 raw database downloads (jsonl/json/csv) + docs
"""
import csv
import html
import io
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"

esc = html.escape


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def embed_json(data):
    """JSON safe to inline inside a <script> tag."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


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
h1 { font-size: 24px; margin: 28px 0 6px; }
h2 { font-size: 18px; margin: 32px 0 10px; }
.sub { color: var(--ink-2); margin: 0 0 20px; font-size: 14px; }
.muted { color: var(--ink-3); }
.small { font-size: 13px; }

.site-nav { border-bottom: 1px solid var(--border); background: var(--surface-1); }
.site-nav .row { max-width: 960px; margin: 0 auto; padding: 10px 16px;
  display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
.site-nav .brand { font-weight: 650; color: var(--ink-1); font-size: 15px; }
.site-nav a.item { color: var(--ink-2); font-size: 14px; padding: 2px 0; }
.site-nav a.item:hover { color: var(--ink-1); text-decoration: none; }
.site-nav a.item.on { color: var(--ink-1); font-weight: 600;
  box-shadow: inset 0 -2px 0 var(--accent); }
.site-nav .theme-btn { margin-left: auto; cursor: pointer; border: 1px solid var(--border);
  background: transparent; color: var(--ink-2); border-radius: 6px;
  padding: 3px 9px; font-size: 13px; font-family: inherit; }
.site-nav .theme-btn:hover { color: var(--ink-1); }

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
"""

THEME_JS = """
(function () {
  var t = null;
  try { t = localStorage.getItem('theme'); } catch (e) {}
  if (t === 'dark' || t === 'light') document.documentElement.dataset.theme = t;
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
    ("Dashboard", "dashboard/", "dashboard"),
    ("Signatures", "signatures/", "signatures"),
    ("Research", "research/", "research"),
    ("Paper", "paper/", "paper"),
    ("Digests", "digests/", "digests"),
    ("Data", "data/", "data"),
]


def nav_html(active, root):
    items = []
    for label, href, key in NAV_ITEMS:
        cls = "item on" if key == active else "item"
        items.append(f'<a class="{cls}" href="{root}/{href}">{label}</a>')
    return (
        '<nav class="site-nav"><div class="row">'
        f'<a class="brand" href="{root}/index.html">✊ wemustactnow tracker</a>'
        + "".join(items)
        + '<button class="theme-btn" onclick="__toggleTheme()" title="Toggle light/dark">◐ theme</button>'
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
<footer>Unofficial tracker of <a href="https://wemustactnow.ai">wemustactnow.ai</a> signatures
and related research. Data updated daily by an automated pipeline ·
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
        f"<title>Dashboard · wemustactnow tracker</title>\n"
        f'<link rel="icon" href="{FAVICON}">\n'
        f"<style>{BASE_CSS}</style>\n"
        f"<script>{THEME_JS}</script>\n"
        + nav_html("dashboard", "..")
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
        page("Signatures · wemustactnow tracker", "signatures", body), encoding="utf-8"
    )


def build_research(papers):
    slim = []
    for p in papers:
        seed_authors = p.get("seed_authors") or []
        slim.append({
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
signatory as author. Raw files on the <a href="../data/">data page</a>.</p>

<div class="controls">
  <input type="search" id="q" placeholder="Search title, author, venue, abstract…">
  <select id="theme"><option value="">All themes</option></select>
  <select id="source"><option value="">All sources</option></select>
  <select id="sort">
    <option value="newest">Sort: newest</option>
    <option value="cites">Sort: citations</option>
    <option value="score">Sort: relevance score</option>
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
fillSelect('theme', 'th'); fillSelect('source', 's');

function apply() {{
  var q = $('q').value.trim().toLowerCase(),
      th = $('theme').value, src = $('source').value,
      seed = $('seedonly').checked, sort = $('sort').value;
  filtered = DATA.filter(function (r) {{
    if (th && r.th !== th) return false;
    if (src && r.s !== src) return false;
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
    score: function (a, b) {{ return b.sc - a.sc; }}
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
      (r.c ? ' <span class="muted small">' + r.c + ' citation' + (r.c === 1 ? '' : 's') + '</span>' : '') +
      '</div>' + note + '</div>';
  }}).join('');
  $('list').innerHTML = htmlOut;
  $('count').textContent = Math.min(shown, filtered.length) + ' shown of ' +
    filtered.length + ' matching (' + DATA.length + ' total)';
  $('more').hidden = shown >= filtered.length;
}}

['q', 'theme', 'source', 'sort', 'seedonly'].forEach(function (id) {{
  $(id).addEventListener('input', apply);
}});
$('more').addEventListener('click', function () {{ shown += PAGE; render(); }});
apply();
</script>
"""
    d = OUT / "research"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(
        page("Research · wemustactnow tracker", "research", body), encoding="utf-8"
    )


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
            page(f"Digest {name} · wemustactnow tracker", "digests", body), encoding="utf-8"
        )
        links.append(f'<li><a href="{name}.html">{name}</a></li>')
    body = f"""
<h1>Daily research digests</h1>
<p class="sub">Each day the pipeline collects new papers and an AI agent
summarizes the most relevant ones into a digest.</p>
<ul>{''.join(links) or '<li class="muted">No digests yet.</li>'}</ul>
"""
    (d / "index.html").write_text(
        page("Digests · wemustactnow tracker", "digests", body), encoding="utf-8"
    )
    return [p.stem for p in digests]


def build_data(sigs, papers):
    d = OUT / "data"
    d.mkdir(parents=True, exist_ok=True)
    # raw copies
    shutil.copy(ROOT / "data" / "signatures.jsonl", d / "signatures.jsonl")
    shutil.copy(ROOT / "data" / "history.csv", d / "history.csv")
    shutil.copy(ROOT / "research" / "data" / "papers.jsonl", d / "papers.jsonl")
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
    ]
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
<p class="small muted">source (openalex | arxiv | nber) · source_id · doi · title ·
authors[{{name, institutions}}] · abstract · date · venue · url · cited_by ·
open_access · theme · seed_authors · seed_institutions · score · summary</p>
"""
    (d / "index.html").write_text(
        page("Data · wemustactnow tracker", "data", body), encoding="utf-8"
    )


def build_index(sigs, papers, digest_names):
    active = [s for s in sigs if s.get("active", True)]
    countries = {s.get("country") for s in active if s.get("country") and s.get("country") != "Unknown"}
    seed_papers = [p for p in papers if p.get("seed_authors")]
    latest_digest = digest_names[0] if digest_names else None

    # last-updated = newest first_seen / collected date in the data itself
    last_sig = max((s.get("first_seen") or "" for s in sigs), default="")
    last_paper = max(((p.get("collected") or p.get("date") or "")[:10] for p in papers), default="")

    digest_link = (
        f'<a class="card" href="digests/{latest_digest}.html">'
        f'<div class="t">📰 Latest digest — {latest_digest}</div>'
        '<div class="d">AI-written summaries of the most relevant new papers, published daily.</div></a>'
        if latest_digest else ""
    )
    body = f"""
<h1>We Must Act Now — signature &amp; research tracker</h1>
<p class="sub">Unofficial daily tracker of the <a href="https://wemustactnow.ai">wemustactnow.ai</a>
open letter: who signed, from where — plus a growing database of academic research
on AI's impact on the economy, seeded from the signatories.</p>

<div class="tiles">
  <div class="tile"><div class="label">Signatures</div>
    <div class="value">{len(active):,}</div>
    <div class="ctx">tracked as of {last_sig}</div></div>
  <div class="tile"><div class="label">Countries</div>
    <div class="value">{len(countries)}</div>
    <div class="ctx">among classified signatures</div></div>
  <div class="tile"><div class="label">Research papers</div>
    <div class="value">{len(papers):,}</div>
    <div class="ctx">updated {last_paper}</div></div>
  <div class="tile"><div class="label">By signatories</div>
    <div class="value">{len(seed_papers)}</div>
    <div class="ctx">papers with a signatory author</div></div>
</div>

<h2>Explore</h2>
<div class="cards">
  <a class="card" href="dashboard/">
    <div class="t">📊 Dashboard</div>
    <div class="d">Charts: signatures over time, category and country breakdowns,
    world map, representation analysis.</div></a>
  <a class="card" href="signatures/">
    <div class="t">✍️ Signature database</div>
    <div class="d">Search and filter every tracked signature by name, affiliation,
    category, and country.</div></a>
  <a class="card" href="research/">
    <div class="t">📚 Research database</div>
    <div class="d">Browse papers on AI × economy, productivity, and policy by theme,
    source, and signatory authorship.</div></a>
  <a class="card" href="paper/">
    <div class="t">📄 Living paper</div>
    <div class="d">A weekly-updated meta-overview of the AI-productivity evidence:
    coded studies, micro vs. macro tiers, regenerated stats and figures.</div></a>
  <a class="card" href="digests/">
    <div class="t">📰 Daily digests</div>
    <div class="d">A daily AI-summarized digest of the most relevant new papers.</div></a>
  {digest_link}
  <a class="card" href="data/">
    <div class="t">⬇️ Data downloads</div>
    <div class="d">The raw databases (JSONL, JSON, CSV) — fetch them directly, no key needed.</div></a>
</div>

<h2>How it works</h2>
<p class="small">A scheduled Claude session runs the pipeline daily: it scrapes the
signatories of wemustactnow.ai, classifies new signatures with an AI agent (category
+ country), collects new papers from OpenAlex, arXiv, and NBER, summarizes the best
ones, and commits the results. This site is rebuilt and redeployed to GitHub Pages on
every push. Everything — code, data, and history — lives in
<a href="https://github.com/bob-rietveld/wemustactnow">the repository</a>.</p>
"""
    (OUT / "index.html").write_text(
        page("wemustactnow tracker — signatures & AI economy research", "", body, root="."),
        encoding="utf-8",
    )


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    (OUT / ".nojekyll").write_text("")

    sigs = load_jsonl(ROOT / "data" / "signatures.jsonl")
    papers = load_jsonl(ROOT / "research" / "data" / "papers.jsonl")

    build_dashboard()
    build_signatures(sigs)
    build_research(papers)
    digest_names = build_digests()
    build_data(sigs, papers)
    build_index(sigs, papers, digest_names)

    n_files = sum(1 for _ in OUT.rglob("*") if _.is_file())
    total = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"built _site/ — {n_files} files, {total / 1024 / 1024:.1f} MB "
          f"({len(sigs)} signatures, {len(papers)} papers, {len(digest_names)} digests)")


if __name__ == "__main__":
    main()
