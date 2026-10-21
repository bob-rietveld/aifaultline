"""Question pages built around the extracted numbers (Bob, 2026-10-20).

For each debate question this renders, from the per-paper data points
(research/scripts/datapoints.py: session-coded records plus Clairic points
that pass merge_datapoints.validate()) and Jev's paper coding
(research/data/paper_stances.jsonl):

  - a timeline of growth forecasts (extra percentage points a year, log scale,
    the author's range as a bar), in the spirit of Tom Cunningham's
    "Forecasts of AI & Economic Growth";
  - dot plots for every other group of comparable numbers (task-level
    effects, shares, multiples, …);
    every mark links to its paper and carries its verbatim quote as a tooltip;
  - the published papers by what they find on the question.

Static HTML and inline SVG only (no script, nothing folded away), with the
site's tokens: ink and one muted grey for text; marks are green (--gain) when
the number shows a productivity gain, a time saving included, red (--loss)
when it shows none or a loss, grey when the measure has no productivity
direction (Bob, 2026-10-20); AI labs' own research gets an open marker. Numbers are shown as reported:
ranges are the author's, not confidence intervals, and measures, regions and
horizons differ, which every chart says.
"""
import html
import math
import re
from collections import defaultdict
from datetime import date

esc = html.escape

CSS = """
.vp-lede { color: var(--ink-2); font-size: 14px; max-width: var(--measure); }
.vp-figure { margin: 24px 0 40px; padding: 24px 0; border-top: 1px solid var(--grid);
  border-bottom: 1px solid var(--grid); }
.vp-figure h3 { margin: 0 0 4px; }
.vp-figure > p { margin: 0 0 12px; font-size: 14px; color: var(--ink-2); max-width: var(--measure); }
.vp-scroll { overflow-x: auto; }
.vp-svg { width: 100%; min-width: 640px; height: auto; display: block; overflow: visible; }
.vp-svg text { font-size: 12px; fill: var(--ink-2); font-family: inherit; }
.vp-svg .vp-lab { fill: var(--ink-1); }
.vp-svg .grid { stroke: var(--grid); stroke-width: 1; }
.vp-svg .axis { stroke: var(--border-control); stroke-width: 1; }
.vp-svg .gain { fill: var(--gain); stroke: var(--gain); }
.vp-svg .loss { fill: var(--loss); stroke: var(--loss); }
.vp-svg .flat { fill: var(--ink-2); stroke: var(--ink-2); }
.vp-svg circle.lab, .vp-svg rect.lab { fill: var(--page); stroke-width: 2.5; }
.vp-svg rect.band { fill: var(--grid); stroke: none; opacity: 0.6; }
.vp-svg .rng { stroke-width: 2; }
.vp-svg a:hover .vp-lab, .vp-svg a:focus .vp-lab { text-decoration: underline; }
.vp-key { display: flex; flex-wrap: wrap; gap: 16px; font-size: 12px; color: var(--ink-2); margin: 8px 0 0; }
.vp-key i { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px;
  vertical-align: -1px; background: var(--ink-2); }
.vp-key i.gain { background: var(--gain); }
.vp-key i.loss { background: var(--loss); }
.vp-key i.lab { background: var(--page); border: 2px solid var(--ink-2); }
.vp-key i.econ { background: var(--ink-2); }
.vp-key i.insider { background: var(--ink-2); border-radius: 0; transform: rotate(45deg) scale(0.85); }
.vp-key i.band { background: var(--grid); border-radius: 0; width: 16px; }
.vp-rows { display: grid; gap: 12px; margin: 16px 0 0; }
.vp-row { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); gap: 4px 16px;
  align-items: center; }
.vp-row .t { font-size: 14px; line-height: 1.4; }
.vp-row .t a { color: var(--ink-1); text-decoration: none; }
.vp-row .t a:hover { text-decoration: underline; }
.vp-row .t span { display: block; color: var(--ink-2); font-size: 12px; }
.vp-track { position: relative; height: 16px; }
.vp-track .base { position: absolute; left: 0; right: 0; top: 7px; height: 1px; background: var(--grid); }
.vp-track .zero { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--border-control); }
.vp-track .rng { position: absolute; top: 7px; height: 2px; background: var(--ink-2); }
.vp-track .dot { position: absolute; top: 3px; width: 10px; height: 10px; margin-left: -5px;
  border-radius: 50%; background: var(--ink-2); border: 2px solid var(--ink-2); }
.vp-track .dot.gain { background: var(--gain); border-color: var(--gain); }
.vp-track .dot.loss { background: var(--loss); border-color: var(--loss); }
.vp-track .dot.lab { background: var(--page); }
.vp-row .t span span { display: inline; font-size: 12px; }
.vp-track .rng.gain { background: var(--gain); }
.vp-track .rng.loss { background: var(--loss); }
.vp-row .t span.gain { color: var(--gain); }
.vp-row .t span.loss { color: var(--loss); }
.vp-scale { display: flex; justify-content: space-between; font-size: 12px; color: var(--ink-2); }
.vp-sides { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 24px;
  margin: 16px 0 0; }
.vp-sides h3 { margin: 0 0 8px; }
.vp-sides ul { list-style: none; padding: 0; margin: 0; }
.vp-sides li { padding: 8px 0; border-top: 1px solid var(--grid); font-size: 14px; line-height: 1.4; }
.vp-sides li span { display: block; color: var(--ink-2); font-size: 12px; }
@media (max-width: 640px) { .vp-row { grid-template-columns: 1fr; } }
"""

