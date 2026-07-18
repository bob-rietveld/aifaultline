#!/usr/bin/env python3
"""Generate the aggregate report from data/signatures.jsonl + data/history.csv.

Outputs:
  report/README.md   - markdown tables (renders directly on GitHub)
  report/index.html  - self-contained themed dashboard with charts

Run after scraping/classification: python3 scripts/report.py
"""
import csv
import html
import json
import os
from collections import Counter
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, "data", "signatures.jsonl")
HISTORY = os.path.join(ROOT, "data", "history.csv")
OUT_DIR = os.path.join(ROOT, "report")

CATEGORY_ORDER = [
    "Academia", "Industry", "Nonprofit", "Government",
    "Independent", "Student", "Retired", "Unknown",
]


def load():
    records = []
    with open(STORE) as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    history = []
    if os.path.exists(HISTORY):
        with open(HISTORY) as f:
            history = list(csv.DictReader(f))
    return records, history


def esc(s):
    return html.escape(str(s), quote=True)


def bar_rows(counts, total, max_rows=None):
    """Render a labeled horizontal-bar list (label | bar | value)."""
    items = counts.most_common(max_rows) if max_rows else counts.most_common()
    peak = items[0][1] if items else 1
    rows = []
    for label, n in items:
        pct = 100.0 * n / total if total else 0
        width = 100.0 * n / peak
        rows.append(
            f'<div class="row" data-tip="{esc(label)}: {n} ({pct:.1f}%)">'
            f'<span class="lbl">{esc(label)}</span>'
            f'<span class="track"><span class="fill" style="width:{width:.2f}%"></span></span>'
            f'<span class="val">{n}</span>'
            f'</div>'
        )
    return "\n".join(rows)


