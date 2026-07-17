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
    ("Network", "network/", "network"),
    ("News", "news/", "news"),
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
            page(f"News digest {md_file.stem} · wemustactnow tracker", "news", body),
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
        page("News · wemustactnow tracker", "news", body), encoding="utf-8"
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
  background:var(--surface-1); border:1px solid var(--grid); border-radius:8px; padding:6px 10px; }
.net-claimtext { font-size:14px; color:var(--ink-2); margin:2px 0 10px; }
.net-claimtext .known { color:var(--ink-3); }
.net-legend { display:flex; gap:16px; flex-wrap:wrap; font-size:12.5px; color:var(--ink-2);
  margin:8px 0 10px; align-items:center; }
.net-legend .it { display:inline-flex; align-items:center; gap:6px; }
.net-legend .dot { width:11px; height:11px; border-radius:50%; display:inline-block; }
.net-legend .line { width:20px; height:0; border-top:2.5px solid; display:inline-block; }
.net-stage { position:relative; background:var(--surface-1); border:1px solid var(--border);
  border-radius:10px; overflow:hidden; height:min(72vh,620px); }
.net-stage canvas { display:block; width:100%; height:100%; cursor:grab; touch-action:none; }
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
  if (e.touches) e.preventDefault();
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
  if (e.touches) e.preventDefault();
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
        page("Author network · wemustactnow tracker", "network", body)
        .replace("<style>", "<style>" + NETWORK_CSS, 1),
        encoding="utf-8",
    )


def build_data(sigs, papers, graph, news):
    d = OUT / "data"
    d.mkdir(parents=True, exist_ok=True)
    # raw copies
    shutil.copy(ROOT / "data" / "signatures.jsonl", d / "signatures.jsonl")
    shutil.copy(ROOT / "data" / "history.csv", d / "history.csv")
    shutil.copy(ROOT / "research" / "data" / "papers.jsonl", d / "papers.jsonl")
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
        ]:
            src = ROOT / "network" / "data" / name
            if src.exists():
                shutil.copy(src, d / name)
                network_files.append((name, desc))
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
    ] + news_files + network_files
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

<h2>News article record schema</h2>
<p class="small muted">source (firecrawl | rss) · source_id · title · url · outlet ·
description · date · topic (Jobs &amp; Labor | Policy &amp; Regulation | Economy &amp;
Growth | Business &amp; Industry | Inequality &amp; Society | Other) ·
region (us | eu | global) · score · collected · summary</p>
"""
    (d / "index.html").write_text(
        page("Data · wemustactnow tracker", "data", body), encoding="utf-8"
    )


def build_index(sigs, papers, digest_names, graph, news):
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
    network_card = (
        '<a class="card" href="network/">'
        '<div class="t">🕸️ Author network</div>'
        '<div class="d">An interactive map of who works with whom — and who agrees or '
        'disagrees about AI\'s impact on productivity, jobs, and more.</div></a>'
        if graph else ""
    )
    news_card = (
        '<a class="card" href="news/">'
        '<div class="t">🗞️ News feed</div>'
        '<div class="d">Daily US &amp; EU news on AI\'s impact on jobs, the economy, '
        'and regulation — tagged by topic and region.</div></a>'
        if news else ""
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
  {network_card}
  {news_card}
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
    news_path = ROOT / "news" / "data" / "articles.jsonl"
    news = load_jsonl(news_path) if news_path.exists() else []
    graph_path = ROOT / "network" / "graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8")) if graph_path.exists() else None

    build_dashboard()
    build_signatures(sigs)
    build_research(papers)
    if graph:
        build_network_page(graph)
    digest_names = build_digests()
    if news:
        build_news(news)
    build_data(sigs, papers, graph, news)
    build_index(sigs, papers, digest_names, graph, news)

    n_files = sum(1 for _ in OUT.rglob("*") if _.is_file())
    total = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"built _site/ — {n_files} files, {total / 1024 / 1024:.1f} MB "
          f"({len(sigs)} signatures, {len(papers)} papers, {len(news)} news articles, "
          f"{len(digest_names)} digests)")


if __name__ == "__main__":
    main()