UNIT_SUFFIX = {"pp_per_year": " pp a year", "pct_level": "%", "pct_change": "%", "share_pct": "%",
               "sd": " SD", "multiple": "×"}

# groups of comparable numbers, each drawn as one dot plot
GROUPS = [
    ("task", "Effects measured on tasks and jobs",
     "Change in time, output or quality in a study setting. A negative time change means faster work.",
     lambda p: p["unit"] == "pct_change" and p["measure"] in ("task_time", "task_output", "task_quality",
                                                             "firm_output", "labor_productivity")),
    ("level", "Effects on the level of output or productivity",
     "Cumulative change in a level over the stated horizon, not a yearly rate.",
     lambda p: p["unit"] == "pct_level"),
    ("multiple", "Effects reported as multiples",
     "How many times faster or more output, as reported.",
     lambda p: p["unit"] == "multiple"),
    ("share", "Shares",
     "Shares of jobs, tasks, workers or firms, as reported. Definitions differ between studies.",
     lambda p: p["unit"] == "share_pct"),
    ("other", "Other effects",
     "Changes in employment, wages, adoption and other measures, as reported.",
     lambda p: p["unit"] in ("pct_change", "sd") and p["measure"] not in (
         "task_time", "task_output", "task_quality", "firm_output", "labor_productivity")),
]

SIDE_LABELS = [("supports", "agree", "Findings that support the claim"),
               ("mixed", "mixed", "Findings that it depends"),
               ("contradicts", "disagree", "Findings that go against the claim")]


def fmt_num(x):
    x = float(x)
    if abs(x) >= 100:
        return f"{x:,.0f}"
    if abs(x) >= 10:
        return f"{x:.3g}"
    return f"{x:.2g}" if abs(x) < 1 else f"{x:.3g}"


def fmt_value(p):
    suf = UNIT_SUFFIX.get(p["unit"], "")
    sign = "+" if p["unit"] in ("pp_per_year", "pct_level", "pct_change") and p["value"] > 0 else ""
    v = f"{sign}{fmt_num(p['value'])}".replace("-", "−")
    if p.get("low") is not None and p.get("high") is not None and p["low"] != p["high"]:
        return f"{v}{suf} (range {fmt_num(p['low'])} to {fmt_num(p['high'])})".replace("-", "−")
    return v + suf


