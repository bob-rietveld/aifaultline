"""/indicators/: AI economic indicators for the Netherlands, the EU and the US.

A European replication of the Stanford Digital Economy Lab's AI Economic
Indicators (https://digitaleconomy.stanford.edu/project/indicators/), laid
out like theirs so a reader can move between the two (Bob, 2026-11-09): an
overview with four dashboards, then Canaries in the Coal Mine, Transformation
Evidence, Adoption Monitor and Consumer Surplus, each with the same chart
forms (employment indexed to the ChatGPT launch, the transformation test's
category grid and expected ranges, adoption bars).

Everything is computed here from the indicators stores (indicators/scripts/
collect.py writes them; evidence.py scores them). Charts are inline SVG in
the site's tokens; no text here is AI-written: every sentence with a number
is a template filled from the data. Wording is "differences between
economies", never a claim that AI caused them.
"""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "indicators" / "scripts"))
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402
import evidence  # noqa: E402

SERIES_STORE = ROOT / "indicators" / "data" / "series.jsonl"
EXPOSURE_STORE = ROOT / "indicators" / "data" / "exposure.jsonl"
EVIDENCE_STORE = ROOT / "indicators" / "data" / "evidence.jsonl"

STANFORD = "https://digitaleconomy.stanford.edu/project/indicators/"
STANFORD_PAGES = {
    "canaries": "https://digitaleconomy.stanford.edu/project/indicators/canaries/",
    "transformation": "https://digitaleconomy.stanford.edu/project/indicators/transformation-evidence-dashboard/",
    "adoption": "https://digitaleconomy.stanford.edu/project/indicators/adoptionmonitor/",
    "surplus": "https://digitaleconomy.stanford.edu/project/indicators/gdp-b-surplus-observer/",
}
CHATGPT = 2022 + (334 - 0.5) / 365  # 30 November 2022
GEO_NAMES = {"NL": "Netherlands", "EU": "European Union", "US": "United States"}
TIERS = [("high", "Most exposed"), ("middle", "Middle"), ("low", "Least exposed")]
TIER_OPACITY = {"high": 1.0, "middle": 0.55, "low": 0.25}
QUINTILE_OPACITY = {1: 0.2, 2: 0.35, 3: 0.5, 4: 0.75, 5: 1.0}
ISCO_NAMES = {"OC1": "Managers", "OC2": "Professionals", "OC3": "Technicians and associate professionals",
              "OC4": "Clerical support workers", "OC5": "Service and sales workers",
              "OC6": "Skilled agricultural workers", "OC7": "Craft and related trades workers",
              "OC8": "Plant and machine operators", "OC9": "Elementary occupations"}
INDUSTRIES = [("J", "Information and communication"), ("K", "Finance"),
              ("M", "Professional services"), ("N", "Business support services"),
              ("I", "Hotels and restaurants"), ("Q", "Health and social care"),
              ("F", "Construction"), ("all", "All industries")]
SPOTLIGHT = [("software", "Software developers"), ("customer_service", "Customer service"),
             ("stock_clerks", "Stock clerks"), ("care_aides", "Home health and care aides")]
NL_SPOTLIGHT_NAMES = {"software": "Software and application developers (BRC 2014)",
                      "customer_service": "Customer service staff and receptionists",
                      "stock_clerks": "Loaders, unloaders and shelf stackers",
                      "care_aides": "Carers (verzorgenden)"}
CAT_LABEL = {"strong": "Strong", "mild": "Mild", "neutral": "Neutral",
             "contradictory": "Contradictory", None: "Not yet"}
GENAI_USES = [("I_IUAI", "Any use"), ("I_IUAIWP", "For work"), ("I_IUAIPR", "Private use"),
              ("I_IUAIFE", "For formal education")]
GENAI_GROUPS = [("Y16_24", "16-24"), ("Y25_54", "25-54"), ("Y55_74", "55-74"),
                ("M_Y16_74", "Men"), ("F_Y16_74", "Women")]
FIRM_TECH = [("E_AI_TTM", "Text mining"), ("E_AI_TNLG", "Generating language"),
             ("E_AI_TSR", "Speech recognition"), ("E_AI_TPA", "Process automation"),
             ("E_AI_TML", "Machine learning"), ("E_AI_TIR", "Image recognition"),
             ("E_AI_TAR", "Autonomous robots")]
COUNTRY_NAMES = {
    "AL": "Albania", "AT": "Austria", "BA": "Bosnia and Herzegovina", "BE": "Belgium",
    "BG": "Bulgaria", "CH": "Switzerland", "CY": "Cyprus", "CZ": "Czechia", "DE": "Germany",
    "DK": "Denmark", "EA": "Euro area", "EE": "Estonia", "EL": "Greece", "ES": "Spain",
    "EU": "EU", "FI": "Finland", "FR": "France", "HR": "Croatia", "HU": "Hungary",
    "IE": "Ireland", "IS": "Iceland", "IT": "Italy", "LT": "Lithuania", "LU": "Luxembourg",
    "LV": "Latvia", "ME": "Montenegro", "MK": "North Macedonia", "MT": "Malta",
    "NL": "Netherlands", "NO": "Norway", "PL": "Poland", "PT": "Portugal", "RO": "Romania",
    "RS": "Serbia", "SE": "Sweden", "SI": "Slovenia", "SK": "Slovakia", "TR": "Türkiye",
    "XK": "Kosovo", "US": "United States", "GB": "United Kingdom"}

CSS = """
.ind-cards { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin: 24px 0 8px; }
@media (max-width: 720px) { .ind-cards { grid-template-columns: 1fr; } }
.ind-card { display: block; border: 1px solid var(--grid); border-radius: var(--radius); padding: 20px;
  color: var(--ink-1); text-decoration: none; }
.ind-card:hover { border-color: var(--border-control); }
.ind-card { display: flex; flex-direction: column; }
.ind-card h3 { margin: 4px 0 8px; color: var(--ink-1); font-size: 16px; }
.ind-card .ind-more { margin-top: auto; padding-top: 16px; font-size: 14px; color: var(--accent);
  text-decoration: underline; text-underline-offset: 3px; }
.ind-card:hover .ind-more { text-decoration-thickness: 2px; }
.ind-kicker { display: block; font-size: 12px; text-transform: uppercase; letter-spacing: .05em;
  color: var(--ink-2); }
.ind-read { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px 24px; margin: 0 0 32px; }
@media (max-width: 760px) { .ind-read { grid-template-columns: 1fr; } }
.ind-read > div { border-top: 1px solid var(--grid); padding: 12px 0 0; }
.ind-read p { margin: 4px 0 0; font-size: 14px; }
.ind-howto { margin: 8px 0 4px; max-width: 360px; }
.ind-vis { margin: 4px 0 0; }
.ind-vis .ind-key { margin-top: 4px; }
.ind-cardnote { font-size: 12px !important; margin: 4px 0 0 !important; }
.ind-figure { padding: 8px 0 4px; }
.ind-figure b { display: block; font-size: 32px; font-weight: 300; line-height: 1.2; color: var(--ink-1); }
.ind-figure span { font-size: 14px; color: var(--ink-2); }
.ind-svg rect.dot { stroke-width: 1; }
.ind-svg rect.dot.strong { fill: var(--accent); stroke: var(--accent); }
.ind-svg rect.dot.mild { fill: var(--accent-soft); stroke: var(--accent); }
.ind-svg rect.dot.neutral { fill: none; stroke: var(--ink-2); }
.ind-svg rect.dot.contradictory { fill: none; stroke: var(--ink-2); stroke-dasharray: 2 2; }
.ind-svg rect.dot.na { fill: none; stroke: var(--grid); stroke-dasharray: 1 2; }
.ind-key i.dot { width: 10px; height: 10px; border: 1px solid var(--ink-2); border-radius: 2px; }
.ind-key i.dot.strong { background: var(--accent); border-color: var(--accent); }
.ind-key i.dot.mild { background: var(--accent-soft); border-color: var(--accent); }
.ind-key i.dot.contradictory { border-style: dashed; }
.ind-card p { margin: 0 0 12px; font-size: 14px; color: var(--ink-2); }
.ind-card dl { display: grid; grid-template-columns: auto 1fr; gap: 4px 12px; margin: 0; font-size: 14px;
  border-top: 1px solid var(--grid); padding-top: 12px; }
.ind-card dt { color: var(--ink-2); }
.ind-card dd { margin: 0; }
.ind-tabs { display: flex; flex-wrap: wrap; gap: 8px 24px; font-size: 14px; margin: 0 0 24px;
  padding: 0 0 12px; border-bottom: 1px solid var(--grid); }
.ind-tabs a { color: var(--ink-2); text-decoration: none; }
.ind-tabs a[aria-current] { color: var(--ink-1); font-weight: 600; }
.ind-tabs a:hover { color: var(--accent); }
.ind-fig { margin: 24px 0 40px; padding: 24px 0 0; border-top: 1px solid var(--grid); }
.ind-fig h3 { margin: 0 0 4px; }
.ind-fig > p { margin: 0 0 12px; font-size: 14px; color: var(--ink-2); max-width: var(--measure); }
.ind-fig .ind-src { font-size: 12px; color: var(--ink-2); margin: 12px 0 0; max-width: var(--measure); }
.ind-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px 24px; }
.ind-grid.two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.ind-grid.one { grid-template-columns: minmax(0, 1fr); }
@media (max-width: 760px) { .ind-grid, .ind-grid.two { grid-template-columns: 1fr; } }
.ind-panel h4 { font-size: 14px; font-weight: 600; margin: 0 0 4px; }
.ind-panel .ind-sub { font-size: 12px; color: var(--ink-2); margin: 0 0 4px; }
.ind-svg { width: 100%; height: auto; display: block; overflow: visible; }
.ind-svg text { font-size: 11px; fill: var(--ink-2); font-family: inherit; }
.ind-svg text.lab { fill: var(--ink-1); }
.ind-svg .grid { stroke: var(--grid); stroke-width: 1; }
.ind-svg .base { stroke: var(--border-control); stroke-width: 1; }
.ind-svg .mark { stroke: var(--ink-2); stroke-width: 1; stroke-dasharray: 3 3; }
.ind-svg .line { fill: none; stroke-linejoin: round; stroke-linecap: round; }
.ind-svg .accent { stroke: var(--accent); }
.ind-svg .ink { stroke: var(--ink-1); }
.ind-svg .muted { stroke: var(--ink-2); }
.ind-svg .band { fill: var(--accent-soft); stroke: none; }
.ind-svg .p95 { fill: none; stroke: var(--accent); stroke-width: 1; stroke-dasharray: 4 3; opacity: .7; }
.ind-svg rect.bar { fill: var(--accent); }
.ind-svg rect.bar.other { fill: var(--border-control); opacity: .55; }
.ind-svg rect.bar.ref { fill: none; stroke: var(--ink-2); stroke-dasharray: 3 2; }
.ind-key { display: flex; flex-wrap: wrap; gap: 16px; font-size: 12px; color: var(--ink-2); margin: 8px 0 0; }
.ind-key i { display: inline-block; width: 16px; height: 0; border-top: 2px solid var(--accent);
  vertical-align: middle; margin-right: 6px; }
.ind-key i.band { height: 10px; border: 0; background: var(--accent-soft); }
.ind-key i.dash { border-top: 1px dashed var(--accent); }
.ind-key i.mark { border-top: 1px dashed var(--ink-2); }
.ind-table { width: 100%; border-collapse: collapse; font-size: 14px; margin: 8px 0; }
.ind-table th, .ind-table td { text-align: left; padding: 8px 12px 8px 0; border-bottom: 1px solid var(--grid);
  vertical-align: top; }
.ind-table th { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .05em;
  color: var(--ink-2); }
.ind-table td.num { font-variant-numeric: tabular-nums; }
.ind-table .grp td { padding-top: 20px; font-size: 12px; font-weight: 600; text-transform: uppercase;
  letter-spacing: .05em; color: var(--ink-2); }
.ind-scroll { overflow-x: auto; }
.ind-cat { display: inline-block; font-size: 12px; line-height: 1.5; padding: 1px 8px; border-radius: var(--pill);
  border: 1px solid var(--grid); color: var(--ink-2); white-space: nowrap; }
.ind-cat.strong { background: var(--accent); border-color: var(--accent); color: var(--on-accent); }
.ind-cat.mild { background: var(--accent-soft); border-color: var(--border-ghost); color: var(--ink-1); }
.ind-cat.neutral { color: var(--ink-1); }
.ind-cat.contradictory { border: 1px dashed var(--border-control); color: var(--ink-1); }
.ind-cat.na { border-style: dotted; }
.ind-big { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; margin: 16px 0; }
@media (max-width: 720px) { .ind-big { grid-template-columns: 1fr; } }
.ind-big div { border-top: 1px solid var(--grid); padding: 12px 0 0; }
.ind-big b { display: block; font-size: 32px; font-weight: 300; line-height: 1.2; }
.ind-big span { font-size: 14px; color: var(--ink-2); }
.ind-note { font-size: 14px; color: var(--ink-2); max-width: var(--measure); }
.ind-list { padding-left: 20px; max-width: var(--measure); }
"""

