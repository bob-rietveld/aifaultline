"""The "Main arguments" section of a question page (added 2026-11-22 at Bob's
request: "a broad overview ... to orient the user in the main arguments for
and against", then "make it publishable and interactive ... easy to
understand for the user. It's a guide for people not very familiar with the
topic").

From the frozen argument list (research/scripts/arguments.py: ARGUMENTS) and
the papers coded with a verbatim quote per argument, the section shows the
arguments side by side in plain words, each with how many of the question's
published papers make it (always against the number read). Choosing an
argument shows its papers with the sentence that makes it, key papers first,
and links to all of them in the research library. Without JavaScript every
argument's papers are listed in turn; nothing is folded away.
"""
import html

esc = html.escape

CSS = """
.ma-cols { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 0 32px; margin: 16px 0 0; }
.ma-side h3 { margin: 0 0 4px; font-size: 16px; }
.ma-side.wide { grid-column: 1 / -1; margin-top: 16px; }
.ma-arg { display: grid; grid-template-columns: minmax(0, 1fr) 96px; gap: 2px 16px; align-items: start;
  width: 100%; box-sizing: border-box; text-align: left; font: inherit; color: inherit; background: none; border: 0;
  border-top: 1px solid var(--border); padding: 10px 0; cursor: pointer; text-decoration: none; }
.ma-arg:hover b, .ma-arg:focus-visible b { color: var(--accent); }
.ma-arg[aria-pressed="true"] b { color: var(--accent); }
.ma-arg[aria-pressed="true"] { box-shadow: inset 3px 0 0 var(--accent); padding-left: 10px; }
.ma-arg b { font-weight: 500; font-size: 14px; color: var(--ink-1); }
.ma-arg .ma-ex { grid-column: 1; font-size: 14px; color: var(--ink-2); }
.ma-arg .ma-n { grid-column: 2; grid-row: 1 / span 2; font-size: 12px; color: var(--ink-2);
  font-variant-numeric: tabular-nums; }
.ma-bar { display: block; height: 6px; margin-top: 4px; background: var(--grid); border-radius: 2px; }
.ma-bar i { display: block; height: 6px; background: var(--accent); border-radius: 2px; }
.ma-panel { border-top: 1px solid var(--ink-1); margin: 24px 0 0; padding: 16px 0 0; }
.ma-panel h3 { margin: 0 0 4px; }
.ma-panel > p { margin: 0 0 8px; max-width: var(--measure); }
.ma-papers { list-style: none; padding: 0; margin: 8px 0; }
.ma-papers li { border-top: 1px solid var(--border); padding: 10px 0; }
.ma-papers .t { font-size: 14px; font-weight: 500; }
.ma-papers blockquote { margin: 4px 0 0; padding: 0 0 0 12px; border-left: 2px solid var(--grid);
  font-size: 14px; color: var(--ink-2); max-width: var(--measure); }
.ma-papers .meta { font-size: 12px; color: var(--ink-2); }
@media (max-width: 640px) {
  .ma-cols { grid-template-columns: 1fr; }
  .ma-side + .ma-side { margin-top: 16px; }
}
"""

JS = """
(function () {
  var root = document.getElementById('main-arguments'); if (!root) return;
  var buttons = root.querySelectorAll('.ma-arg'), panels = root.querySelectorAll('.ma-panel');
  function show(id, focus) {
    var found = false;
    panels.forEach(function (p) { var on = p.id === 'arg-' + id; p.hidden = !on; found = found || on; });
    if (!found) return false;
    buttons.forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.arg === id)); });
    if (focus) { var p = document.getElementById('arg-' + id); p.focus({preventScroll: true}); }
    return true;
  }
  buttons.forEach(function (b) {
    b.addEventListener('click', function (e) {
      e.preventDefault(); show(b.dataset.arg, false);
      history.replaceState(null, '', '#arg-' + b.dataset.arg);
      document.dispatchEvent(new CustomEvent('argument-selected', {detail: {id: b.dataset.arg}}));
      if (window.__track) window.__track('selected_argument', {argument: b.dataset.arg, question: root.dataset.question});
      var p = document.getElementById('arg-' + b.dataset.arg), r = p.getBoundingClientRect();
      if (r.top > window.innerHeight - 80) p.scrollIntoView({behavior: 'smooth', block: 'start'});
    });
  });
  var hash = (location.hash || '').replace(/^#arg-/, '');
  if (hash && show(hash, true)) {
    setTimeout(function () { document.dispatchEvent(new CustomEvent('argument-selected', {detail: {id: hash}})); }, 0);
  } else show(buttons[0].dataset.arg, false);
})();
"""

SHOW = 3  # a short sample per argument; the complete filtered library is linked below