def year_of(p):
    d = (p.get("date") or "")[:10]
    m = re.match(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", d)
    if not m:
        return None
    y, mo = int(m.group(1)), int(m.group(2) or 7)
    return y + (mo - 1) / 12


def short_name(p):
    authors = p.get("authors") or []
    if authors:
        name = authors[0].get("name") if isinstance(authors[0], dict) else str(authors[0])
        last = (name or "").split()[-1] if name else ""
        if last:
            return f"{last} et al." if len(authors) > 2 else (
                f"{last} & {(authors[1].get('name') if isinstance(authors[1], dict) else str(authors[1])).split()[-1]}"
                if len(authors) == 2 else last)
    return (p.get("lab") or p.get("venue") or p.get("title") or "")[:28]


def is_lab(p):
    return bool(p.get("lab")) or p.get("source") == "lab"


def paper_url(root, p, slugs):
    s = slugs.get(p["key"])
    return f"{root}/research/p/{s}/" if s else (p.get("url") or "")


# measures where a higher number means more output per input; task_time is
# the reverse (a time saving is a productivity gain)
GAIN_UP = {"gdp", "gwp", "tfp", "labor_productivity", "task_output", "task_quality", "firm_output"}


def direction(x):
    """'gain' if the number shows AI raising productivity, 'loss' if it shows
    none or the reverse, '' when the measure has no productivity direction
    (jobs, wages, shares, adoption...). Bob, 2026-10-20: green / red."""
    if x["unit"] == "share_pct":
        return ""
    if x["measure"] == "task_time":
        return "gain" if x["value"] < 0 else "loss"
    if (x["measure"] in GAIN_UP or x["unit"] == "pp_per_year"
            or (x["claim"] == "productivity" and x["measure"] == "other")):
        return "gain" if x["value"] > 0 else "loss"
    return ""


def key_html(rows):
    dirs = {direction(x) for _, x in rows}
    labs = any(is_lab(p) for p, _ in rows)
    out = []
    if "gain" in dirs:
        out.append('<span><i class="gain"></i>Productivity gain (including time saved)</span>')
    if "loss" in dirs:
        out.append('<span><i class="loss"></i>No gain, or a loss</span>')
    if "" in dirs and len(dirs) > 1:
        out.append('<span><i></i>No productivity direction</span>')
    if labs:
        out.append('<span><i class="lab"></i>Open marker: AI labs’ own research</span>')
    return f'<p class="vp-key">{"".join(out)}</p>' if out else ""


def collect(claim, records, papers_by_key):
    """Data points for one claim, from published papers only, with their paper."""
    out = []
    for k, rec in records.items():
        p = papers_by_key.get(k)
        if not p:
            continue
        for x in rec.get("points") or []:
            if x.get("claim") == claim:
                out.append((p, x, rec.get("source") or "session"))
    return out


GROUP_NAMES = {"economist": "Economists", "ai_insider": "AI insiders"}


def forecaster(p, ref):
    """Cunningham's grouping: from the curated reference row, else AI labs'
    own research counts as AI insiders and everything else as economists."""
    if ref and ref.get("forecaster") in GROUP_NAMES:
        return ref["forecaster"]
    return "ai_insider" if is_lab(p) else "economist"


def quartiles(vals):
    v = sorted(vals)
    q = lambda f: v[min(len(v) - 1, max(0, round(f * (len(v) - 1))))]  # noqa: E731
    return q(0.25), q(0.75)


def timeline(points, root, slugs, refs=None):
    """Growth forecasts by publication date, log scale, like Cunningham's chart:
    economists as circles, AI insiders as diamonds, each group's middle half
    shaded. A curated reference row (research/scripts/references.py) supplies
    the forecast's date, its group and, where the byline misleads, its name."""
    refs = refs or {}
    rows = []
    for p, x, _ in points:
        ref = refs.get(p["key"])
        yr = year_of(ref) if ref and ref.get("date") else year_of(p)
        if x["unit"] == "pp_per_year" and x["value"] > 0 and yr:
            rows.append((yr, p, x, ref))
    if len(rows) < 3:
        return ""
    W, H, L, R, T, B = 880, 480, 56, 150, 36, 40
    x0 = math.floor(min(r[0] for r in rows) - 0.25)
    x1 = max(r[0] for r in rows) + 0.5
    ymin, ymax = 0.01, 100.0
    lo = max(ymin, min(min(x.get("low") or x["value"], x["value"]) for _, _, x, _ in rows))
    hi = min(ymax, max(max(x.get("high") or x["value"], x["value"]) for _, _, x, _ in rows))
    ymin = 10 ** math.floor(math.log10(lo))
    ymax = 10 ** math.ceil(math.log10(hi))
    sx = lambda v: L + (v - x0) / (x1 - x0) * (W - L - R)
    sy = lambda v: T + (math.log10(ymax) - math.log10(max(ymin, min(ymax, v)))) / (
        math.log10(ymax) - math.log10(ymin)) * (H - T - B)
    parts = []
    groups = defaultdict(list)
    for _, p, x, ref in rows:
        groups[forecaster(p, ref)].append(x["value"])
    for g in ("economist", "ai_insider"):  # each group's middle half, shaded, labelled at the right
        if len(groups[g]) >= 3:
            q1, q3 = quartiles(groups[g])
            if q3 > q1:
                parts.append(f'<rect class="band" x="{L}" width="{W - R - L}" y="{sy(q3):.1f}" '
                             f'height="{sy(q1) - sy(q3):.1f}"/>'
                             f'<text x="{W - R + 8}" y="{(sy(q1) + sy(q3)) / 2 + 4:.1f}">{GROUP_NAMES[g]}: '
                             f'{fmt_num(q1)}–{fmt_num(q3)}</text>')
    t = ymin
    while t <= ymax * 1.0001:
        for m in (1, 3):
            v = t * m
            if ymin <= v <= ymax:
                y = sy(v)
                parts.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}"/>'
                             f'<text x="{L - 8}" y="{y + 4:.1f}" text-anchor="end">{fmt_num(v)}</text>')
        t *= 10
    for yr in range(math.ceil(x0), int(x1) + 1):
        x = sx(yr)
        parts.append(f'<line class="axis" x1="{x:.1f}" x2="{x:.1f}" y1="{H - B}" y2="{H - B + 5}"/>'
                     f'<text x="{x:.1f}" y="{H - B + 20}" text-anchor="middle">{yr}</text>')
    parts.append(f'<line class="axis" x1="{L}" x2="{W - R}" y1="{H - B}" y2="{H - B}"/>')
    parts.append(f'<text x="4" y="{T - 20}" text-anchor="start">pp a year</text>')
    # every marker is an obstacle, so a label never sits on another point
    placed = [(sx(yr) - 6, sy(x["value"]) - 6, sx(yr) + 6, sy(x["value"]) + 6) for yr, _, x, _ in rows]
    for yr, p, x, ref in sorted(rows, key=lambda r: (r[0], -r[2]["value"])):
        cx, cy = sx(yr), sy(x["value"])
        cls = direction(x) or "flat"
        rng = ""
        if x.get("low") is not None and x.get("high") is not None and x["low"] != x["high"]:
            rng = (f'<line class="rng {cls}" x1="{cx:.1f}" x2="{cx:.1f}" '
                   f'y1="{sy(x["high"]):.1f}" y2="{sy(x["low"]):.1f}"/>')
        name = (ref or {}).get("chart_name") or short_name(p)
        tw = 7 * len(name)
        label = ""
        for dy in (4, -10, 18, -24, 32):
            box = (cx + 9, cy + dy - 11, cx + 9 + tw, cy + dy + 3)
            if box[2] > W - R:
                box = (cx - 9 - tw, box[1], cx - 9, box[3])
            if all(box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3] for b in placed):
                placed.append(box)
                label = f'<text class="vp-lab" x="{box[0]:.1f}" y="{box[3] - 3:.1f}">{esc(name)}</text>'
                break
        group = forecaster(p, ref)
        implied = " Implied: " + x["derivation"] if x.get("implied") and x.get("derivation") else ""
        tip = f'{name} ({GROUP_NAMES[group].lower()[:-1]}): {fmt_value(x)}. {x["label"]}. “{x["quote"]}”{implied}'
        href = paper_url(root, p, slugs)
        mcls = f'{cls}{" lab" if is_lab(p) else ""}'
        mark = (f'<rect class="{mcls}" x="{cx - 4.5:.1f}" y="{cy - 4.5:.1f}" width="9" height="9" '
                f'transform="rotate(45 {cx:.1f} {cy:.1f})"/>' if group == "ai_insider" else
                f'<circle class="{mcls}" cx="{cx:.1f}" cy="{cy:.1f}" r="5"/>')
        parts.append(f'<a href="{esc(href, quote=True)}"><title>{esc(tip)}</title>{rng}{mark}{label}</a>')
    key = key_html([(p, x) for _, p, x, _ in rows])
    key = key.replace('<p class="vp-key">', '<p class="vp-key"><span><i class="econ"></i>Economists</span>'
                      '<span><i class="insider"></i>AI insiders</span>'
                      '<span><i class="band"></i>Shaded: the middle half of each group</span>', 1)
    n_src = len({p["key"] for _, p, _, _ in rows})
    return (f'<figure class="vp-figure"><h3>Forecasts of AI’s effect on growth</h3>'
            f'<p>Each point is one estimate of extra growth a year from AI, by the date it was published; '
            f'bars show the author’s own range. {len(rows)} estimates from {n_src} sources, grouped as in '
            f'Tom Cunningham’s <a href="https://tecunningham.github.io/posts/2025-10-19-forecasts-of-AI-growth.html">'
            f'Forecasts of AI &amp; Economic Growth</a>: economists and AI insiders. Measures (GDP, TFP, labour '
            f'productivity), regions and horizons differ, and a few are converted from a level or a survey '
            f'(the tooltip says how), so read the spread, not a single number. Log scale.</p>'
            f'<div class="vp-scroll"><svg class="vp-svg" viewBox="0 0 {W} {H}" role="img" aria-label="Forecasts of extra annual '
            f'growth from AI by publication date, from {fmt_num(min(x["value"] for _, _, x, _ in rows))} to '
            f'{fmt_num(max(x["value"] for _, _, x, _ in rows))} percentage points a year">{"".join(parts)}</svg></div>'
            f'{key}</figure>')