READ_GUIDES = {
    "canaries": [
        ("What it shows", "Jobs for young workers in the occupations generative AI can do most "
         "of, against older workers and less exposed jobs."),
        ("How to read the charts", "Above 100: more people at work than in late 2022. Darker "
         "lines: more exposed jobs.", "howto_index"),
        ("What it cannot tell you", "Why employment moved: interest rates and the hiring cycle "
         "move it too. Compare directions, not levels."),
    ],
    "transformation": [
        ("What it shows", "Whether growth, productivity, investment, energy use and interest "
         "rates have left the path their pre-2020 history predicts."),
        ("How to read the charts", "Above the band: Mild (80th percentile) or Strong (95th). "
         "Inside: Neutral. Below: Contradictory.", "howto_band"),
        ("What it cannot tell you", "Whether AI is the reason. The pandemic, energy prices and "
         "interest rates push these series too."),
    ],
    "adoption": [
        ("What it shows", "How many people and firms use AI, and how many job ads ask for it."),
        ("How to read the charts", "Shares in percent. US surveys ask other questions, so compare "
         "levels across the Atlantic only roughly."),
        ("What it cannot tell you", "How much work AI does: using a tool once is not relying on it."),
    ],
    "surplus": [
        ("What it shows", "What generative AI is worth to its users beyond what they pay, which GDP "
         "barely counts."),
        ("How to read it", "What the average user would need to be paid to give it up for a month, "
         "times the number of users."),
        ("What it cannot tell you", "Anything for Europe yet: no Dutch or EU survey asks this."),
    ],
}

STANFORD_NOTE = {
    "canaries": "the US lines below are Stanford’s own published data, the Dutch and EU lines "
                "are rebuilt from open statistics.",
    "transformation": "Stanford does not publish its test results, so the US column is our rerun "
                      "of its method on public US statistics, as are the Dutch and EU columns.",
    "adoption": "the US figures below are the ones Stanford tracks, the Dutch and EU figures come "
                "from official European surveys.",
    "surplus": "the US figures below are Stanford’s own.",
}

CURRENT = ' aria-current="page"'
PAGES = [("", "Overview", "overview"), ("canaries/", "Canaries in the Coal Mine", "canaries"),
         ("transformation/", "Transformation Evidence", "transformation"),
         ("adoption/", "Adoption Monitor", "adoption"), ("surplus/", "Consumer Surplus", "surplus")]


# ------------------------------------------------------------------ data ---

_CACHE = {}


def load():
    if "data" in _CACHE:  # read once per build (pages and downloads)
        return _CACHE["data"]
    _CACHE["data"] = _load()
    return _CACHE["data"]


def _load():
    rows = datastore.read_jsonl(SERIES_STORE)
    series, fetched = {}, {}
    for r in rows:
        series.setdefault(r["series"], {})[r["period"]] = r["value"]
        fetched[r["series"]] = max(fetched.get(r["series"], ""), r.get("fetched", ""))
    return {"series": series, "fetched": fetched,
            "exposure": datastore.read_jsonl(EXPOSURE_STORE),
            "evidence": datastore.read_jsonl(EVIDENCE_STORE)}


def t_of(p):
    return evidence.t_of(p)


def ordered(s):
    return sorted(s, key=t_of)


def rolling(s, k):
    """k-period trailing mean over consecutive periods."""
    ps = ordered(s)
    out = {}
    step = 1.0 / evidence.freq(ps[0]) if ps else 1
    for i in range(k - 1, len(ps)):
        win = ps[i - k + 1:i + 1]
        if t_of(win[-1]) - t_of(win[0]) < (k - 1) * step + 1e-6:
            out[ps[i]] = sum(s[p] for p in win) / k
    return out


def index_to(s, base):
    b = s.get(base)
    if not b:
        return {}
    return {p: v / b * 100 for p, v in s.items()}


def combine(*ss, sign=None):
    """Sum (or signed sum) of series over common periods."""
    sign = sign or [1] * len(ss)
    common = set(ss[0])
    for s in ss[1:]:
        common &= set(s)
    return {p: sum(g * s[p] for g, s in zip(sign, ss)) for p in common}


def exposure_tiers(exposure):
    """ISCO major groups ranked by the ILO (2025) mean exposure of their
    4-digit occupations (each weighted equally, like Stanford's quintiles),
    split into thirds."""
    acc = {}
    for r in exposure:
        acc.setdefault("OC" + r["isco"][0], []).append(r["score"])
    mean = {g: sum(v) / len(v) for g, v in acc.items() if g in ISCO_NAMES and g != "OC0"}
    ranked = sorted(mean, key=mean.get, reverse=True)
    n = len(ranked)
    cut = [ranked[:n // 3], ranked[n // 3:2 * n // 3], ranked[2 * n // 3:]]
    return {t: c for (t, _), c in zip(TIERS, cut)}, mean


def lfs_age(series, geo, oc, age):
    g = lambda a: series.get(f"{geo}.lfs.{oc}.{a}", {})
    if age == "Y15-24":
        return g("Y15-24")
    if age == "Y25-29":
        return combine(g("Y15-29"), g("Y15-24"), sign=[1, -1])
    if age == "Y30-59":
        return combine(g("Y25-59"), g("Y15-29"), g("Y15-24"), sign=[1, -1, 1])
    return g(age)


def tier_lines(series, geo, age, tiers):
    """{tier: index series}: each group's 4-quarter average indexed to
    2022-Q4 = 100, then averaged over the tier's groups."""
    out = {}
    for t, groups in tiers.items():
        idx = []
        for oc in groups:
            s = index_to(rolling(lfs_age(series, geo, oc, age), 4), "2022-Q4")
            if s:
                idx.append(s)
        if idx:
            common = set(idx[0])
            for s in idx[1:]:
                common &= set(s)
            out[t] = {p: sum(s[p] for s in idx) / len(idx) for p in common}
    return out


def last(s):
    if not s:
        return None, None
    p = max(s, key=t_of)
    return p, s[p]


def fmt(x, nd=1):
    if x is None:
        return "n/a"
    s = f"{x:,.{nd}f}"
    return s.replace("-", "−")


def signed(x, nd=1):
    if x is None:
        return "n/a"
    return ("+" if x >= 0 else "−") + f"{abs(x):,.{nd}f}"


def period_label(p):
    if not p:
        return ""
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    if "-Q" in p:
        return f"Q{p[-1]} {p[:4]}"
    if len(p) == 7:
        return f"{months[int(p[5:]) - 1]} {p[:4]}"
    return p


# ---------------------------------------------------------------- charts ---

def nice_ticks(lo, hi, n=4):
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw), default=raw)
    a = math.floor(lo / step) * step
    ticks = []
    v = a
    while v <= hi + step * 0.01:
        ticks.append(round(v, 10))
        v += step
    return ticks


