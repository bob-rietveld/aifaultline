"""The research map on a question page (added 2026-11-22 at Bob's request:
"publish the umap charts to help navigation").

Each dot is one published paper on the question, placed by convex/paperMap.ts
(UMAP on the paper's embedding, so papers that use similar words sit close
together) and grouped into a few areas (k-means), whose names are AI-written by
research/scripts/paper_map.py. The map is a way in: every dot links to its
paper, an area can be highlighted, and choosing an argument in "The main
arguments" shows where that argument's papers sit. It shows topics, not sides,
and says so. Inline SVG, no libraries; without JavaScript it is a plain
clickable map with its area names.
"""
import html
import json

esc = html.escape

W, H, PAD = 1000, 640, 24  # the layout's 0..1000 square drawn into a wider box

CSS = """
.rm-wrap { position: relative; margin: 16px 0 0; border-top: 1px solid var(--border); border-bottom: 1px solid var(--border); }
.rm-wrap svg { display: block; width: 100%; height: auto; }
.rm-dot { fill: var(--ink-2); fill-opacity: .45; transition: fill-opacity .15s; }
.rm-wrap a:hover .rm-dot, .rm-wrap a:focus-visible .rm-dot { fill: var(--accent); fill-opacity: 1; }
.rm-wrap.dim .rm-dot { fill-opacity: .14; }
.rm-wrap.dim .rm-dot.on { fill: var(--accent); fill-opacity: .95; }
.rm-name { position: absolute; transform: translate(-50%, -50%); max-width: 150px; text-align: center;
  font-size: 12px; line-height: 1.25; font-weight: 500; color: var(--ink-1); pointer-events: none;
  background: color-mix(in srgb, var(--page) 80%, transparent); padding: 1px 4px; border-radius: var(--radius); }
.rm-name.on { color: var(--accent); }
.rm-status { min-height: 1.5em; margin: 8px 0 0; font-size: 14px; color: var(--ink-2); }
.rm-status a { color: var(--ink-1); }
.rm-areas { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0 0; padding: 0; list-style: none; }
.rm-areas button { font: inherit; font-size: 14px; color: var(--ink-1); background: none; cursor: pointer;
  border: 1px solid var(--border-control); border-radius: var(--pill); padding: 4px 12px; }
.rm-areas button:hover { border-color: var(--accent); color: var(--accent); }
.rm-areas button[aria-pressed="true"] { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.rm-areas .n { color: var(--ink-2); font-variant-numeric: tabular-nums; }
@media (max-width: 640px) { .rm-name { font-size: 11px; max-width: 96px; } }
"""

JS = """
(function () {
  var root = document.getElementById('research-map'); if (!root) return;
  var wrap = root.querySelector('.rm-wrap'), status = root.querySelector('.rm-status');
  var data = JSON.parse(root.querySelector('script[type="application/json"]').textContent);
  var dots = root.querySelectorAll('.rm-dot'), names = root.querySelectorAll('.rm-name');
  var buttons = root.querySelectorAll('.rm-areas button'), idle = status.innerHTML;
  function mark(test, group) {
    var n = 0;
    dots.forEach(function (d) { var on = test(d); d.classList.toggle('on', on); if (on) n++; });
    names.forEach(function (s) { s.classList.toggle('on', s.dataset.g === group); });
    wrap.classList.toggle('dim', true);
    return n;
  }
  function clear() {
    wrap.classList.remove('dim');
    dots.forEach(function (d) { d.classList.remove('on'); });
    names.forEach(function (s) { s.classList.remove('on'); });
    buttons.forEach(function (b) { b.setAttribute('aria-pressed', 'false'); });
    status.innerHTML = idle;
  }
  function clearLink() {
    var a = document.createElement('a'); a.href = '#research-map'; a.textContent = 'Show all';
    a.addEventListener('click', function (e) { e.preventDefault(); clear(); });
    status.appendChild(document.createTextNode(' ')); status.appendChild(a);
  }
  buttons.forEach(function (b) {
    b.addEventListener('click', function () {
      if (b.getAttribute('aria-pressed') === 'true') { clear(); return; }
      buttons.forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
      var n = mark(function (d) { return d.dataset.g === b.dataset.g; }, b.dataset.g);
      status.textContent = n + ' papers in \\u201c' + b.dataset.name + '\\u201d are highlighted.';
      clearLink();
      if (window.__track) window.__track('selected_map_area', {area: b.dataset.name, question: root.dataset.question});
    });
  });
  document.addEventListener('argument-selected', function (e) {
    var a = data.args[e.detail.id]; if (!a) return;
    buttons.forEach(function (x) { x.setAttribute('aria-pressed', 'false'); });
    var keys = {}; a.keys.forEach(function (k) { keys[k] = 1; });
    var n = mark(function (d) { return !!keys[d.dataset.k]; }, null);
    status.textContent = 'Highlighted: the ' + n + ' papers on the map that make the argument \\u201c' + a.name + '\\u201d.';
    clearLink();
  });
  root.querySelectorAll('.rm-wrap a').forEach(function (a) {
    function say() { status.textContent = a.dataset.t; }
    a.addEventListener('mouseenter', say); a.addEventListener('focus', say);
  });
})();
"""