def dotplot(title, note, points, root, slugs):
    vals = []
    for p, x, _ in points:
        vals += [x["value"], x.get("low", x["value"]), x.get("high", x["value"])]
    lo, hi = min(vals + [0]), max(vals + [0])
    if hi == lo:
        hi = lo + 1
    # round the ends out to a readable step (e.g. −100% to 50%)
    step = 10 ** math.floor(math.log10(hi - lo)) / 2
    lo, hi = math.floor(lo / step) * step, math.ceil(hi / step) * step
    pos = lambda v: (v - lo) / (hi - lo) * 100
    unit = points[0][1]["unit"]
    rows = []
    for p, x, _ in sorted(points, key=lambda t: t[1]["value"]):
        rng = ""
        if x.get("low") is not None and x.get("high") is not None and x["low"] != x["high"]:
            a, b = sorted((pos(x["low"]), pos(x["high"])))
            rng = f'<span class="rng {direction(x)}" style="left:{a:.1f}%;width:{b - a:.1f}%"></span>'
        href = paper_url(root, p, slugs)
        title_html = f'<a href="{esc(href, quote=True)}">{esc(x["label"])}</a>' if href else esc(x["label"])
        rows.append(
            f'<div class="vp-row"><div class="t">{title_html}<span>{esc(short_name(p))} · '
            f'<span class="{direction(x)}">{esc(fmt_value(x))}</span></span></div>'
            f'<div class="vp-track" role="img" aria-label="{esc(fmt_value(x), quote=True)}" '
            f'title="{esc(short_name(p) + ": “" + x["quote"] + "”", quote=True)}">'
            f'<span class="base"></span><span class="zero" style="left:{pos(0):.1f}%"></span>{rng}'
            f'<span class="dot {direction(x)}{" lab" if is_lab(p) else ""}" style="left:{pos(x["value"]):.1f}%"></span>'
            f'</div></div>')
    suf = UNIT_SUFFIX.get(unit, "")
    scale = (f'<div class="vp-row"><div></div><div class="vp-scale"><span>{fmt_num(lo).replace("-", "−")}{suf}'
             f'</span><span>{fmt_num(hi).replace("-", "−")}{suf}</span></div></div>')
    return (f'<figure class="vp-figure"><h3>{esc(title)}</h3><p>{esc(note)}</p>'
            f'<div class="vp-rows">{"".join(rows)}{scale}</div>'
            f'{key_html([(p, x) for p, x, _ in points])}</figure>')


