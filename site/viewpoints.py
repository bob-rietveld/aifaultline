"""The one chart on each question page (design brief, 2026-10-24).

Built from the per-paper data points (research/scripts/datapoints.py:
session-coded records plus Clairic points that pass merge_datapoints.validate()):

  - a timeline in the spirit of Tom Cunningham's "Forecasts of AI & Economic
    Growth" (TIMELINES) for productivity (growth), jobs (jobs at risk), pace
    (the year AI could match humans) and regulation (support for rules): each
    estimate by publication date, grouped by who made it by shape;
  - for inequality, the studies that measured AI's effect separately for less
    and more experienced workers, side by side (pairs()).

The chart's title is a finding sentence computed from the numbers drawn
(finding()), with one plain sentence under it. Every mark links to its paper
and carries its verbatim quote as a tooltip, an extra: the chart reads without
hovering. Static HTML and inline SVG only. Marks stay green (--gain) / red
(--loss) by productivity direction (Bob, 2026-10-20) until he decides on the
brief's proposal to drop them. convex_sync.py imports forecaster(),
direction() and forecast_refs() from here.
"""
import html
import math
import re
from collections import defaultdict
from datetime import date

esc = html.escape

CSS = """
.vp-figure { margin: 16px 0 0; max-width: none; }
.vp-scroll { overflow-x: auto; }
.vp-svg { width: 100%; min-width: 480px; height: auto; display: block; overflow: visible; }
.vp-svg text { font-size: 12px; fill: var(--ink-2); font-family: inherit; }
.vp-svg .vp-lab { fill: var(--ink-1); }
.vp-svg .grid { stroke: var(--grid); stroke-width: 1; }
.vp-svg .axis { stroke: var(--border-control); stroke-width: 1; }
.vp-svg .gain { fill: var(--gain); stroke: var(--gain); }
.vp-svg .loss { fill: var(--loss); stroke: var(--loss); }
.vp-svg .flat { fill: var(--ink-2); stroke: var(--ink-2); }
.vp-svg rect.band { fill: var(--grid); stroke: none; opacity: 0.6; }
.vp-svg .rng { stroke-width: 2; }
.vp-svg .now { stroke-dasharray: 4 4; }
.vp-key { display: flex; flex-wrap: wrap; gap: 16px; font-size: 14px; color: var(--ink-2); margin: 8px 0 0; }
.vp-key i { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 8px;
  vertical-align: -1px; background: var(--ink-2); box-sizing: border-box; }
.vp-key i.gain { background: var(--gain); }
.vp-key i.loss { background: var(--loss); }
.vp-key i.hollow { background: transparent; border: 2px solid var(--ink-2); }
.vp-key i.insider, .vp-key i.higher { border-radius: 0; transform: rotate(45deg) scale(0.85); }
.vp-key i.researcher { border-radius: 0; }
.vp-key i.lower { background: var(--page); border: 2px solid var(--ink-2); }
.vp-rows { display: grid; gap: 16px; margin: 16px 0 0; max-width: var(--measure); }
.vp-row { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); gap: 8px 16px;
  align-items: center; }
.vp-row .t { font-size: 14px; line-height: 1.4; }
.vp-row .t span { display: block; color: var(--ink-2); }
.vp-track { position: relative; height: 16px; }
.vp-track .base { position: absolute; left: 0; right: 0; top: 7px; height: 1px; background: var(--grid); }
.vp-track .zero { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--border-control); }
.vp-track .rng { position: absolute; top: 7px; height: 2px; background: var(--ink-2); }
.vp-track .dot { position: absolute; top: 3px; width: 10px; height: 10px; margin-left: -5px;
  border-radius: 50%; background: var(--ink-2); border: 2px solid var(--ink-2); }
.vp-track .dot.gain { background: var(--gain); border-color: var(--gain); }
.vp-track .dot.loss { background: var(--loss); border-color: var(--loss); }
.vp-track .dot.lower { background: var(--page); }
.vp-track .dot.higher { border-radius: 0; transform: rotate(45deg) scale(0.85); }
.vp-scale { display: flex; justify-content: space-between; font-size: 14px; color: var(--ink-2); }
.vp-hint { display: none; font-size: 14px; color: var(--ink-2); margin: 8px 0 0; }
@media (max-width: 640px) { .vp-row { grid-template-columns: 1fr; } }
@media (max-width: 520px) { .vp-hint { display: block; } }
"""