def timeline_svg(history):
    """Cumulative tracked signatures over time as a line/area chart."""
    pts = [(h["date"], int(h["tracked"])) for h in history]
    # keep last entry per date
    dedup = {}
    for d, v in pts:
        dedup[d] = v
    pts = sorted(dedup.items())
    if len(pts) < 2:
        return None
    w, h_, pad_l, pad_r, pad_t, pad_b = 720, 220, 46, 12, 12, 26
    xs = list(range(len(pts)))
    vals = [v for _, v in pts]
    vmax = max(vals)
    vmin = 0
    def X(i):
        return pad_l + (w - pad_l - pad_r) * (i / max(1, len(pts) - 1))
    def Y(v):
        return pad_t + (h_ - pad_t - pad_b) * (1 - (v - vmin) / max(1, vmax - vmin))
    line = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in zip(xs, vals))
    area = f"{X(0):.1f},{Y(0):.1f} {line} {X(len(pts)-1):.1f},{Y(0):.1f}"
    # y gridlines at ~4 steps
    grid = []
    for frac in (0.25, 0.5, 0.75, 1.0):
        gv = vmin + (vmax - vmin) * frac
        gy = Y(gv)
        grid.append(
            f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w-pad_r}" y2="{gy:.1f}" class="grid"/>'
            f'<text x="{pad_l-6}" y="{gy:.1f}" class="tick" text-anchor="end" dy="0.32em">{int(gv)}</text>'
        )
    # x labels: first, mid, last
    idxs = sorted({0, len(pts) // 2, len(pts) - 1})
    xlabels = "".join(
        f'<text x="{X(i):.1f}" y="{h_-6}" class="tick" text-anchor="middle">{pts[i][0]}</text>'
        for i in idxs
    )
    dots = "".join(
        f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="8" class="hit" data-tip="{pts[i][0]}: {v} signatures"/>'
        for i, (_, v) in enumerate(pts)
    )
    return (
        f'<svg viewBox="0 0 {w} {h_}" role="img" aria-label="Cumulative signatures over time">'
        f"{''.join(grid)}"
        f'<polygon points="{area}" class="area"/>'
        f'<polyline points="{line}" class="line"/>'
        f'<line x1="{pad_l}" y1="{Y(0):.1f}" x2="{w-pad_r}" y2="{Y(0):.1f}" class="axis"/>'
        f"{xlabels}{dots}</svg>"
    )


WORLD = os.path.join(ROOT, "scripts", "assets", "world_paths.json")

# our classification names -> Natural Earth 110m names where they differ
MAP_ALIASES = {
    "United States": "United States of America",
    "Czech Republic": "Czechia",
    "Bosnia and Herzegovina": "Bosnia and Herz.",
    "Dominican Republic": "Dominican Rep.",
    "Democratic Republic of the Congo": "Dem. Rep. Congo",
    "Republic of the Congo": "Congo",
    "South Sudan": "S. Sudan",
    "North Macedonia": "Macedonia",
    "Ivory Coast": "Côte d'Ivoire",
    "East Timor": "Timor-Leste",
    "Eswatini": "eSwatini",
    "Central African Republic": "Central African Rep.",
    "Equatorial Guinea": "Eq. Guinea",
    "Myanmar (Burma)": "Myanmar",
}

MAP_BINS = [(1, "1–2"), (3, "3–9"), (10, "10–29"), (30, "30–99"), (100, "100+")]


def worldmap_html(countries):
    """Choropleth of signature counts per country (sequential blue, log-ish bins)."""
    world = json.load(open(WORLD))
    by_name = {v["name"]: (cid, v["d"]) for cid, v in world["countries"].items()}

    counts = {}
    off_map = []
    for name, n in countries.items():
        if name in ("Unknown", "Unclassified"):
            continue
        topo = MAP_ALIASES.get(name, name)
        if topo in by_name:
            counts[topo] = counts.get(topo, 0) + n
        else:
            off_map.append((name, n))
            print(f"WARN: country not on map: {name} ({n})")

    def bin_of(n):
        b = 0
        for i, (lo, _) in enumerate(MAP_BINS):
            if n >= lo:
                b = i + 1
        return b

    paths = []
    for topo_name, (cid, d) in sorted(by_name.items()):
        n = counts.get(topo_name, 0)
        b = bin_of(n)
        fill = f"var(--m{b})" if b else "var(--map-empty)"
        plural = "" if n == 1 else "s"
        paths.append(
            f'<path d="{d}" fill="{fill}" class="country" '
            f'data-tip="{esc(topo_name)}: {n} signature{plural}"/>'
        )
    legend = '<span class="lg"><span class="sw" style="background:var(--map-empty)"></span>0</span>' + "".join(
        f'<span class="lg"><span class="sw" style="background:var(--m{i+1})"></span>{label}</span>'
        for i, (_, label) in enumerate(MAP_BINS)
    )
    foot = ""
    if off_map:
        off_map.sort(key=lambda x: -x[1])
        listed = ", ".join(f"{esc(c)} ({n})" for c, n in off_map)
        foot = f'<p class="note" style="margin-top:10px">Not on map (too small for the 1:110m geometry): {listed}.</p>'
    return f"""
  <section class="card">
    <h2>Where signatures come from</h2>
    <svg viewBox="{world['viewBox']}" role="img" aria-label="World map of signature counts by country">{''.join(paths)}</svg>
    <div class="legend">{legend}</div>
    {foot}
  </section>"""


CROSS_CATS = ["Academia", "Industry", "Nonprofit", "Government", "Other"]
MIN_COUNTRY_N = 10


def crosstab(records):
    """Country x category cross-tab with representation indices.

    Population: active records with an identified country. Small categories
    (Independent/Student/Retired/Unknown) fold into "Other". The index for a
    cell is observed / expected-under-independence; >1 means that category is
    overrepresented in that country relative to the overall signatory pool.
    Only countries with >= MIN_COUNTRY_N signatures get a row.
    """
    pop = [
        r for r in records
        if r.get("country") and r["country"] not in ("Unknown", "Unclassified")
        and r.get("category")
    ]
    n = len(pop)
    if not n:
        return None

    def cat_of(r):
        return r["category"] if r["category"] in CROSS_CATS else "Other"

    country_tot = Counter(r["country"] for r in pop)
    cat_tot = Counter(cat_of(r) for r in pop)
    cell = Counter((r["country"], cat_of(r)) for r in pop)

    rows = []
    for country, ctot in country_tot.most_common():
        if ctot < MIN_COUNTRY_N:
            break
        cells = []
        for cat in CROSS_CATS:
            obs = cell.get((country, cat), 0)
            exp = ctot * cat_tot[cat] / n
            idx = obs / exp if exp else None
            cells.append({"cat": cat, "obs": obs, "exp": exp, "idx": idx})
        rows.append({"country": country, "total": ctot, "cells": cells})
    return {"n": n, "cat_tot": cat_tot, "rows": rows,
            "excluded": sum(1 for r in records if r.get("active", True)) - n}


def crosstab_html(ct):
    if not ct or not ct["rows"]:
        return ""
    import math
    head = "".join(f"<th>{esc(c)}</th>" for c in CROSS_CATS)
    body = []
    for row in ct["rows"]:
        tds = []
        for c in row["cells"]:
            if c["idx"] is None:
                tds.append('<td class="cell">–</td>')
                continue
            lg = math.log2(c["idx"]) if c["idx"] > 0 else -2.0
            lg = max(-2.0, min(2.0, lg))
            alpha = 0.55 * min(1.0, abs(lg) / 2.0)
            var = "--over" if lg > 0 else "--under"
            share = 100.0 * c["obs"] / row["total"]
            tip = (f"{row['country']} · {c['cat']}: {c['obs']} observed vs "
                   f"{c['exp']:.1f} expected ({share:.0f}% of country)")
            label = f"{c['idx']:.1f}×" if c["obs"] else "0"
            tds.append(
                f'<td class="cell" data-tip="{esc(tip)}" '
                f'style="background:color-mix(in srgb, var({var}) {alpha*100:.0f}%, transparent)">'
                f"{label}</td>"
            )
        body.append(
            f'<tr><th class="rowh">{esc(row["country"])}</th>'
            f'<td class="tot">{row["total"]}</td>{"".join(tds)}</tr>'
        )
    return f"""
  <section class="card">
    <h2>Representation: category × country</h2>
    <p class="note">Cell value is the <strong>representation index</strong>: observed count ÷ count
    expected if category mix were identical in every country (computed over the {ct['n']}
    signatures with an identified country; countries with ≥ {MIN_COUNTRY_N} signatures shown).
    <span class="chip over">blue</span> = overrepresented (&gt;1×),
    <span class="chip under">red</span> = underrepresented (&lt;1×). Hover a cell for
    observed vs expected counts.</p>
    <div class="scroll"><table class="xtab">
      <thead><tr><th></th><th>n</th>{head}</tr></thead>
      <tbody>{"".join(body)}</tbody>
    </table></div>
  </section>"""


def crosstab_md(ct):
    if not ct or not ct["rows"]:
        return ""
    lines = [
        "## Representation: category × country",
        "",
        f"Representation index per cell: observed ÷ expected under independence, computed over "
        f"the {ct['n']} signatures with an identified country. **> 1×** = the category is "
        f"overrepresented in that country relative to the overall pool; **< 1×** = "
        f"underrepresented. Format: `observed (index)`. Countries with ≥ {MIN_COUNTRY_N} signatures.",
        "",
        "| Country | n | " + " | ".join(CROSS_CATS) + " |",
        "|---|---:|" + "---:|" * len(CROSS_CATS),
    ]
    for row in ct["rows"]:
        cells = []
        for c in row["cells"]:
            cells.append(f"{c['obs']} ({c['idx']:.1f}×)" if c["idx"] is not None else "–")
        lines.append(f"| {row['country']} | {row['total']} | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append(
        f"_Overall category shares in this population: "
        + ", ".join(f"{c} {100.0*ct['cat_tot'][c]/ct['n']:.0f}%" for c in CROSS_CATS)
        + f". Excluded: {ct['excluded']} signatures without an identified country._"
    )
    return "\n".join(lines)


def md_table(counts, total, header, max_rows=None):
    items = counts.most_common(max_rows) if max_rows else counts.most_common()
    lines = [f"| {header} | Count | Share |", "|---|---:|---:|"]
    for label, n in items:
        lines.append(f"| {label} | {n} | {100.0*n/total:.1f}% |")
    if max_rows and len(counts) > max_rows:
        rest = total - sum(n for _, n in items)
        lines.append(f"| _…{len(counts)-max_rows} more_ | {rest} | {100.0*rest/total:.1f}% |")
    return "\n".join(lines)


def main():
    records, history = load()
    active = [r for r in records if r.get("active", True)]
    total = len(active)
    today = date.today().isoformat()

    cats = Counter((r.get("category") or "Unclassified") for r in active)
    countries = Counter((r.get("country") or "Unclassified") for r in active)
    affils = Counter(r["affiliation"] for r in active if r["affiliation"])
    new_today = sum(1 for r in active if r["first_seen"] == today)
    n_countries = len([c for c in countries if c not in ("Unknown", "Unclassified")])
    pending = sum(1 for r in records if not r.get("category"))
    inactive = len(records) - total

    ct = crosstab(active)

    # ---------- markdown ----------
    md = [
        "# wemustactnow.ai — signature report",
        "",
        f"_Generated {today}. Source: [wemustactnow.ai](https://wemustactnow.ai)._",
        "",
        f"**{total}** active signatures tracked"
        + (f" (**+{new_today}** first seen today)" if new_today else "")
        + f", from **{n_countries}** identified countries."
        + (f" {inactive} signatures previously seen are no longer on the site." if inactive else "")
        + (f" ⚠️ {pending} entries still pending classification." if pending else ""),
        "",
        "## By affiliation category",
        "",
        md_table(cats, total, "Category"),
        "",
        "## By country (top 25)",
        "",
        md_table(countries, total, "Country", 25),
        "",
        "## Most common affiliations (top 25)",
        "",
        md_table(affils, total, "Affiliation", 25),
        "",
        crosstab_md(ct),
        "",
        "## Daily history",
        "",
        "| Date | On site | Tracked | New | Deactivated |",
        "|---|---:|---:|---:|---:|",
    ]
    for h in history[-30:]:
        md.append(
            f"| {h['date']} | {h['on_site']} | {h['tracked']} | {h['new']} | {h['deactivated']} |"
        )
    md.append("")

    # ---------- html ----------
    tl = timeline_svg(history)
    timeline_block = (
        f'<section class="card"><h2>Signatures over time</h2>{tl}</section>' if tl else ""
    )
    stats = f"""
    <div class="kpis">
      <div class="kpi"><div class="kpi-v">{total}</div><div class="kpi-l">active signatures</div></div>
      <div class="kpi"><div class="kpi-v">+{new_today}</div><div class="kpi-l">new today</div></div>
      <div class="kpi"><div class="kpi-v">{n_countries}</div><div class="kpi-l">countries identified</div></div>
      <div class="kpi"><div class="kpi-v">{100.0*cats.get("Academia",0)/total:.0f}%</div><div class="kpi-l">from academia</div></div>
    </div>"""

    page = f"""<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>wemustactnow.ai signatures</title>
<style>
  .viz-root {{
    color-scheme: light;
    --surface-1:#fcfcfb; --page:#f9f9f7;
    --ink-1:#0b0b0b; --ink-2:#52514e; --ink-3:#898781;
    --grid:#e1e0d9; --axis:#c3c2b7; --border:rgba(11,11,11,0.10);
    --accent:#2a78d6; --accent-soft:rgba(42,120,214,0.16);
    --over:#2a78d6; --under:#e34948;
    --map-empty:#ecebe5;
    --m1:#b7d3f6; --m2:#6da7ec; --m3:#2a78d6; --m4:#1c5cab; --m5:#0d366b;
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    background: var(--page); color: var(--ink-1);
    max-width: 860px; margin: 0 auto; padding: 24px 16px 48px;
  }}
  @media (prefers-color-scheme: dark) {{
    :root:where(:not([data-theme="light"])) .viz-root {{
      color-scheme: dark;
      --surface-1:#1a1a19; --page:#0d0d0d;
      --ink-1:#ffffff; --ink-2:#c3c2b7; --ink-3:#898781;
      --grid:#2c2c2a; --axis:#383835; --border:rgba(255,255,255,0.10);
      --accent:#3987e5; --accent-soft:rgba(57,135,229,0.22);
      --over:#3987e5; --under:#e66767;
      --map-empty:#262624;
      --m1:#104281; --m2:#256abf; --m3:#3987e5; --m4:#6da7ec; --m5:#b7d3f6;
    }}
  }}
  :root[data-theme="dark"] .viz-root {{
    color-scheme: dark;
    --surface-1:#1a1a19; --page:#0d0d0d;
    --ink-1:#ffffff; --ink-2:#c3c2b7; --ink-3:#898781;
    --grid:#2c2c2a; --axis:#383835; --border:rgba(255,255,255,0.10);
    --accent:#3987e5; --accent-soft:rgba(57,135,229,0.22);
    --over:#3987e5; --under:#e66767;
    --map-empty:#262624;
    --m1:#104281; --m2:#256abf; --m3:#3987e5; --m4:#6da7ec; --m5:#b7d3f6;
  }}
  body {{ margin:0; background: var(--page); }}
  .viz-root h1 {{ font-size: 22px; margin: 0 0 4px; }}
  .viz-root .sub {{ color: var(--ink-2); margin: 0 0 20px; font-size: 14px; }}
  .kpis {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(150px,1fr)); gap:12px; margin-bottom:20px; }}
  .kpi {{ background:var(--surface-1); border:1px solid var(--border); border-radius:10px; padding:14px 16px; }}
  .kpi-v {{ font-size: 34px; font-weight: 700; line-height:1.1; }}
  .kpi-l {{ color: var(--ink-2); font-size: 13px; margin-top:2px; }}
  .card {{ background:var(--surface-1); border:1px solid var(--border); border-radius:10px; padding:16px 18px; margin-bottom:20px; }}
  .card h2 {{ font-size:15px; margin:0 0 12px; }}
  .row {{ display:flex; align-items:center; gap:10px; padding:2px 0; }}
  .row:hover .fill {{ opacity:.8; }}
  .lbl {{ flex: 0 0 200px; font-size:13px; color:var(--ink-1);
         white-space:nowrap; overflow:hidden; text-overflow:ellipsis; text-align:right; }}
  .track {{ flex:1; height:16px; }}
  .fill {{ display:block; height:100%; background:var(--accent); border-radius:0 4px 4px 0; min-width:2px; }}
  .val {{ flex:0 0 52px; font-size:12.5px; color:var(--ink-2); font-variant-numeric: tabular-nums; }}
  svg {{ width:100%; height:auto; display:block; }}
  .grid {{ stroke:var(--grid); stroke-width:1; }}
  .axis {{ stroke:var(--axis); stroke-width:1; }}
  .tick {{ fill:var(--ink-3); font-size:11px; }}
  .line {{ fill:none; stroke:var(--accent); stroke-width:2; stroke-linejoin:round; }}
  .area {{ fill:var(--accent-soft); }}
  .hit {{ fill:transparent; }}
  .hit:hover {{ fill:var(--accent); fill-opacity:.35; }}
  #tip {{ position:fixed; pointer-events:none; background:var(--ink-1); color:var(--page);
         font-size:12.5px; padding:5px 9px; border-radius:6px; display:none; z-index:9; max-width:340px; }}
  .foot {{ color:var(--ink-3); font-size:12.5px; }}
  .scroll {{ overflow-x:auto; }}
  .note {{ color:var(--ink-2); font-size:13px; margin:0 0 12px; }}
  .chip {{ padding:1px 6px; border-radius:4px; font-size:12px; }}
  .chip.over {{ background:color-mix(in srgb, var(--over) 40%, transparent); }}
  .chip.under {{ background:color-mix(in srgb, var(--under) 40%, transparent); }}
  .xtab {{ border-collapse:separate; border-spacing:2px; width:100%; font-size:12.5px; }}
  .xtab thead th {{ color:var(--ink-2); font-weight:600; text-align:center; padding:4px 6px; }}
  .xtab .rowh {{ text-align:right; font-weight:500; padding:4px 8px; white-space:nowrap; }}
  .xtab .tot {{ color:var(--ink-3); text-align:right; padding:4px 6px; font-variant-numeric:tabular-nums; }}
  .xtab .cell {{ text-align:center; padding:5px 6px; border-radius:4px; min-width:56px;
                font-variant-numeric:tabular-nums; }}
  .country {{ stroke:var(--page); stroke-width:0.5; }}
  .country:hover {{ stroke:var(--ink-1); stroke-width:1; }}
  .legend {{ display:flex; flex-wrap:wrap; gap:14px; margin-top:10px; align-items:center; }}
  .lg {{ display:inline-flex; align-items:center; gap:5px; font-size:12px; color:var(--ink-2); }}
  .sw {{ width:14px; height:14px; border-radius:3px; display:inline-block; border:1px solid var(--border); }}
  @media (max-width: 560px) {{
    .row {{ flex-wrap: wrap; row-gap: 2px; padding: 5px 0; }}
    .lbl {{ flex: 1 1 100%; text-align: left; white-space: normal;
           overflow: visible; text-overflow: clip; }}
    .val {{ flex: 0 0 44px; text-align: right; }}
  }}
</style>
<div class="viz-root">
  <h1>wemustactnow.ai — signature tracker</h1>
  <p class="sub">Aggregate distribution of signatories · generated {today} · classification by AI agent{f" · {pending} pending" if pending else ""}</p>
  {stats}
  {timeline_block}
  <section class="card">
    <h2>Affiliation category</h2>
    {bar_rows(cats, total)}
  </section>
  {worldmap_html(countries)}
  <section class="card">
    <h2>Country of affiliation — top 20</h2>
    {bar_rows(countries, total, 20)}
  </section>
  <section class="card">
    <h2>Most common affiliations — top 20</h2>
    {bar_rows(affils, total, 20)}
  </section>
  {crosstab_html(ct)}
  <p class="foot">Data: <a href="https://wemustactnow.ai">wemustactnow.ai</a> (featured list + public signature sheet).
  Full data in <code>data/signatures.jsonl</code>; tables in <code>report/README.md</code>.</p>
  <div id="tip"></div>
</div>
<script>
  const tip = document.getElementById('tip');
  document.querySelectorAll('[data-tip]').forEach(el => {{
    el.addEventListener('mousemove', e => {{
      tip.textContent = el.dataset.tip;
      tip.style.display = 'block';
      const pad = 12;
      let x = e.clientX + pad, y = e.clientY + pad;
      const r = tip.getBoundingClientRect();
      if (x + r.width > innerWidth - 8) x = e.clientX - r.width - pad;
      if (y + r.height > innerHeight - 8) y = e.clientY - r.height - pad;
      tip.style.left = x + 'px'; tip.style.top = y + 'px';
    }});
    el.addEventListener('mouseleave', () => tip.style.display = 'none');
  }});
</script>
"""

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "README.md"), "w") as f:
        f.write("\n".join(md))
    with open(os.path.join(OUT_DIR, "index.html"), "w") as f:
        f.write(page)
    print(f"report written: {total} active, {len(cats)} categories, {len(countries)} countries")


if __name__ == "__main__":
    main()