def line_panel(lines, x0, x1, y0, y1, *, band=None, p95=None, base=None, marker=True,
               esc=str, width=300, height=190, ylab=None, xstep=None, mr=78):
    """One small-multiple line chart. lines: [{label, pts:[(t, v)], cls, op, w}]."""
    ml, mt, mb = 34, 14, 22
    W, H = width, height
    px = lambda t: ml + (t - x0) / (x1 - x0) * (W - ml - mr)
    py = lambda v: mt + (1 - (v - y0) / (y1 - y0)) * (H - mt - mb)
    out = [f'<svg class="ind-svg" viewBox="0 0 {W} {H}" role="img" aria-label="{esc(ylab or "chart")}">']
    yt = [v for v in nice_ticks(y0, y1) if y0 - 1e-9 <= v <= y1 + 1e-9]
    for v in yt:
        out.append(f'<line class="grid" x1="{ml}" x2="{W - mr}" y1="{py(v):.1f}" y2="{py(v):.1f}"/>'
                   f'<text x="{ml - 4}" y="{py(v) + 4:.1f}" text-anchor="end">{fmt(v, 0 if abs(yt[-1] - yt[0]) >= 8 else 1)}</text>')
    span = x1 - x0
    step = xstep or (1 if span <= 8 else (2 if span <= 16 else 5))
    for y in range(math.ceil(x0), int(x1) + 1):
        if y % step == 0:
            out.append(f'<text x="{px(y):.1f}" y="{H - 6}" text-anchor="middle">{y}</text>'
                       f'<line class="grid" x1="{px(y):.1f}" x2="{px(y):.1f}" y1="{H - mb}" y2="{H - mb + 3}"/>')
    if base is not None and y0 < base < y1:
        out.append(f'<line class="base" x1="{ml}" x2="{W - mr}" y1="{py(base):.1f}" y2="{py(base):.1f}"/>')
    if band:
        top = " ".join(f"{px(t):.1f},{py(min(max(h, y0), y1)):.1f}" for t, _, h in band)
        bot = " ".join(f"{px(t):.1f},{py(min(max(l_, y0), y1)):.1f}" for t, l_, _ in reversed(band))
        out.append(f'<polygon class="band" points="{top} {bot}"/>')
    if p95:
        out.append('<polyline class="p95" points="'
                   + " ".join(f"{px(t):.1f},{py(min(max(v, y0), y1)):.1f}" for t, v in p95) + '"/>')
    if marker and x0 < CHATGPT < x1:
        out.append(f'<line class="mark" x1="{px(CHATGPT):.1f}" x2="{px(CHATGPT):.1f}" y1="{mt - 4}" '
                   f'y2="{H - mb}"/><text x="{px(CHATGPT) + 3:.1f}" y="{mt + 4}">ChatGPT</text>')
    ends = []
    for ln in lines:
        pts = [(t, v) for t, v in ln["pts"] if x0 <= t <= x1 and v is not None]
        if not pts:
            continue
        d = []
        prev = None
        gap = ln.get("gap", 0.6)
        for t, v in pts:
            cmd = "M" if prev is None or t - prev > gap else "L"
            d.append(f"{cmd}{px(t):.1f},{py(min(max(v, y0), y1)):.1f}")
            prev = t
        op = ln.get("op", 1)
        out.append(f'<path class="line {ln.get("cls", "accent")}" stroke-width="{ln.get("w", 2)}" '
                   f'opacity="{op}" d="{"".join(d)}"/>')
        if ln.get("label"):
            ends.append([py(min(max(pts[-1][1], y0), y1)), ln["label"], px(pts[-1][0])])
    ends.sort()
    for i in range(1, len(ends)):  # keep direct labels apart
        if ends[i][0] - ends[i - 1][0] < 12:
            ends[i][0] = ends[i - 1][0] + 12
    for y, lab, x in ends:
        out.append(f'<text class="lab" x="{x + 4:.1f}" y="{y + 4:.1f}">{esc(lab)}</text>')
    out.append("</svg>")
    return "".join(out)


def y_range(all_vals, pad=0.08, include=None):
    vals = [v for v in all_vals if v is not None]
    if include is not None:
        vals.append(include)
    if not vals:
        return 0, 1
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    d = (hi - lo) * pad
    return lo - d, hi + d


def hbars(rows, esc=str, unit="%", width=640, row_h=20, maxv=None, label_w=150):
    """Horizontal bars: rows [(label, value, cls)] where cls in '', 'other', 'ref'."""
    W = width
    H = row_h * len(rows) + 8
    maxv = maxv or max((v for _, v, _ in rows if v is not None), default=1) * 1.08
    x = lambda v: label_w + v / maxv * (W - label_w - 56)
    out = [f'<svg class="ind-svg" viewBox="0 0 {W} {H}" role="img" aria-label="bar chart">']
    for i, (lab, v, cls) in enumerate(rows):
        y = 4 + i * row_h
        out.append(f'<text class="lab" x="{label_w - 8}" y="{y + row_h * 0.62:.1f}" text-anchor="end">{esc(lab)}</text>')
        if v is None:
            out.append(f'<text x="{label_w}" y="{y + row_h * 0.62:.1f}">no data</text>')
            continue
        out.append(f'<rect class="bar {cls}" x="{label_w}" y="{y + 3}" width="{max(x(v) - label_w, 1):.1f}" '
                   f'height="{row_h - 7}"/><text x="{x(v) + 6:.1f}" y="{y + row_h * 0.62:.1f}">{fmt(v)}{unit}</text>')
    out.append("</svg>")
    return "".join(out)


def key_html(items):
    return '<div class="ind-key">' + "".join(f'<span><i class="{c}" style="{s}"></i>{t}</span>'
                                             for c, s, t in items) + "</div>"


def fig(title, lede, body, source, fid=None, esc=str):
    i = f' id="{fid}"' if fid else ""
    return (f'<section class="ind-fig"{i}><h3>{esc(title)}</h3><p>{lede}</p>{body}'
            f'<p class="ind-src">{source}</p></section>')


def vs_late_2022(v):
    """An index with late 2022 = 100, in words: '12% below late 2022'."""
    d = round(v - 100)
    if d == 0:
        return "level with late 2022"
    return f"{abs(d)}% {'above' if d > 0 else 'below'} late 2022"


def read_guide(items):
    """The three-part 'what it shows / how to read it / what it cannot tell you' strip;
    an item may name a small annotated diagram (a howto_* function) as its third element."""
    return ('<div class="ind-read">' + "".join(
        f'<div><span class="ind-kicker">{it[0]}</span>{globals()[it[2]]() if len(it) > 2 else ""}'
        f'<p>{it[1]}</p></div>'
        for it in items) + "</div>")


def howto_index():
    """Annotated example: an index against late 2022 = 100 (illustration, no data)."""
    W, H, b = 300, 118, 58
    return (f'<svg class="ind-svg ind-howto" viewBox="0 0 {W} {H}" role="img" aria-label="How to read: '
            'lines above 100 mean more jobs than in late 2022, below 100 fewer">'
            f'<line class="base" x1="10" x2="{W - 10}" y1="{b}" y2="{b}"/>'
            f'<text x="10" y="{b - 5}">100 = late 2022</text>'
            f'<line class="mark" x1="96" x2="96" y1="8" y2="{H - 14}"/><text x="100" y="16">ChatGPT</text>'
            '<path class="line accent" stroke-width="2" opacity=".3" d="M10,64 L50,60 L96,58 L140,48 L180,40 L200,36"/>'
            '<path class="line accent" stroke-width="2" d="M10,54 L50,57 L96,58 L140,68 L180,80 L200,84"/>'
            '<text class="lab" x="206" y="40">Less exposed</text>'
            '<text class="lab" x="206" y="88">More exposed</text>'
            f'<text x="10" y="22">↑ more jobs</text><text x="10" y="{H - 4}">↓ fewer jobs</text></svg>')


def howto_band():
    """Annotated example: the transformation test's expected band (illustration, no data)."""
    W, H = 300, 118
    return (f'<svg class="ind-svg ind-howto" viewBox="0 0 {W} {H}" role="img" aria-label="How to read: the '
            'shaded band is what pre-2020 history predicts; a line above it counts as evidence">'
            '<polygon class="band" points="10,84 120,72 200,64 200,96 120,98 10,100"/>'
            '<path class="line ink" stroke-width="2" d="M10,92 L40,90 L80,86 L120,85 L150,72 L180,48 L200,34"/>'
            f'<line class="mark" x1="125" x2="125" y1="8" y2="{H - 14}"/><text x="129" y="16">2020</text>'
            '<text x="10" y="114">Shaded: what history predicts</text>'
            '<text class="lab" x="206" y="38">Above: evidence</text>'
            '<text class="lab" x="206" y="84">Inside: neutral</text>'
            '</svg>')


def cat_dots(ev, indicators, geos, esc=str):
    """One row of squares per economy, one square per indicator, filled by test category."""
    W, cw, lw = 440, 22, 120
    rows = []
    for i, g in enumerate(geos):
        y = 4 + i * 32
        rows.append(f'<text class="lab" x="0" y="{y + 15}">{esc(GEO_NAMES[g])}</text>')
        for j, ind in enumerate(indicators):
            r = ev.get((ind["id"], g))
            cat = r["category"] if r else "na"
            rows.append(f'<rect class="dot {cat}" x="{lw + j * (cw + 8)}" y="{y}" width="{cw}" height="{cw}" '
                        f'rx="2"><title>{esc(ind["name"])}: {CAT_LABEL.get(cat if r else None)}</title></rect>')
    H = 4 + len(geos) * 32
    return (f'<svg class="ind-svg" viewBox="0 0 {W} {H}" role="img" aria-label="Test result per indicator and '
            f'economy">{"".join(rows)}</svg>')


def pts(s):
    return [(t_of(p), s[p]) for p in ordered(s)]


# ----------------------------------------------------------------- pages ---