UNIT_SUFFIX = {"pp_per_year": " points a year", "pct_level": "%", "pct_change": "%", "share_pct": "%",
               "sd": " SD", "multiple": "×"}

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
    """AI labs' own research (economic institutes' reports are not)."""
    return (bool(p.get("lab")) or p.get("source") == "lab") and not p.get("institute")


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


GROUP_NAMES = {"economist": "Economists", "ai_insider": "AI insiders", "ai_researcher": "AI researchers",
               "public": "The public"}
GROUP_ONE = {"economist": "economist", "ai_insider": "AI insider", "ai_researcher": "AI researchers",
             "public": "public"}
# a point's own subgroup (one survey asking the public and AI experts) wins
SUBGROUP_GROUP = {"public": "public", "ai_experts": "ai_researcher"}
GROUP_KEY = {"economist": "econ", "public": "econ", "ai_insider": "insider", "ai_researcher": "researcher"}


def forecaster(p, ref, x=None):
    """Cunningham's grouping: from the point's subgroup, else the curated
    reference row, else AI labs' own research counts as AI insiders and
    everything else as economists."""
    if x and x.get("subgroup") in SUBGROUP_GROUP:
        return SUBGROUP_GROUP[x["subgroup"]]
    if ref and ref.get("forecaster") in GROUP_NAMES:
        return ref["forecaster"]
    return "ai_insider" if is_lab(p) else "economist"


def quartiles(vals):
    v = sorted(vals)
    q = lambda f: v[min(len(v) - 1, max(0, round(f * (len(v) - 1))))]  # noqa: E731
    return q(0.25), q(0.75)


CUNNINGHAM = ('<a href="https://tecunningham.github.io/posts/2025-10-19-forecasts-of-AI-growth.html">'
              'Forecasts of AI &amp; Economic Growth</a>')

# one timeline per question, all drawn the same way: each estimate by the date
# it was published, grouped by who made it, each group's middle half shaded.
# "note" is the one plain sentence under the chart.
TIMELINES = {
    "growth": {
        "test": lambda x: x["unit"] == "pp_per_year" and x["value"] > 0,
        "log": True, "axis": "extra growth, points a year",
        "aria": "Forecasts of extra annual growth from AI by publication date",
        "note": ("Each mark is one published forecast of extra yearly growth; the shading shows the middle "
                 "half of each group, and the scale is stretched so small and large forecasts both fit. "
                 "Grouped as in Tom Cunningham’s " + CUNNINGHAM + "."),
    },
    "jobs": {
        "test": lambda x: x["unit"] == "share_pct" and x["measure"] == "employment",
        "log": False, "axis": "% of jobs",
        "aria": "Estimates of the share of jobs at high risk of automation or displaced by AI, by publication date",
        "note": ("Each mark is one published estimate of the share of jobs at high risk or lost; definitions "
                 "differ, and none counts the new jobs created."),
    },
    "pace": {
        "test": lambda x: x["unit"] == "year" and x["measure"] == "capability",
        "log": False, "axis": "forecast year",
        "aria": "Forecast years for AI matching humans, by publication date",
        "note": ("Each mark is one forecast of the year AI could match humans at every task; the dashed line "
                 "marks the year each forecast was made."),
    },
    "regulation": {
        "test": lambda x: x["unit"] == "share_pct" and x["measure"] == "support",
        "log": False, "axis": "% of respondents",
        "aria": "Survey shares backing rules on AI, by publication date",
        "note": ("Each mark is one survey result, by the date it was published; the questions differ, so "
                 "compare groups rather than single numbers."),
    },
}
# the one chart per question page (design brief, 2026-10-24)
CLAIM_CHART = {"productivity": "growth", "jobs": "jobs", "pace": "pace", "regulation": "regulation",
               "inequality": "pairs"}