def _xy(p):
    return PAD + p["x"] * (W - 2 * PAD) / 1000, PAD + p["y"] * (H - 2 * PAD) / 1000


def section(question, points, names, papers_by_key, paper_href, coded, spec, n_published, ai_chip):
    """The map section, or "" with no map for the question.
    points: [{key, x, y, group}] from research/data/paper_map.json; names: group ->
    AI-written name; coded: paper key -> [{argument, quote}] (the main arguments);
    spec: the question's argument list; n_published: published papers on the question."""
    pts = [p for p in points or [] if p["key"] in papers_by_key]
    if len(pts) < 12:
        return ""
    n_published = max(n_published, len(pts))
    groups = sorted({p["group"] for p in pts})
    name = {g: names.get(g) or f"Area {g + 1}" for g in groups}
    size = {g: sum(1 for p in pts if p["group"] == g) for g in groups}

    dots = []
    for p in sorted(pts, key=lambda p: p["key"]):
        x, y = _xy(p)
        t = papers_by_key[p["key"]].get("title") or ""
        dots.append(f'<a href="{esc(paper_href(papers_by_key[p["key"]]), quote=True)}" data-t="{esc(t, quote=True)}">'
                    f'<title>{esc(t)}</title><circle class="rm-dot" cx="{x:.0f}" cy="{y:.0f}" r="8" '
                    f'data-k="{esc(p["key"], quote=True)}" data-g="{p["group"]}"/></a>')
    labels = []
    for g in groups:
        mem = [_xy(p) for p in pts if p["group"] == g]
        cx, cy = sum(m[0] for m in mem) / len(mem), sum(m[1] for m in mem) / len(mem)
        labels.append(f'<span class="rm-name" data-g="{g}" style="left:{100 * cx / W:.1f}%;top:{100 * cy / H:.1f}%">'
                      f'{esc(name[g])}</span>')
    areas = "".join(
        f'<li><button type="button" aria-pressed="false" data-g="{g}" data-name="{esc(name[g], quote=True)}">'
        f'{esc(name[g])} <span class="n">{size[g]}</span></button></li>'
        for g in sorted(groups, key=lambda g: -size[g]))

    on_map = {p["key"] for p in pts}
    args = {}
    for a, s in ((spec or {}).get("arguments") or {}).items():
        keys = sorted(k for k, items in (coded or {}).items()
                      if k in on_map and any(i["argument"] == a for i in items))
        if keys:
            args[a] = {"name": s["name"], "keys": keys}
    data = json.dumps({"args": args}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    hint = ("Choose an argument above to see where its papers sit, or an area below to highlight it. "
            if args else "Choose an area below to highlight it. ")
    idle = hint + "Each dot opens its paper."
    count = (f"{len(pts)} of the {n_published} published papers on this question are on the map"
             + ("" if len(pts) == n_published else " (the others are too new to place yet)") + ".")
    return (f'<section id="research-map" class="vp-section" data-question="{esc(question, quote=True)}">'
            f'<h2>Map of the research {ai_chip}</h2>'
            f'<p class="lede">Each dot is a paper. Papers that use similar words sit close together, so nearby '
            f'dots tend to be about the same topic. Use it to find papers near one you know.</p>'
            f'<p class="small muted">{count} The map shows topics, not sides: papers that reach opposite '
            f'conclusions can sit side by side.</p>'
            f'<p class="small"><a href="#map-areas">Skip the paper links</a> · '
            f'<a href="../../research/?question={esc(question)}">Browse papers as a list</a></p>'
            f'<div class="rm-wrap"><svg viewBox="0 0 {W} {H}" role="group" '
            f'aria-label="Map of {len(pts)} papers in {len(groups)} areas">{"".join(dots)}</svg>'
            f'{"".join(labels)}</div>'
            f'<p class="rm-status" aria-live="polite">{esc(idle)}</p>'
            f'<ul id="map-areas" tabindex="-1" class="rm-areas" aria-label="Areas of the map">{areas}</ul>'
            f'<p class="small muted">How it is made: each paper\'s title, summary and abstract are turned into '
            f'numbers that capture their wording (an embedding), a method called UMAP lays those out in two '
            f'dimensions, and papers are grouped into {len(groups)} areas by distance. The area names are '
            f'written by an AI agent from the titles in each area. Position on the map has no meaning beyond '
            f'nearness.</p>'
            f'<script type="application/json">{data}</script><script>{JS}</script></section>')