class Site:
    def __init__(self, data, page, out, esc, ai_chip=None):
        self.d = data
        self.s = data["series"]
        self.page = page
        self.out = out
        self.esc = esc
        self.tiers, self.tier_mean = exposure_tiers(data["exposure"])
        self.ev = evidence.latest_by(data["evidence"])
        self.ev_rows = {}
        self.canary_series = {}
        for r in data["evidence"]:
            self.ev_rows.setdefault((r["indicator"], r["geo"]), []).append(r)

    # --- shared bits
    def tabs(self, current):
        pre = "" if current == "overview" else "../"
        return '<nav class="ind-tabs" aria-label="Indicator dashboards">' + "".join(
            f'<a href="{pre}{h or ("./" if not pre else "")}"'
            f'{CURRENT if k == current else ""}>{self.esc(lbl)}</a>'
            for h, lbl, k in PAGES) + "</nav>"

    def write(self, rel, title, active, body, root):
        d = self.out / "indicators" / rel
        d.mkdir(parents=True, exist_ok=True)
        html = self.page(title, active, f"<style>{CSS}</style>" + body, root=root)
        (d / "index.html").write_text(html, encoding="utf-8")

    def header(self, title, sub, key):
        st = STANFORD_PAGES.get(key, STANFORD)
        return (f'<p class="back"><a href="{"../" if key != "overview" else ""}">AI economic indicators</a></p>'
                if key != "overview" else "") + (
            f'<h1>{self.esc(title)}</h1><p class="sub">{sub}</p>{self.tabs(key)}'
            + (read_guide(READ_GUIDES[key]) if key in READ_GUIDES else "")
            + (f'<p class="ind-note">This dashboard follows Stanford’s '
               f'<a href="{st}">{self.esc(dict((k, l) for _, l, k in PAGES)[key])}</a> '
               f'for the United States; {STANFORD_NOTE.get(key, STANFORD_NOTE["canaries"])}</p>'
               if key != "overview" else ""))

    def last_period(self, ids):
        ps = [last(self.s.get(i, {}))[0] for i in ids]
        ps = [p for p in ps if p]
        return max(ps, key=t_of) if ps else None

    # --- canaries
    def canary_figs(self):
        e = self.esc
        tiers = self.tiers
        x0 = 2021.75
        rows = [("young", "Workers aged 22-25 (US) or 15-24 (NL, EU)", "22-25", "Y15-24"),
                ("early", "Workers aged 26-30 (US) or 25-29 (NL, EU)", "26-30", "Y25-29"),
                ("older", "Workers aged 50+ (US) or 30-59 (NL, EU)", "50+", "Y30-59")]
        figs = []
        headline = {}
        for key, title, us_age, eu_age in rows:
            panels = {}
            us = {q: self.s.get(f"US.canary.q{q}.{us_age}", {}) for q in range(1, 6)}
            panels["US"] = [{"label": ("Q5 most" if q == 5 else ("Q1 least" if q == 1 else f"Q{q}")),
                             "pts": pts(s), "op": QUINTILE_OPACITY[q], "w": 2 if q in (1, 5) else 1.5,
                             "gap": 0.2}
                            for q, s in us.items() if s]
            for g in ("NL", "EU"):
                tl = tier_lines(self.s, g, eu_age, tiers)
                panels[g] = [{"label": lbl, "pts": pts(tl[t]), "op": TIER_OPACITY[t],
                              "w": 2 if t != "middle" else 1.5} for t, lbl in TIERS if t in tl]
                if key == "young" and "high" in tl:
                    headline[g] = last(tl["high"])
                    self.canary_series[g] = tl["high"]
            if key == "young" and us.get(5):
                headline["US"] = last(us[5])
                self.canary_series["US"] = us[5]
            vals = [v for g in panels for ln in panels[g] for t, v in ln["pts"] if t >= x0]
            y0, y1 = y_range(vals, include=100)
            x1 = max([t for g in panels for ln in panels[g] for t, _ in ln["pts"]] + [x0 + 1]) + 0.1
            cells = []
            for g in ("US", "NL", "EU"):
                sub = ("Monthly, ADP payroll, by exposure quintile" if g == "US"
                       else "Quarterly, Labour Force Survey, 4-quarter average, by exposure third")
                cells.append(f'<div class="ind-panel"><h4>{GEO_NAMES[g]}</h4><p class="ind-sub">{sub}</p>'
                             + line_panel(panels.get(g, []), x0, x1, y0, y1, base=100, esc=e,
                                          ylab=f"{title}, {GEO_NAMES[g]}") + "</div>")
            figs.append(fig(
                title, "Employment indexed to late 2022 = 100 (November 2022 for the US, the fourth "
                "quarter of 2022 for NL and the EU), split by how exposed the occupation is to "
                "generative AI. Darker lines are more exposed.",
                f'<div class="ind-grid">{"".join(cells)}</div>'
                + key_html([("", "opacity:1", "Most exposed"), ("", "opacity:.25", "Least exposed"),
                            ("mark", "", "ChatGPT launch, 30 Nov 2022"), ("", "border-top:1px solid var(--border-control)", "Late 2022 = 100")]),
                "Sources: US: Stanford Digital Economy Lab, Canaries in the Coal Mine (ADP payroll "
                "records, exposure quintiles from Eloundou et al.), published downloads. NL and EU: "
                "Eurostat lfsq_eegais (employees by ISCO-08 major group and age); exposure thirds "
                "from the ILO (2025) generative AI exposure index, averaged over each group’s "
                "occupations.", fid=f"canaries-{key}", esc=e))
        return figs, headline

    def page_canaries(self):
        e = self.esc
        figs, headline = self.canary_figs()
        tier_rows = "".join(
            f'<tr><td>{lbl}</td><td>{", ".join(e(ISCO_NAMES[g]) for g in self.tiers[t])}</td>'
            f'<td class="num">{", ".join(fmt(self.tier_mean[g], 2) for g in self.tiers[t])}</td></tr>'
            for t, lbl in TIERS)
        tier_table = (f'<div class="ind-scroll"><table class="ind-table"><thead><tr><th>Third</th>'
                      f'<th>ISCO-08 major groups</th><th>ILO exposure (0-1)</th></tr></thead>'
                      f'<tbody>{tier_rows}</tbody></table></div>')
        # spotlight occupations
        cells = []
        allv = []
        spot = []
        for k, name in SPOTLIGHT:
            us_lines = [{"label": lbl, "pts": pts(self.s.get(f"US.occ.{k}.{a}", {})), "op": op, "gap": 0.2}
                        for a, lbl, op in (("22-25", "22-25", 1), ("26-30", "26-30", .55), ("50+", "50+", .25))]
            nl = index_to(rolling(self.s.get(f"NL.occ.{k}", {}), 4), "2022-Q4")
            nl_lines = [{"label": "All ages", "pts": pts(nl), "cls": "ink"}]
            allv += [v for ln in us_lines + nl_lines for t, v in ln["pts"] if t >= 2021.75]
            spot.append((k, name, us_lines, nl_lines))
        y0, y1 = y_range(allv, include=100)
        for k, name, us_lines, nl_lines in spot:
            cells.append(f'<div class="ind-panel"><h4>{e(name)}: United States</h4>'
                         f'<p class="ind-sub">Monthly, by age</p>'
                         + line_panel(us_lines, 2021.75, 2026.9, y0, y1, base=100, esc=e, ylab=name, width=440, height=220) + "</div>")
            cells.append(f'<div class="ind-panel"><h4>{e(NL_SPOTLIGHT_NAMES[k])}: Netherlands</h4>'
                         f'<p class="ind-sub">Quarterly, all ages, 4-quarter average</p>'
                         + line_panel(nl_lines, 2021.75, 2026.9, y0, y1, base=100, esc=e, ylab=name, width=440, height=220) + "</div>")
        spot_fig = fig(
            "Spotlight occupations",
            "Stanford follows four occupations: two of the most exposed (software developers, "
            "customer service) and two of the least (stock clerks, home health aides). For the "
            "Netherlands the closest CBS occupations are shown for all ages: CBS publishes "
            "occupation by age only as separate tables, not crossed.",
            f'<div class="ind-grid two">{"".join(cells)}</div>',
            "Sources: US: Stanford Digital Economy Lab spotlight downloads. NL: CBS StatLine "
            "86320NED (employed labour force by occupation, BRC 2014), quarterly.", fid="spotlight", esc=e)
        # NL monthly jobs by industry and age
        cells = []
        allv = []
        ind_lines = []
        for k, name in INDUSTRIES:
            older = combine(*[self.s.get(f"NL.jobs.{k}.{a}", {}) for a in
                              ("30-35", "35-40", "40-45", "45-50", "50-55", "55-60", "60-65")])
            lines = []
            for lbl, s, op in (("20-24", self.s.get(f"NL.jobs.{k}.20-25", {}), 1),
                               ("25-29", self.s.get(f"NL.jobs.{k}.25-30", {}), .55),
                               ("30-64", older, .25)):
                idx = index_to(rolling(s, 12), "2022-11")
                lines.append({"label": lbl, "pts": pts(idx), "op": op, "gap": 0.2})
            allv += [v for ln in lines for t, v in ln["pts"] if t >= 2019]
            ind_lines.append((k, name, lines))
        y0, y1 = y_range(allv, include=100)
        for k, name, lines in ind_lines:
            cells.append(f'<div class="ind-panel"><h4>{e(name)}</h4>'
                         + line_panel(lines, 2019, 2026.75, y0, y1, base=100, esc=e, ylab=name) + "</div>")
        jobs_last = self.last_period(["NL.jobs.all.20-25"])
        jobs_fig = fig(
            "Netherlands: young employees by industry, monthly",
            "Employee jobs from the payroll register (polisadministratie), 12-month average, "
            "indexed to November 2022 = 100, for workers aged 20-24, 25-29 and 30-64. Industries "
            "with many AI-exposed jobs (information and communication, finance, professional "
            "services) sit next to industries with few. This is the closest Dutch open data come "
            f"to Stanford’s monthly payroll view. Latest month: {period_label(jobs_last)}.",
            f'<div class="ind-grid">{"".join(cells)}</div>'
            + key_html([("", "opacity:1", "Aged 20-24"), ("", "opacity:.55", "25-29"),
                        ("", "opacity:.25", "30-64"), ("mark", "", "ChatGPT launch")]),
            "Source: CBS StatLine 83451NED (employee jobs by age and industry, not seasonally "
            "adjusted; 12-month average). Counts are published in thousands, so small groups move "
            "in steps.", fid="nl-industries", esc=e)
        hl = " ".join(
            f"{GEO_NAMES[g]}: {vs_late_2022(headline[g][1])} ({period_label(headline[g][0])})."
            for g in ("US", "NL", "EU") if headline.get(g))
        body = self.header(
            "Canaries in the Coal Mine",
            "Are young workers in the jobs most exposed to generative AI losing ground? Employment "
            "by age and exposure since the launch of ChatGPT, for the United States, the "
            "Netherlands and the European Union.", "canaries")
        body += (f'<h2>Most exposed occupations, youngest workers</h2>'
                 f'<p>Employment of the youngest workers in the most exposed group. {e(hl)}</p>'
                 + "".join(figs) + spot_fig + jobs_fig
                 + "<h2>How exposure is measured</h2>"
                 "<p>Stanford sorts US occupations into five equal groups by Eloundou et al.’s "
                 "exposure measure, with ADP payroll data at the level of single occupations. "
                 "European statistics publish employment by age only for the nine broad ISCO-08 "
                 "groups, so this page ranks those nine groups by the ILO’s 2025 generative AI "
                 "exposure index (the mean over each group’s 4-digit occupations) and splits them "
                 "into thirds. Each group counts equally within its third, as each occupation does "
                 "in Stanford’s quintiles.</p>" + tier_table
                 + "<h2>What this cannot show</h2><ul class=\"ind-list\">"
                 "<li>Broad groups mix exposed and unexposed jobs: a clerical group holds both "
                 "bookkeepers and mail carriers. Effects that Stanford sees in single occupations "
                 "can be diluted here.</li>"
                 "<li>The Labour Force Survey is a sample survey. Young workers in small groups "
                 "(agriculture, managers) are few, so their lines are noisy; the 4-quarter average "
                 "smooths but does not remove this.</li>"
                 "<li>The US and European lines differ in source (payroll records against a "
                 "survey), age bands and exposure measure. Compare directions, not levels.</li>"
                 "<li>None of these lines says why employment moved. Interest rates, the post-COVID "
                 "hiring cycle and sector shifts all move them too.</li></ul>"
                 "<p class=\"ind-note\">A closer Dutch replication (single occupations by age, "
                 "monthly) needs CBS microdata through Remote Access; see the plan in the "
                 "project files.</p>")
        self.write("canaries/", "Canaries in the Coal Mine: NL, EU and US", "indicators/canaries", body, "../..")
        return headline

    # --- transformation
    def transformation_counts(self):
        out = {}
        for g in evidence.GEOS:
            c = {}
            for ind in evidence.INDICATORS:
                r = self.ev.get((ind["id"], g))
                if r:
                    c[r["category"]] = c.get(r["category"], 0) + 1
            out[g] = c
        return out

    def page_transformation(self):
        e = self.esc
        counts = self.transformation_counts()
        # the grid
        head = "<tr><th>Indicator</th>" + "".join(f"<th>{GEO_NAMES[g]}</th>" for g in evidence.GEOS) + "</tr>"
        rows, group = [], None
        for ind in evidence.INDICATORS:
            if ind["group"] != group:
                group = ind["group"]
                rows.append(f'<tr class="grp"><td colspan="4">{e(group)}</td></tr>')
            cells = []
            for g in evidence.GEOS:
                r = self.ev.get((ind["id"], g))
                if r:
                    cells.append(f'<td><span class="ind-cat {r["category"]}">{CAT_LABEL[r["category"]]}</span>'
                                 f'<br><span class="small muted">{period_label(r["period"])}, '
                                 f'{fmt(r["pct"], 0)}th percentile</span></td>')
                else:
                    cells.append('<td><span class="ind-cat na">Not yet</span></td>')
            link = f'<a href="#{ind["id"]}">{e(ind["name"])}</a>' if ind.get("available") is not False else e(ind["name"])
            rows.append(f"<tr><td>{link}</td>{''.join(cells)}</tr>")
        n_avail = sum(1 for i in evidence.INDICATORS if i.get("available") is not False)
        summary = "".join(
            f'<div><b>{counts[g].get("strong", 0) + counts[g].get("mild", 0)} of {n_avail}</b>'
            f'<span>{GEO_NAMES[g]}: indicators with strong or mild evidence '
            f'({counts[g].get("strong", 0)} strong, {counts[g].get("mild", 0)} mild, '
            f'{counts[g].get("neutral", 0)} neutral, {counts[g].get("contradictory", 0)} contradictory)</span></div>'
            for g in evidence.GEOS)
        grid = (f'<div class="ind-big">{summary}</div><div class="ind-scroll"><table class="ind-table">'
                f'<thead>{head}</thead><tbody>{"".join(rows)}</tbody></table></div>'
                '<p class="ind-note">Strong: the latest one-year average is at or above the 95th '
                'percentile of what the pre-2020 history predicts. Mild: 80th to 95th. Neutral: '
                'between the 20th and 80th. Contradictory: at or below the 20th, moving the other '
                'way. Stanford’s two producer-price (NAPCS) indicators have no European counterpart '
                'yet.</p>')
        figs = []
        for ind in evidence.INDICATORS:
            if ind.get("available") is False:
                continue
            panels = []
            for g in evidence.GEOS:
                s = self.s.get(f"{g}.{ind['id']}", {})
                if not s:
                    panels.append((g, [], None, None, None))
                    continue
                data, back = evidence.transformed(ind, s)
                k = evidence.freq(ordered(data)[0]) if data else 1
                ma = {p: back(v) for p, v in rolling(data, k).items()} if data else {}
                lines = [{"label": "Actual", "pts": pts({p: v for p, v in ma.items() if t_of(p) >= 2005}),
                          "cls": "ink", "w": 1.75, "gap": 1.1}]
                er = sorted(self.ev_rows.get((ind["id"], g), []), key=lambda r: t_of(r["period"]))
                band = [(t_of(r["period"]), r["p20"], r["p80"]) for r in er]
                p95 = [(t_of(r["period"]), r["p95"]) for r in er]
                panels.append((g, lines, band, p95, self.ev.get((ind["id"], g))))
            x1 = max([t for _, ls, *_ in panels for ln in ls for t, _ in ln["pts"]] + [2021]) + 0.3
            cells = []
            for g, lines, band, p95, r in panels:
                # each region on its own scale: definitions differ (Stanford shows
                # one chart per series too)
                y0, y1 = y_range([v for ln in lines for _, v in ln["pts"]]
                                 + [b for _, a, c in (band or []) for b in (a, c)]
                                 + [v for _, v in (p95 or [])])
                cat = (f'<span class="ind-cat {r["category"]}">{CAT_LABEL[r["category"]]}</span> '
                       f'<span class="small muted">{period_label(r["period"])}: {fmt(r["value"], 2)}</span>'
                       if r else '<span class="ind-cat na">Not yet</span>')
                src = ind["sources"].get(g, "")
                cells.append(f'<div class="ind-panel"><h4>{GEO_NAMES[g]}</h4><p class="ind-sub">{cat}</p>'
                             + (line_panel(lines, 2005, x1, y0, y1, band=band, p95=p95, marker=False,
                                           base=0 if y0 < 0 < y1 else None, esc=e,
                                           ylab=f'{ind["name"]}, {GEO_NAMES[g]}') if lines else
                                '<p class="small muted">No data.</p>')
                             + f'<p class="ind-sub">{e(src)}</p></div>')
            figs.append(fig(
                f'{ind["name"]} ({ind["unit"]})' if ind["unit"] else ind["name"],
                e(ind["why"]) + " Line: one-year average of the data. Shaded: the 20th to 80th "
                "percentile of what the pre-2020 history predicts, holding the trend at its 2010 "
                "level; dashed: the 95th percentile.",
                f'<div class="ind-grid">{"".join(cells)}</div>'
                + key_html([("", "border-top-color:var(--ink-1)", "Actual, one-year average"),
                            ("band", "", "Expected range (20th-80th percentile)"),
                            ("dash", "", "95th percentile")]),
                "Method as Stanford’s Transformation Evidence Dashboard: linear trend with AR(p) "
                f"residuals fitted on {int(evidence.FIT_FROM)}-2019, {evidence.BOOT} bootstrap draws.",
                fid=ind["id"], esc=e))
        body = self.header(
            "Transformation Evidence",
            "Is the economy moving outside its pre-AI path? Ten of Stanford’s twelve macro "
            "indicators, each tested against what its own history before 2020 would predict, for "
            "the Netherlands, the European Union and the United States.", "transformation")
        body += ("<h2>Evidence by indicator</h2>" + grid + "".join(figs)
                 + "<h2>How the test works</h2><ol class=\"ind-list\">"
                 "<li>Each series is turned so that up means transformation. Shares are "
                 "logit-transformed; energy and electricity are growth of the 12-month total.</li>"
                 f"<li>A linear trend with autoregressive residuals is fitted on {int(evidence.FIT_FROM)} "
                 "to 2019 (or from the series’ first year, if later). The number of lags is chosen "
                 "by BIC.</li>"
                 f"<li>{evidence.BOOT} synthetic histories are drawn from that model and the model is "
                 "refitted on each. Each draw then simulates the years after 2019 around its fitted "
                 "2010 level, with the trend held flat, so a series that keeps climbing as it did "
                 "before 2020 counts as evidence.</li>"
                 "<li>The latest one-year average of the data is placed in that simulated "
                 "distribution, which sets the category.</li></ol>"
                 "<h2>What this cannot show</h2><ul class=\"ind-list\">"
                 "<li>A strong reading says the indicator is unusual for its history, not that AI "
                 "caused it. Energy prices, the pandemic recovery and interest-rate policy move "
                 "these series too.</li>"
                 "<li>The Dutch and EU intangible-capital shares jump in 2015, largely because "
                 "multinationals moved intellectual property onto Irish and Dutch balance sheets. "
                 "Holding the trend at its 2010 level counts that jump as evidence; read those "
                 "readings with care.</li>"
                 "<li>European capital stock data arrive with a lag of one to two years, so those "
                 "readings end earlier than the US ones.</li>"
                 "<li>The EU real rate uses the euro-area long-term rate and the ECB’s survey of "
                 "long-term inflation expectations; the Dutch one uses the Dutch 10-year rate with "
                 "the same expectation.</li>"
                 "<li>Stanford does not publish its test results as data, so the US column is our "
                 "rerun of the method on public US series, not Stanford’s own numbers.</li></ul>")
        self.write("transformation/", "Transformation Evidence: NL, EU and US", "indicators/transformation", body, "../..")
        return counts

    # --- adoption
    def page_adoption(self):
        e = self.esc
        s = self.s
        y = lambda sid: last(s.get(sid, {}))
        # individuals: NL vs EU by use
        rows = []
        for code, lbl in GENAI_USES:
            for g in ("NL", "EU"):
                p, v = y(f"{g}.genai.{code}.IND_TOTAL")
                rows.append((f"{lbl}: {g}", v, "" if g == "NL" else "other"))
        us_p, us_v = y("US.genai_any_use")
        rows.insert(2, ("Any use: US*", us_v, "ref"))
        genai_year = y("NL.genai.I_IUAI.IND_TOTAL")[0]
        f1 = fig("Who uses generative AI",
                 f"Share of people aged 16-74 who used generative AI tools in the past three months, "
                 f"{genai_year}, the Netherlands against the EU average.",
                 hbars(rows, esc=e, maxv=100),
                 "Source: Eurostat isoc_ai_iaiu (ICT usage in households and by individuals). "
                 f"*US: {e(period_label(us_p))}, Bick, Blandin and Deming’s Real-Time Population "
                 "Survey as reported by Stanford’s Adoption Monitor; a different survey and "
                 "question, so not directly comparable.", fid="individuals", esc=e)
        rows = []
        for code, lbl in GENAI_GROUPS:
            for g in ("NL", "EU"):
                rows.append((f"{lbl}: {g}", y(f"{g}.genai.I_IUAI.{code}")[1], "" if g == "NL" else "other"))
        f2 = fig("By age and sex", f"Any use of generative AI, {genai_year}.", hbars(rows, esc=e, maxv=100),
                 "Source: Eurostat isoc_ai_iaiu.", fid="groups", esc=e)
        rank = []
        for sid, ser in s.items():
            if sid.endswith(".genai.I_IUAI.IND_TOTAL") and ser:
                c = sid.split(".")[0]
                rank.append((COUNTRY_NAMES.get(c, c), last(ser)[1], "" if c in ("NL", "EU") else "other"))
        rank.sort(key=lambda r: -(r[1] or 0))
        f3 = fig("Across Europe", f"Any use of generative AI by country, {genai_year}. The Netherlands "
                 "and the EU average are highlighted.", hbars(rank, esc=e, maxv=100, row_h=18),
                 "Source: Eurostat isoc_ai_iaiu.", fid="countries", esc=e)
        # firms
        lines = []
        for g, cls, op in (("NL", "accent", 1), ("EU", "ink", 1)):
            ser = s.get(f"{g}.firms.E_AI_TANY", {})
            lines.append({"label": g, "pts": pts(ser), "cls": cls, "gap": 2.1, "op": op})
        vals = [v for ln in lines for _, v in ln["pts"]]
        firm_last = y("NL.firms.E_AI_TANY")
        f4 = fig("Firms using AI",
                 "Share of enterprises with 10 or more employees that use at least one AI "
                 "technology. Stanford’s firm view relies on executive surveys (US, UK, Germany, "
                 "Australia); the EU’s own enterprise survey is the European counterpart.",
                 '<div class="ind-grid two"><div class="ind-panel"><h4>Any AI technology</h4>'
                 + line_panel(lines, 2020.5, 2026, 0, max(vals + [10]) * 1.15, esc=e, marker=True,
                              ylab="Firms using AI", width=440, height=260) + "</div><div class=\"ind-panel\">"
                 f"<h4>By technology, {firm_last[0]}</h4>"
                 + hbars([(f"{lbl}: {g}", y(f"{g}.firms.{c}")[1], "" if g == "NL" else "other")
                          for c, lbl in FIRM_TECH for g in ("NL", "EU")], esc=e, width=420, row_h=17,
                         label_w=170)
                 + "</div></div>",
                 "Source: Eurostat isoc_eb_ai (ICT usage in enterprises), 2021, 2023, 2024 and 2025 "
                 "waves.", fid="firms", esc=e)
        rank = []
        for sid, ser in s.items():
            if sid.endswith(".firms.E_AI_TANY") and ser:
                c = sid.split(".")[0]
                rank.append((COUNTRY_NAMES.get(c, c), last(ser)[1], "" if c in ("NL", "EU") else "other"))
        rank.sort(key=lambda r: -(r[1] or 0))
        f5 = fig("Firms across Europe", f"Enterprises using AI by country, {firm_last[0]}.",
                 hbars(rank, esc=e, maxv=max(r[1] for r in rank) * 1.1, row_h=18),
                 "Source: Eurostat isoc_eb_ai.", fid="firm-countries", esc=e)
        # postings
        lines = []
        for c in ("NL", "US", "GB", "DE", "FR", "IE", "ES", "IT"):
            ser = s.get(f"{c}.ai_postings", {})
            if ser:
                lines.append({"label": COUNTRY_NAMES.get(c, c) if c != "GB" else "UK",
                              "pts": pts(ser), "cls": "accent" if c == "NL" else ("ink" if c == "US" else "muted"),
                              "w": 2.5 if c in ("NL", "US") else 1.25, "op": 1 if c in ("NL", "US") else .6,
                              "gap": 0.2})
        vals = [v for ln in lines for _, v in ln["pts"]]
        post_last = self.last_period(["NL.ai_postings"])
        f6 = fig("Job postings that mention AI",
                 "Share of job postings on Indeed that mention AI or generative AI, monthly average "
                 f"of the daily share. Latest month: {period_label(post_last)}.",
                 '<div class="ind-grid one"><div class="ind-panel">'
                 + line_panel(lines, 2019, 2026.9, 0, max(vals) * 1.1, esc=e, width=900, height=340,
                              ylab="AI job postings") + "</div></div>",
                 "Source: Indeed Hiring Lab, AI tracker (CC BY 4.0), "
                 "<a href=\"https://github.com/hiring-lab/ai-tracker\">github.com/hiring-lab/ai-tracker</a>. "
                 "Not on Stanford’s dashboard; added because it is the one monthly adoption signal "
                 "published for all three regions.", fid="postings", esc=e)
        body = self.header(
            "Adoption Monitor",
            "How many people and firms use AI? Surveys of individuals and enterprises in the "
            "Netherlands and the EU, with the US figures Stanford tracks.", "adoption")
        body += ("<h2>People</h2>" + f1 + f2 + f3 + "<h2>Firms</h2>" + f4 + f5
                 + "<h2>Hiring</h2>" + f6
                 + "<h2>What this cannot show</h2><ul class=\"ind-list\">"
                 "<li>Eurostat’s household survey asks once a year about the past three months; "
                 "Stanford’s US individual surveys run monthly or quarterly with other questions. "
                 "Levels across the Atlantic are not comparable; changes within a region are.</li>"
                 "<li>Using a tool is not the same as relying on it: none of these surveys "
                 "measures how much work AI does.</li></ul>")
        self.write("adoption/", "Adoption Monitor: NL, EU and US", "indicators/adoption", body, "../..")
        return {"NL": y("NL.genai.I_IUAI.IND_TOTAL"), "EU": y("EU.genai.I_IUAI.IND_TOTAL"),
                "US": (us_p, us_v), "firms_NL": firm_last, "firms_EU": y("EU.firms.E_AI_TANY")}

    # --- surplus
    def page_surplus(self):
        e = self.esc
        g = lambda k: last(self.s.get(k, {}))
        tot, wta, users = g("US.surplus_total"), g("US.surplus_wta_mean"), g("US.surplus_users")
        body = self.header(
            "Consumer Surplus",
            "What is generative AI worth to the people who use it, beyond what they pay? Stanford "
            "measures it for the United States; no one measures it yet for the Netherlands or "
            "the EU.", "surplus")
        body += (f'<h2>United States</h2><div class="ind-big">'
                 f'<div><b>${fmt(tot[1], 0)} billion</b><span>a year, consumer surplus ({period_label(tot[0])})</span></div>'
                 f'<div><b>${fmt(wta[1], 0)}</b><span>a month: what the average user would need to be paid to give up generative AI</span></div>'
                 f'<div><b>{fmt(users[1], 0)} million</b><span>US users</span></div></div>'
                 f'<p class="ind-note">Source: Stanford Digital Economy Lab, '
                 f'<a href="{STANFORD_PAGES["surplus"]}">GDP-B Surplus Observer</a>: “In July of 2026, '
                 'the average generative AI user would need to be paid $120 to give up access to these '
                 'tools for a month. Multiplied by the 127 million users, this yields an aggregate '
                 'consumer surplus of $183 billion per year.”</p>'
                 "<h2>Netherlands and EU</h2>"
                 "<p>Not measured. Stanford’s number comes from its own monthly online survey that "
                 "asks users how much money they would accept to give up a tool for a month "
                 "(GDP-B, after Brynjolfsson, Collis and Eggers). No Dutch or European statistics "
                 "office asks this question, and the figure cannot be derived from national "
                 "accounts: free services add almost nothing to GDP, which is the point of the "
                 "measure.</p>"
                 "<p>What a European version needs: a representative online panel in the "
                 "Netherlands (and ideally a few other EU countries), the same choice questions as "
                 "Stanford’s, repeated every few months. The Dutch adoption numbers on the "
                 "<a href=\"../adoption/\">Adoption Monitor</a> give the user count it would be "
                 "multiplied by.</p>")
        self.write("surplus/", "Consumer Surplus: NL, EU and US", "indicators/surplus", body, "../..")
        return tot

    # --- overview
    def page_overview(self, canaries, counts, adoption, surplus):
        e = self.esc
        n_avail = sum(1 for i in evidence.INDICATORS if i.get("available") is not False)

        short = {"US": "US", "NL": "NL", "EU": "EU"}
        cls = {"US": "ink", "NL": "accent", "EU": "muted"}
        x0 = 2021.75
        lines = []
        for g in ("US", "NL", "EU"):
            ser = self.canary_series.get(g)
            if ser:
                d = round(last(ser)[1] - 100)
                lines.append({"label": f"{short[g]} {'+' if d > 0 else ''}{d}%", "pts": pts(ser),
                              "cls": cls[g], "w": 2, "gap": 0.3})
        vals = [v for ln in lines for t, v in ln["pts"] if t >= x0]
        y0, y1 = y_range(vals, include=100)
        x1 = max([t for ln in lines for t, _ in ln["pts"]] + [x0 + 1]) + 0.05
        can = line_panel(lines, x0, x1, y0, y1, base=100, esc=e, width=440, height=200,
                         ylab="Employment of the youngest workers in the most exposed jobs, late 2022 = 100")
        avail = [i for i in evidence.INDICATORS if i.get("available") is not False]
        tr = (cat_dots(self.ev, avail, ("US", "NL", "EU"), esc=e)
              + key_html([("dot strong", "", "Strong"), ("dot mild", "", "Mild"),
                          ("dot neutral", "", "Neutral"), ("dot contradictory", "", "Contradictory")]))
        ad = hbars([("United States*", adoption["US"][1], ""), ("Netherlands", adoption["NL"][1], ""),
                    ("European Union", adoption["EU"][1], "")], esc=e, width=440, row_h=30, maxv=100,
                   label_w=110)
        su = (f'<div class="ind-figure"><b>${fmt(surplus[1], 0)} billion</b>'
              f'<span>a year in the United States ({period_label(surplus[0])})</span></div>'
              '<p class="ind-cardnote">Netherlands and EU: not measured yet.</p>')

        def card(href, name, question, why, visual, note=""):
            return (f'<a class="ind-card" href="{href}"><span class="ind-kicker">{e(name)}</span>'
                    f'<h3>{e(question)}</h3><p>{why}</p><div class="ind-vis">{visual}</div>'
                    + (f'<p class="ind-cardnote">{note}</p>' if note else "")
                    + f'<span class="ind-more">Open {e(name)}</span></a>')

        cards = (
            card("canaries/", "Canaries in the Coal Mine",
                 "Are young workers in AI-exposed jobs losing ground?",
                 "Youngest workers in the most exposed jobs, late 2022 = 100.", can)
            + card("transformation/", "Transformation Evidence",
                   "Are growth, productivity or investment leaving their old path?",
                   f"{len(avail)} indicators, each tested against its pre-2020 history.", tr)
            + card("adoption/", "Adoption Monitor",
                   "How many people use generative AI?",
                   "Share of people who used it.", ad,
                   "*A different US survey, so compare roughly.")
            + card("surplus/", "Consumer Surplus",
                   "What is AI worth to its users beyond what they pay?",
                   "What users would need to be paid to give it up.", su))
        all_ids = list(self.s)
        latest = self.last_period([i for i in all_ids if not i.startswith("US.surplus") and i != "US.genai_any_use"])
        fetched = max(self.d["fetched"].values()) if self.d["fetched"] else ""
        coverage = [
            ("Canaries in the Coal Mine", "ADP payroll, monthly, single occupations by age",
             "Eurostat Labour Force Survey (9 occupation groups by age, quarterly); CBS payroll "
             "jobs by age and industry (monthly); CBS occupations (all ages)", "Partial"),
            ("Transformation Evidence", "12 macro indicators, US statistics",
             "Eurostat, CBS-based national accounts, ECB, AMECO; 10 of 12 indicators", "10 of 12"),
            ("Adoption Monitor", "Individual surveys (monthly) and executive surveys",
             "Eurostat household and enterprise surveys (yearly); Indeed postings (monthly)", "Most"),
            ("Consumer Surplus (GDP-B)", "Stanford’s own willingness-to-accept survey",
             "No European survey yet", "None"),
        ]
        cov = ("<div class=\"ind-scroll\"><table class=\"ind-table\"><thead><tr><th>Dashboard</th>"
               "<th>Stanford (US)</th><th>Here (NL, EU)</th><th>Match</th></tr></thead><tbody>"
               + "".join(f"<tr><td>{e(a)}</td><td>{e(b)}</td><td>{e(c)}</td><td>{e(d)}</td></tr>"
                         for a, b, c, d in coverage) + "</tbody></table></div>")
        read = read_guide([
            ("What this is", "Public statistics that would move first if AI were reshaping work and "
             f"growth, built after Stanford’s <a href=\"{STANFORD}\">AI Economic Indicators</a>."),
            ("How to read it", "Each number is set against the same economy before ChatGPT, its "
             "pre-2020 trend, or the other two economies."),
            ("What it cannot tell you", "Why a number moved. A difference here is never proof that AI "
             "caused it."),
        ])
        body = (
            "<h1>AI economic indicators</h1>"
            "<p class=\"sub\">Is AI showing up in the economy yet? Four sets of public statistics "
            "that would move first if it were, for the United States, the Netherlands and the "
            "European Union side by side.</p>" + self.tabs("overview") + read
            + "<h2>Four things to watch</h2>"
            + f'<div class="ind-cards">{cards}</div>'
            + "<p class=\"ind-note\">For how this evidence bears on the debate, see the questions on "
              "<a href=\"../debate/productivity/\">productivity and growth</a> and "
              "<a href=\"../debate/jobs/\">jobs</a>.</p>"
            + "<h2>How this compares to Stanford</h2>"
            + "<p>The US figures are Stanford’s own where it publishes them. European statistics "
              "are less detailed, so some dashboards match Stanford’s closely and some only in part.</p>"
            + cov
            + "<h2>Updates</h2>"
            + ("<p>Every series and test result is free to download as CSV and JSON under "
              "<a href=\"../data/#indicators\">Data downloads</a>.</p>"
               if (self.out / "data" / "index.html").exists() else "")
            + (f"<p>The data are collected every month from CBS, Eurostat, the ECB, the European "
              f"Commission (AMECO), the US statistical agencies (via FRED, BEA, EIA), Indeed "
              f"Hiring Lab, the ILO and Stanford’s published downloads. Latest observation: "
              f"{period_label(latest)}; last collected {e(fetched)}. Most European series are "
              f"quarterly or yearly and arrive one to two years late for capital stocks.</p>"
              "<p class=\"ind-note\">Credit: the dashboard structure, the canaries design and the "
              "transformation test are the Stanford Digital Economy Lab’s (Brynjolfsson, Chandar, "
              "Chen and colleagues). This is an independent replication for Europe, not affiliated "
              "with Stanford.</p>"))
        self.write("", "AI economic indicators: Netherlands, EU and US", "indicators/overview", body, "..")