# chart tooltips are UI copy: no unexplained units or acronyms (the verbatim
# quote after them is left as the source wrote it)
TIP_WORDS = [(r"\bpp\b", "points"), (r"\bTFP\b", "productivity (TFP)"),
             (r"\bAGI\b", "artificial general intelligence (AGI)")]


def plain_words(text):
    for rx, repl in TIP_WORDS:
        text = re.sub(rx, repl, text)
    return text


def nice_step(span):
    raw = span / 6
    mag = 10 ** math.floor(math.log10(raw))
    return next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)


def timeline(points, root, slugs, refs=None, spec="growth"):
    """Estimates by publication date, like Cunningham's growth chart: economists
    or the public as circles, AI insiders as diamonds, AI researchers as
    squares, each group's middle half shaded. A curated reference row
    (research/scripts/references.py) supplies the estimate's date, its group
    and, where the byline misleads, its name."""
    sp = TIMELINES[spec]
    refs = refs or {}
    rows = []
    for p, x, _ in points:
        ref = refs.get(p["key"])
        yr = year_of(ref) if ref and ref.get("date") else year_of(p)
        if sp["test"](x) and yr:
            rows.append((yr, p, x, ref))
    if len(rows) < 3:
        return "", rows
    W, H, L, R, T, B = 880, 480, 56, 150, 36, 40
    x0 = math.floor(min(r[0] for r in rows) - 0.25)
    x1 = max(r[0] for r in rows) + 0.5
    vals = [v for _, _, x, _ in rows for v in (x["value"], x.get("low", x["value"]), x.get("high", x["value"]))]
    if sp["log"]:
        ymin = 10 ** math.floor(math.log10(max(0.01, min(vals))))
        ymax = 10 ** math.ceil(math.log10(min(100.0, max(vals))))
        f = lambda v: math.log10(max(ymin, min(ymax, v)))  # noqa: E731
        ticks, t = [], ymin
        while t <= ymax * 1.0001:
            ticks += [v for v in (t, 3 * t) if ymin <= v <= ymax]
            t *= 10
    else:
        if spec == "pace":
            vals += [x0, x1]  # the forecast-made line must fit
        lo, hi = min(vals), max(vals)
        if spec != "pace":
            lo = 0
        step = nice_step(max(hi - lo, 1))
        ymin = math.floor(lo / step) * step
        ymax = math.ceil(hi / step) * step
        if ymax == hi:
            ymax += step
        f = lambda v: v  # noqa: E731
        ticks = [ymin + i * step for i in range(int(round((ymax - ymin) / step)) + 1)]
    sx = lambda v: L + (v - x0) / (x1 - x0) * (W - L - R)  # noqa: E731
    sy = lambda v: T + (f(ymax) - f(v)) / (f(ymax) - f(ymin)) * (H - T - B)  # noqa: E731
    fmt = (lambda v: str(int(round(v)))) if spec == "pace" else fmt_num  # noqa: E731
    parts = []
    groups = defaultdict(list)
    for _, p, x, ref in rows:
        groups[forecaster(p, ref, x)].append(x["value"])
    for g in GROUP_NAMES:  # each group's middle half, shaded, labelled at the right
        if len(groups[g]) >= 3:
            q1, q3 = quartiles(groups[g])
            if q3 > q1:
                parts.append(f'<rect class="band" x="{L}" width="{W - R - L}" y="{sy(q3):.1f}" '
                             f'height="{sy(q1) - sy(q3):.1f}"/>'
                             f'<text x="{W - R + 8}" y="{(sy(q1) + sy(q3)) / 2 + 4:.1f}">{GROUP_NAMES[g]}: '
                             f'{fmt(q1)}–{fmt(q3)}</text>')
    for v in ticks:
        y = sy(v)
        parts.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}"/>'
                     f'<text x="{L - 8}" y="{y + 4:.1f}" text-anchor="end">'
                     f'{fmt(v)}</text>')
    for yr in range(math.ceil(x0), int(x1) + 1):
        x = sx(yr)
        parts.append(f'<line class="axis" x1="{x:.1f}" x2="{x:.1f}" y1="{H - B}" y2="{H - B + 5}"/>'
                     f'<text x="{x:.1f}" y="{H - B + 20}" text-anchor="middle">{yr}</text>')
    if spec == "pace":  # forecast year = year it was made
        parts.append(f'<line class="axis now" x1="{sx(x0):.1f}" y1="{sy(x0):.1f}" x2="{sx(x1):.1f}" '
                     f'y2="{sy(x1):.1f}"/>')
    parts.append(f'<line class="axis" x1="{L}" x2="{W - R}" y1="{H - B}" y2="{H - B}"/>')
    parts.append(f'<text x="4" y="{T - 20}" text-anchor="start">{esc(sp["axis"])}</text>')
    # every marker is an obstacle, so a label never sits on another point
    # marks that would sit on top of each other (one survey asking two groups)
    # are nudged sideways so both stay visible
    pos = []
    for yr, p, x, ref in sorted(rows, key=lambda r: (r[0], -r[2]["value"])):
        cx, cy = sx(yr), sy(x["value"])
        while any(abs(cx - ox) < 10 and abs(cy - oy) < 10 for _, ox, oy in pos):
            cx += 10
        pos.append(((yr, p, x, ref), cx, cy))
    placed = [(cx - 6, cy - 6, cx + 6, cy + 6) for _, cx, cy in pos]
    shapes, classes = set(), set()
    for (yr, p, x, ref), cx, cy in pos:
        cls = direction(x) or "flat"
        rng = ""
        if x.get("low") is not None and x.get("high") is not None and x["low"] != x["high"]:
            rng = (f'<line class="rng {cls}" x1="{cx:.1f}" x2="{cx:.1f}" '
                   f'y1="{sy(x["high"]):.1f}" y2="{sy(x["low"]):.1f}"/>')
        group = forecaster(p, ref, x)
        name = (ref or {}).get("chart_name") or short_name(p)
        if x.get("subgroup") in SUBGROUP_GROUP and GROUP_ONE[group].lower() not in name.lower():
            name = f'{name}, {GROUP_ONE[group]}'
        tw = 7.2 * len(name)
        label = ""
        for dy in (4, -10, 18, -24, 32):
            box = (cx + 9, cy + dy - 11, cx + 9 + tw, cy + dy + 3)
            if box[2] > W - R:
                box = (cx - 9 - tw, box[1], cx - 9, box[3])
            if all(box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3] for b in placed):
                placed.append(box)
                label = f'<text class="vp-lab" x="{box[0]:.1f}" y="{box[3] - 3:.1f}">{esc(name)}</text>'
                break
        implied = " Implied: " + x["derivation"] if x.get("implied") and x.get("derivation") else ""
        value = str(int(x["value"])) if x["unit"] == "year" else fmt_value(x)
        tip = plain_words(f'{name} ({GROUP_ONE[group]}): {value}. {x["label"]}.') + f' “{x["quote"]}”{implied}'
        mcls = cls
        classes.add(cls)
        shape = GROUP_KEY[group]
        shapes.add((shape, group))
        if shape == "insider":
            mark = (f'<rect class="{mcls}" x="{cx - 4.5:.1f}" y="{cy - 4.5:.1f}" width="9" height="9" '
                    f'transform="rotate(45 {cx:.1f} {cy:.1f})"/>')
        elif shape == "researcher":
            mark = f'<rect class="{mcls}" x="{cx - 4.5:.1f}" y="{cy - 4.5:.1f}" width="9" height="9"/>'
        else:
            mark = f'<circle class="{mcls}" cx="{cx:.1f}" cy="{cy:.1f}" r="5"/>'
        # a tooltip only (the brief's link budget): the papers are linked in the rows above
        parts.append(f'<g><title>{esc(tip)}</title>{rng}{mark}{label}</g>')
    # the key matches the marks: one colour for all → the shapes in it; a mix
    # → hollow shapes for the groups plus one swatch per colour
    one = next(iter(classes)) if len(classes) == 1 else "hollow"
    key = "".join(f'<span><i class="{shape} {one}"></i>{GROUP_NAMES[g]}</span>'
                  for g in GROUP_NAMES for shape, gg in sorted(shapes) if gg == g)
    if one == "hollow":
        key += "".join(f'<span><i class="{c}"></i>{w}</span>' for c, w in
                       (("gain", "shows a gain"), ("loss", "shows a loss or none")) if c in classes)
    lo_v, hi_v = min(x["value"] for _, _, x, _ in rows), max(x["value"] for _, _, x, _ in rows)
    return (f'<figure class="vp-figure">'
            f'<div class="vp-scroll"><svg class="vp-svg" viewBox="0 0 {W} {H}" role="img" aria-label="'
            f'{esc(sp["aria"], quote=True)}, from {fmt(lo_v)} to {fmt(hi_v)}">{"".join(parts)}</svg></div>'
            f'<p class="vp-key">{key}</p><p class="vp-hint">Swipe the chart sideways to see earlier years.</p>'
            f'</figure>'), rows