def sides(claim, papers, stances, root, slugs, stance_bar, fmt_date, ai_link):
    """Published papers by what Jev codes their finding as, with the denominator."""
    groups = defaultdict(list)
    for p in papers:
        s = ((stances.get(p["key"]) or {}).get("stances") or {}).get(claim)
        if s and s.get("stance") in ("supports", "mixed", "contradicts"):
            groups[s["stance"]].append((s.get("confidence") or 0, p))
    coded = sum(len(v) for v in groups.values())
    if not coded:
        return ""
    bar = stance_bar({"agree": len(groups["supports"]), "mixed": len(groups["mixed"]),
                      "disagree": len(groups["contradicts"])}, len(papers))
    cols = []
    for key, _, label in SIDE_LABELS:
        rows = sorted(groups[key], key=lambda t: (-t[0], t[1].get("date") or ""))[:6]
        if not rows:
            continue
        lis = "".join(
            f'<li><a href="{esc(paper_url(root, p, slugs), quote=True)}">{esc(p.get("title") or "")}</a>'
            f'<span>{esc(short_name(p))} · {esc(fmt_date(p.get("date") or ""))}</span></li>' for _, p in rows)
        more = len(groups[key]) - len(rows)
        cols.append(f'<div><h3>{label} <span class="muted">({len(groups[key])})</span></h3><ul>{lis}</ul>'
                    + (f'<p class="small muted">and {more} more in <a href="{root}/research/">the research '
                       f'library</a></p>' if more > 0 else "") + '</div>')
    return (f'{bar}<p class="small muted">How each published paper’s own finding bears on the claim, read '
            f'from its title and abstract by an AI model ({ai_link}). {coded} of the {len(papers)} published '
            f'papers address this question; the rest are not counted. This codes findings, not authors.</p>'
            f'<div class="vp-sides">{"".join(cols)}</div>')