# ------------------------------------------------------------------ home ---
# Three indicators on the home page (Bob, 2026-11-10: "some of the indicators
# are great for the home page, do a selection of 3"): the ones a newcomer reads
# at a glance and that move month to month. Young workers in the most exposed
# jobs (Canaries), who uses generative AI (Adoption), and job postings that
# mention AI (Indeed). Worded as differences between economies, like the
# dashboards themselves, never as AI's effect.

HOME_CSS = """
.home-ind { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }
@media (max-width: 900px) { .home-ind { grid-template-columns: 1fr; } }
.home-ind .ind-card { padding: 20px 20px 16px; }
.home-ind .ind-card h3 { margin: 4px 0 12px; }
.home-ind .ind-card dl.ind-trio { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px; margin: 0 0 12px; border-top: 0; padding-top: 0; }
.ind-trio div { border-top: 1px solid var(--grid); padding-top: 8px; }
.ind-trio dt { font-size: 12px; color: var(--ink-2); }
.ind-trio dd { margin: 0 !important; font-size: 22px; font-weight: 300; line-height: 1.2; color: var(--ink-1);
  font-variant-numeric: tabular-nums; }
.home-ind .ind-card p.ind-lede { margin: 0 0 8px; }
.home-ind .ind-svg { margin: 4px 0 0; }
.home-ind .ind-card p.ind-src { font-size: 12px; margin: 8px 0 0; }
"""