def pairs(points, root, slugs, refs=None):
    """Studies that report AI's effect separately for less and more
    experienced (or lower- and higher-performing) workers: one row per study,
    both effects on one scale, so a narrowing or a widening gap shows."""
    refs = refs or {}
    by = defaultdict(dict)
    for p, x, _ in points:
        if x.get("subgroup") in ("lower_skilled", "higher_skilled") and x["unit"] == "pct_change":
            by[p["key"]][x["subgroup"]] = (p, x)
    if not by:
        return "", by
    vals = [x["value"] for d in by.values() for _, x in d.values()] + [0]
    step = nice_step(max(vals) - min(vals))
    lo, hi = math.floor(min(vals) / step) * step, math.ceil(max(vals) / step) * step
    pos = lambda v: (v - lo) / (hi - lo) * 100  # noqa: E731
    rows = []
    for k, d in sorted(by.items(), key=lambda kv: -(kv[1].get("lower_skilled", (None, {"value": 0}))[1]["value"]
                                                    - kv[1].get("higher_skilled", (None, {"value": 0}))[1]["value"])):
        p = next(iter(d.values()))[0]
        name = (refs.get(k) or {}).get("chart_name") or short_name(p)
        href = paper_url(root, p, slugs)
        title_html = f'<a href="{esc(href, quote=True)}">{esc(name)}</a>' if href else esc(name)
        bits, marks = [], []
        for sg, word, cls in (("lower_skilled", "less experienced or lower performers", "lower"),
                              ("higher_skilled", "more experienced or higher performers", "higher")):
            if sg in d:
                x = d[sg][1]
                bits.append(f'<span class="{direction(x)}">{esc(fmt_value(x))}</span> {word}')
                marks.append(f'<span class="dot {cls} {direction(x)}" style="left:{pos(x["value"]):.1f}%" '
                             f'title="{esc(name + ", " + word + ": “" + x["quote"] + "”", quote=True)}"></span>')
        if len(d) == 2:
            a, b = sorted((pos(d["lower_skilled"][1]["value"]), pos(d["higher_skilled"][1]["value"])))
            marks.insert(0, f'<span class="rng" style="left:{a:.1f}%;width:{b - a:.1f}%"></span>')
        rows.append(f'<div class="vp-row"><div class="t">{title_html}<span>{"; ".join(bits)}</span></div>'
                    f'<div class="vp-track" role="img" aria-label="{esc(name, quote=True)}">'
                    f'<span class="base"></span><span class="zero" style="left:{pos(0):.1f}%"></span>'
                    f'{"".join(marks)}</div></div>')
    scale = (f'<div class="vp-row"><div></div><div class="vp-scale"><span>{fmt_num(lo).replace("-", "−")}%'
             f'</span><span>{fmt_num(hi).replace("-", "−")}%</span></div></div>')
    return (f'<figure class="vp-figure"><div class="vp-rows">{"".join(rows)}{scale}</div>'
            f'<p class="vp-key"><span><i class="lower"></i>Less experienced or lower performers</span>'
            f'<span><i class="higher"></i>More experienced or higher performers</span></p></figure>'), by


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
        rows = references.all_for_paper(p, refs)
        if rows:  # the row that names the source for a chart, when a list has one
            out[p["key"]] = next((r for r in rows if r.get("chart_name")), rows[0])
    return out