def section(question, spec, coded, order, paper_href, ai_chip, root="../.."):
    """The whole section, or "" when no paper on the question is coded yet.
    coded: paper key -> [{argument, quote}] for the question's published
    papers; order: published papers, key papers first; paper_href(p) -> URL."""
    if not spec or not coded:
        return ""
    by_arg = {a: [] for a in spec["arguments"]}
    for p in order:
        for item in coded.get(p["key"]) or []:
            if item["argument"] in by_arg and p["key"] not in {q["key"] for q, _ in by_arg[item["argument"]]}:
                by_arg[item["argument"]].append((p, item["quote"]))
    n_read = len(coded)
    n_any = sum(1 for items in coded.values() if items)
    top = max([len(v) for v in by_arg.values()] + [1])

    def row(a):
        s, n = spec["arguments"][a], len(by_arg[a])
        return (f'<a class="ma-arg" href="#arg-{a}" data-arg="{a}" aria-pressed="false" '
                f'aria-controls="arg-{a}"><b>{esc(s["name"])}</b>'
                f'<span class="ma-n">{n} {"paper" if n == 1 else "papers"}'
                f'<span class="ma-bar" aria-hidden="true"><i style="width:{100 * n / top:.0f}%"></i></span></span>'
                f'<span class="ma-ex">{esc(s["explain"])}</span></a>')

    cols = []
    for side, label in spec["sides"].items():
        args = sorted((a for a, s in spec["arguments"].items() if s["side"] == side and by_arg[a]),
                      key=lambda a: -len(by_arg[a]))
        if args:
            wide = " wide" if side == "depends" else ""
            cols.append(f'<div class="ma-side{wide}"><h3>{esc(label)}</h3>{"".join(row(a) for a in args)}</div>')

    panels = []
    for a, s in spec["arguments"].items():
        items = by_arg[a]
        if not items:
            continue
        lis = []
        for p, quote in items[:SHOW]:
            authors = p.get("authors") or []
            who = (authors[0].get("name", "") + (" and others" if len(authors) > 1 else "")) if authors else ""
            meta = " · ".join(x for x in (who, (p.get("date") or "")[:4]) if x)
            lis.append(f'<li><a class="t" href="{esc(paper_href(p), quote=True)}">{esc(p.get("title") or "")}</a>'
                       f'<blockquote>“{esc(quote.strip())}”</blockquote>'
                       + (f'<p class="meta">{esc(meta)}</p>' if meta else "") + '</li>')
        more = (f'<a href="{root}/research/?question={question}&amp;argument={a}">'
                + (f'All {len(items)} papers in the research library' if len(items) > SHOW
                   else 'These papers in the research library') + '</a>')
        side = spec["sides"][s["side"]]
        panels.append(
            f'<div class="ma-panel" id="arg-{a}" tabindex="-1" role="region" aria-label="{esc(s["name"], quote=True)}">'
            f'<p class="label">{esc(side)}</p><h3>{esc(s["name"])}</h3><p>{esc(s["explain"])}</p>'
            f'<p class="small muted">{len(items)} of the {n_read} papers read make this argument. '
            f'Each with the sentence from its abstract that makes it, key papers first.</p>'
            f'<ul class="ma-papers">{"".join(lis)}</ul><p class="small">{more}</p></div>')

    how = (f'We read the abstracts of the {n_read} published papers on this question; {n_any} of them make '
           f'at least one of these arguments, and a paper can make several. Choose an argument to see '
           f'its papers.')
    return (f'<section id="main-arguments" class="vp-section" data-question="{esc(question, quote=True)}">'
            f'<h2>The main arguments {ai_chip}</h2>'
            f'<p class="lede">{esc(spec["intro"])}</p><p class="small muted">{how}</p>'
            f'<div class="ma-cols">{"".join(cols)}</div>{"".join(panels)}'
            f'<p class="small muted">Arguments are coded from each abstract by an AI agent, with the quoted '
            f'sentence as evidence; the list of arguments is fixed so counts stay comparable. A paper counts '
            f'for an argument it makes, not for agreeing with it.</p>'
            f'<script>{JS}</script></section>')


def paper_lines(key, recs_by_q, specs):
    """[(question, [(argument id, name, quote)])] for one paper's page."""
    out = []
    for q, spec in specs.items():
        items = (recs_by_q.get(q) or {}).get(key) or []
        rows = [(i["argument"], spec["arguments"][i["argument"]]["name"], i["quote"])
                for i in items if i["argument"] in spec["arguments"]]
        if rows:
            out.append((q, rows))
    return out


def library_payload(recs_by_q):
    """paper key -> {"arguments": [ids], "argQuotes": {id: quote}} for the research library."""
    out = {}
    for q, coded in recs_by_q.items():
        for k, items in coded.items():
            for i in items:
                d = out.setdefault(k, {"arguments": [], "argQuotes": {}})
                if i["argument"] not in d["arguments"]:
                    d["arguments"].append(i["argument"])
                    d["argQuotes"][i["argument"]] = i["quote"]
    return out


def options(specs, recs_by_q, published):
    """[(question, argument id, label)] for the library's Argument filter, with counts."""
    out = []
    for q, spec in specs.items():
        coded = recs_by_q.get(q) or {}
        for a, s in spec["arguments"].items():
            n = sum(1 for k, items in coded.items() if k in published and any(i["argument"] == a for i in items))
            if n:
                out.append((q, a, f'{s["name"]} ({n})'))
    return out