def _home_lines(spec):
    return [{"label": lbl, "pts": p, "cls": cls, "w": w, "gap": gap}
            for lbl, p, cls, w, gap in spec if p]


def home(esc, root="."):
    """The home page's indicator strip, or "" when the stores are empty."""
    data = load()
    if not data["series"]:
        return ""
    site = Site(data, None, None, esc)
    s = site.s
    e = esc
    W, H = 280, 170

    def trio(items):
        return ('<dl class="ind-trio">' + "".join(
            f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in items if v) + "</dl>")

    def pct(v, nd=0):
        return f"{fmt(v, nd)}%" if v is not None else ""

    def chg(v):
        d = round(v - 100)
        return "±0%" if d == 0 else f"{'+' if d > 0 else '−'}{abs(d)}%"

    # 1. Canaries: youngest workers, most exposed jobs, late 2022 = 100
    tiers = site.tiers
    nl = tier_lines(s, "NL", "Y15-24", tiers).get("high", {})
    eu = tier_lines(s, "EU", "Y15-24", tiers).get("high", {})
    us = s.get("US.canary.q5.22-25", {})
    lines = _home_lines([("US", pts(us), "ink", 1.75, 0.2), ("EU", pts(eu), "muted", 1.75, 0.6),
                         ("NL", pts(nl), "accent", 2.25, 0.6)])
    x0 = 2021.75
    vals = [v for ln in lines for t, v in ln["pts"] if t >= x0]
    x1 = max([t for ln in lines for t, _ in ln["pts"]] + [x0 + 1]) + 0.1
    y0, y1 = y_range(vals, include=100)
    can_chart = line_panel(lines, x0, x1, y0, y1, base=100, esc=e, width=W, height=H, mr=30,
                           ylab="Employment of the youngest workers in the most AI-exposed jobs, late 2022 = 100")
    l_nl, l_eu, l_us = last(nl), last(eu), last(us)
    can = (trio([(GEO_NAMES["NL"], chg(l_nl[1]) if l_nl[0] else ""),
                 ("EU", chg(l_eu[1]) if l_eu[0] else ""), ("US", chg(l_us[1]) if l_us[0] else "")])
           + f'<p class="ind-lede">Employment of the youngest workers in the most exposed jobs, '
             f'against late 2022. Latest: {period_label(l_nl[0])} (NL, EU), '
             f'{period_label(l_us[0])} (US).</p>')

    # 2. Adoption: firms using AI over time, people's use as context
    y = lambda sid: last(s.get(sid, {}))
    f_nl, f_eu = s.get("NL.firms.E_AI_TANY", {}), s.get("EU.firms.E_AI_TANY", {})
    lines = _home_lines([("EU", pts(f_eu), "muted", 1.75, 2.1), ("NL", pts(f_nl), "accent", 2.25, 2.1)])
    vals = [v for ln in lines for _, v in ln["pts"]]
    ad_chart = (line_panel(lines, 2020.5, 2025.5, 0, max(vals + [10]) * 1.15, esc=e, width=W,
                           height=H, mr=30, ylab="Firms using AI") if vals else "")
    a_nl, a_eu, a_us = y("NL.genai.I_IUAI.IND_TOTAL"), y("EU.genai.I_IUAI.IND_TOTAL"), y("US.genai_any_use")
    first_nl = ordered(f_nl)[0] if f_nl else None
    ad = (trio([(GEO_NAMES["NL"], pct(y("NL.firms.E_AI_TANY")[1])), ("EU", pct(y("EU.firms.E_AI_TANY")[1]))])
          + f'<p class="ind-lede">Firms with 10 or more employees using AI, {y("NL.firms.E_AI_TANY")[0]}'
          + (f' (NL {pct(f_nl[first_nl])} in {first_nl})' if first_nl else "")
          + (f'. People who used generative AI, {a_nl[0]}: NL {pct(a_nl[1])}, EU {pct(a_eu[1])}' if a_nl[0] else "")
          + ".</p>")

    # 3. Job postings that mention AI (Indeed), monthly
    po = {c: s.get(f"{c}.ai_postings", {}) for c in ("NL", "US", "DE", "FR")}
    lines = _home_lines([("DE", pts(po["DE"]), "muted", 1.25, 0.2),
                         ("FR", pts(po["FR"]), "muted", 1.25, 0.2),
                         ("US", pts(po["US"]), "ink", 1.75, 0.2),
                         ("NL", pts(po["NL"]), "accent", 2.25, 0.2)])
    for ln in lines:
        if ln["cls"] == "muted":
            ln["op"] = .6
    vals = [v for ln in lines for _, v in ln["pts"]]
    po_chart = (line_panel(lines, 2019, 2026.9, 0, max(vals) * 1.1, esc=e, width=W, height=H,
                           mr=30, xstep=2, ylab="Share of job postings that mention AI") if vals else "")
    p_nl, p_us, p_de = last(po["NL"]), last(po["US"]), last(po["DE"])
    post = (trio([(GEO_NAMES["NL"], pct(p_nl[1], 1)), ("Germany", pct(p_de[1], 1)), ("US", pct(p_us[1], 1))])
            + f'<p class="ind-lede">Share of job postings on Indeed that mention AI or generative AI, '
              f'{period_label(p_nl[0])}. No EU-wide series; Germany and France shown in grey.</p>')

    def card(href, kicker, question, result, chart, source, more):
        return (f'<a class="ind-card" href="{root}/indicators/{href}"><span class="ind-kicker">{e(kicker)}</span>'
                f'<h3>{e(question)}</h3>{result}{chart}<p class="ind-src">{source}</p>'
                f'<span class="ind-more">Open {e(more)}</span></a>')

    cards = (
        card("canaries/", "Jobs", "Are young workers in AI-exposed jobs losing ground?", can, can_chart,
             "Sources: Stanford Digital Economy Lab (US), Eurostat Labour Force Survey (NL, EU).",
             "Canaries in the Coal Mine")
        + card("adoption/#firms", "Adoption", "How many firms use AI?", ad, ad_chart,
               "Source: Eurostat surveys of enterprises and households.", "Adoption Monitor")
        + card("adoption/#postings", "Hiring", "How many job ads mention AI?", post, po_chart,
               "Source: Indeed Hiring Lab, monthly.", "Adoption Monitor"))
    return (f"<style>{CSS}{HOME_CSS}</style>"
            f'<div class="home-ind">{cards}</div>')