def forecast_refs(papers):
    """paper key -> its curated reference row (date, group, chart name), read
    from the Convex references store; empty when it can't be read."""
    try:
        import references
        refs = references.load()
    except Exception:  # noqa: BLE001  (the chart still draws, ungrouped dates and names)
        return {}
    out = {}
    for p in papers:
        r = references.for_paper(p, refs)
        if r:
            out[p["key"]] = r
    return out


def section(claim, records, papers, stances, root, slugs, stance_bar, fmt_date, ai_link):
    """Everything above the claim note on a question page: the viewpoint charts
    and the papers by side. Returns (css, charts_html, sides_html)."""
    by_key = {p["key"]: p for p in papers}
    points = collect(claim, records, by_key)
    growth = points
    if claim == "pace":  # how fast is the growth question: show the same forecasts
        growth = points + [t for t in collect("productivity", records, by_key) if t[1]["unit"] == "pp_per_year"]
    charts = [timeline(growth, root, slugs, forecast_refs(papers))]
    if not charts[0]:  # too few forecasts for the timeline: list them as dots
        g = [t for t in points if t[1]["unit"] == "pp_per_year"]
        if g:
            charts.append(dotplot("Forecasts of AI’s effect on growth",
                                  "Extra growth a year from AI, as estimated.", g, root, slugs))
    for _, title, note, test in GROUPS:
        g = [t for t in points if test(t[1])]
        if g:
            charts.append(dotplot(title, note, g, root, slugs))
    charts = "".join(c for c in charts if c)
    n_papers = len({p["key"] for p, _, _ in points})
    if points:
        lede = (f'<p class="vp-lede">{len(points)} {"number" if len(points) == 1 else "numbers"} from {n_papers} published '
                f'{"paper" if n_papers == 1 else "papers"}, each taken from the paper’s own abstract with the '
                f'sentence it comes from. Hover or tap a point for the quote; every point links to its '
                f'paper.</p>')
    else:
        lede = ('<p class="vp-lede">No numbers have been extracted for this question yet. Papers are read '
                'every day; until then, the papers below show where the findings point.</p>')
    return (CSS, lede + charts,
            sides(claim, papers, stances, root, slugs, stance_bar, fmt_date, ai_link))