def _median(vals):
    v = sorted(vals)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def _points(v):
    return "1 point" if fmt_num(v) == "1" else f"{fmt_num(v)} points"


def finding(spec, rows):
    """The chart's title: what the numbers show, as one sentence, computed
    from the numbers drawn (so it never drifts from the chart)."""
    if spec == "pairs":
        both = [d for d in rows.values() if len(d) == 2]
        if not both:
            return "How much less and more experienced workers gain from AI at work"
        k = sum(1 for d in both if d["lower_skilled"][1]["value"] > d["higher_skilled"][1]["value"])
        n = len(both)
        if n == 1:
            return ("In the one study that measured both groups, less experienced workers gained "
                    f"{'more' if k else 'less'} from AI")
        return f"In {k} of the {n} studies that measured both groups, less experienced workers gained more from AI"
    groups = defaultdict(list)
    for _, p, x, ref in rows:
        groups[forecaster(p, ref, x)].append(x["value"])
    vals = [x["value"] for _, _, x, _ in rows]
    if spec == "growth":
        e, i = groups.get("economist"), groups.get("ai_insider")
        if e and i:
            me = _median(e)
            econ = "less than 1 point" if me < 1 else f"about {_points(me)}"
            return (f"Economists expect AI to add {econ} a year to growth; "
                    f"AI insiders expect about {fmt_num(_median(i))}")
        return f"Forecasts of the extra growth AI adds centre on about {_points(_median(vals))} a year"
    if spec == "jobs":
        e = sorted((yr, x["value"]) for yr, p, x, ref in rows if forecaster(p, ref, x) == "economist")
        out = f"Estimates of the share of jobs at risk from AI range from {fmt_num(min(vals))}% to {fmt_num(max(vals))}%"
        if len(e) >= 4:
            half = len(e) // 2
            early, late = _median([v for _, v in e[:half]]), _median([v for _, v in e[half:]])
            if late < 0.7 * early:
                out = f"Economists’ estimates of the share of jobs at risk have fallen since {int(e[0][0])}"
                ins = groups.get("ai_insider")
                if ins and _median(ins) > late:
                    out += "; AI insiders’ are higher"
        return out
    if spec == "pace":
        i, r = groups.get("ai_insider"), groups.get("ai_researcher")
        if i and r:
            return (f"AI insiders expect AI to match humans at every task by about {int(round(_median(i)))}; "
                    f"surveys of AI researchers say about {int(round(_median(r)))}")
        return f"Forecasts put the year AI matches humans at every task around {int(round(_median(vals)))}"
    if spec == "regulation":
        k, n = sum(1 for v in vals if v > 50), len(vals)
        if k == n:
            return "Every survey here finds more than half of respondents backing rules for AI"
        return f"In {k} of {n} survey results, more than half of respondents back rules for AI"
    return ""


def chart(claim, records, papers, root, slugs):
    """The one chart on a question page: (title sentence, figure html, note),
    or ("", "", "") when there are too few numbers to draw it."""
    spec = CLAIM_CHART.get(claim)
    by_key = {p["key"]: p for p in papers}
    points = collect(claim, records, by_key)
    refs = forecast_refs(papers)
    if spec == "pairs":
        html_, rows = pairs(points, root, slugs, refs)
        note = ("Each row is one study’s effect on output for less and more experienced workers, each "
                "number from the study’s own words; settings differ.")
    elif spec:
        if spec == "growth" and claim != "productivity":
            points = points + collect("productivity", records, by_key)
        html_, rows = timeline(points, root, slugs, refs, spec)
        note = TIMELINES[spec]["note"]
    else:
        return "", "", ""
    if not html_:
        return "", "", ""
    return finding(spec, rows), html_, note