# ------------------------------------------------------------- downloads ---
# Built with the site into /data/indicators/ (like the other build outputs,
# never into the repo). Stanford's own US canary series are left out: their
# licence is Stanford's to give, so the files point to Stanford's downloads.

SERIES_SOURCES = [
    ("gdp_growth", "Real GDP growth on a year earlier, %", "Eurostat namq_10_gdp; US: BEA via FRED GDPC1"),
    ("lp_growth", "Labour productivity growth per hour, %", "Eurostat nama_10_lp_ulc; US: BLS via FRED OPHNFB"),
    ("tfp_growth", "Total factor productivity growth, %", "European Commission AMECO (ZVGDF)"),
    ("capital_share", "Capital share of income (100 minus adjusted wage share), % of GDP", "European Commission AMECO (ALCD0)"),
    ("real_rate", "10-year real interest rate, %", "ECB IRS minus ECB SPF long-term inflation expectation; US: FRED DFII10"),
    ("ict_equipment_share", "ICT equipment share of equipment stock, %", "Eurostat nama_10_nfa_st; US: BEA Fixed Assets"),
    ("software_share_ip", "Software share of software + R&D stock, %", "Eurostat nama_10_nfa_st; US: BEA Fixed Assets"),
    ("swrd_share_nonres", "Software + R&D share of nonresidential stock, %", "Eurostat nama_10_nfa_st; US: BEA Fixed Assets"),
    ("electricity", "Net electricity production (monthly, GWh; US: million kWh)", "Eurostat nrg_cb_pem; US: EIA Monthly Energy Review"),
    ("energy", "Primary energy (yearly ktoe; US: monthly trillion Btu)", "Eurostat nrg_bal_s; US: EIA Monthly Energy Review"),
    ("lfs.", "Employees by ISCO-08 major group and age, thousands", "Eurostat lfsq_eegais"),
    ("occ.", "Employed labour force by occupation, all ages, thousands", "CBS StatLine 86320NED"),
    ("jobs.", "Employee jobs by industry and age, thousands, not seasonally adjusted", "CBS StatLine 83451NED"),
    ("genai.", "Individuals using generative AI, % of 16-74 year olds (indicator.group)", "Eurostat isoc_ai_iaiu"),
    ("firms.", "Enterprises (10+ employees) using AI, %", "Eurostat isoc_eb_ai"),
    ("ai_postings", "Share of job postings mentioning AI, % (monthly mean of daily share)", "Indeed Hiring Lab AI tracker (CC BY 4.0)"),
    ("genai_any_use", "Generative AI use, % of adults (quoted)", "Bick, Blandin and Deming via Stanford DEL Adoption Monitor"),
    ("surplus_", "GDP-B consumer surplus figures (quoted)", "Stanford DEL GDP-B Surplus Observer"),
]
DOWNLOAD_FILES = [
    ("indicators_series.csv", "Indicator series", "every observation for NL, the EU, the US and other European countries, one row per series and period"),
    ("indicators_series.json", "Indicator series", "the same, grouped by series, with description and source"),
    ("indicators_evidence.csv", "Transformation test", "category, percentile and expected range per indicator, region and period"),
    ("indicators_exposure.csv", "AI exposure by occupation", "ILO (2025) generative AI exposure for each ISCO-08 occupation"),
]


def describe(sid):
    geo, _, measure = sid.partition(".")
    for key, what, src in SERIES_SOURCES:
        if measure == key or (key.endswith((".", "_")) and measure.startswith(key)):
            return geo, measure, what, src
    return geo, measure, "", ""


def publishable(sid):
    return not sid.startswith(("US.canary.", "US.occ."))


def write_downloads(dirpath):
    """Write the indicator files into dirpath; returns [(file, what, desc, records, bytes)]."""
    import csv
    import io
    import json
    data = load()
    if not data["series"]:
        return []
    dirpath.mkdir(parents=True, exist_ok=True)
    files = {}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["series", "geo", "measure", "period", "value", "description", "source"])
    js, n_obs = [], 0
    for sid in sorted(data["series"]):
        if not publishable(sid):
            continue
        geo, measure, what, src = describe(sid)
        obs = data["series"][sid]
        for p in ordered(obs):
            w.writerow([sid, geo, measure, p, obs[p], what, src])
            n_obs += 1
        js.append({"series": sid, "geo": geo, "measure": measure, "description": what, "source": src,
                   "observations": [{"period": p, "value": obs[p]} for p in ordered(obs)]})
    files["indicators_series.csv"] = (buf.getvalue(), n_obs)
    files["indicators_series.json"] = (json.dumps({
        "about": "AI economic indicators for the Netherlands, the EU and the US, after the Stanford "
                 "Digital Economy Lab's AI Economic Indicators. https://aifaultline.com/indicators/",
        "us_canaries": "Stanford's US canary series are not included; download them from "
                       "https://digitaleconomy.stanford.edu/project/indicators/canaries/",
        "series": js}, ensure_ascii=False), len(js))
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = ["indicator", "name", "geo", "period", "value", "p20", "p50", "p80", "p95",
            "percentile", "category", "ar_lags", "fit_sample"]
    w.writerow(cols)
    ev = sorted(data["evidence"], key=lambda r: (r["indicator"], r["geo"], t_of(r["period"])))
    for r in ev:
        w.writerow([r["indicator"], evidence.BY_ID[r["indicator"]]["name"], r["geo"], r["period"],
                    r["value"], r["p20"], r["p50"], r["p80"], r["p95"], r["pct"], r["category"],
                    r.get("ar"), r.get("fit")])
    files["indicators_evidence.csv"] = (buf.getvalue(), len(ev))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["isco08", "title", "exposure_score", "tasks", "exposure_gradient", "source"])
    for r in data["exposure"]:
        w.writerow([r["isco"], r["title"], r["score"], r["tasks"], r.get("gradient") or "",
                    r.get("source", "")])
    files["indicators_exposure.csv"] = (buf.getvalue(), len(data["exposure"]))
    out = []
    for f, what, desc in DOWNLOAD_FILES:
        text, n = files[f]
        (dirpath / f).write_text(text, encoding="utf-8")
        out.append((f, what, desc, n, len(text.encode("utf-8"))))
    return out


def build(page, out, esc):
    """Write /indicators/ and its four dashboards; nothing when the stores
    are empty (e.g. an offline build without the indicators run)."""
    data = load()
    if not data["series"]:
        print("indicators: no data in the store, page skipped")
        return False
    site = Site(data, page, out, esc)
    canaries = site.page_canaries()
    counts = site.page_transformation()
    adoption = site.page_adoption()
    surplus = site.page_surplus()
    site.page_overview(canaries, counts, adoption, surplus)
    return True
