#!/usr/bin/env python3
"""Single source of truth for the living paper's numbers.

Reads research/paper/evidence_table.csv (the coded study database) and the
landscape data in research/paper/data/, and keeps research/paper/paper.qmd and
research/paper/figures/ in sync with them.

Usage:
  python3 research/scripts/paper_stats.py               # print stats JSON
  python3 research/scripts/paper_stats.py --write       # regenerate marker
                                                        #   regions + figures
  python3 research/scripts/paper_stats.py --check       # exit 1 if --write
                                                        #   would change files
  python3 research/scripts/paper_stats.py --check-refs  # exit 1 if a cited
                                                        #   @key is missing
                                                        #   from references.bib

Stdlib only. The marker regions in paper.qmd
(<!-- stats/table1/table2/landscape:begin/end -->) and every file in figures/
are owned by this script — never edit them by hand.
"""
import argparse
import csv
import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PAPER_DIR = ROOT / "research" / "paper"
CSV_PATH = PAPER_DIR / "evidence_table.csv"
QMD_PATH = PAPER_DIR / "paper.qmd"
BIB_PATH = PAPER_DIR / "references.bib"
FIG_DIR = PAPER_DIR / "figures"
DATA_DIR = PAPER_DIR / "data"

STRAND_ORDER = ["micro-experimental", "micro-observational", "macro-projection",
                "macro-observational", "theory-foundational", "review"]

# Forecast bands from the ~33-forecast collection in Cunningham (2025),
# cited in Section V — not derivable from the evidence table itself.
ECONOMIST_BAND = (0.1, 1.5)   # pct/yr, professional economists
INSIDER_BAND = (3.0, 30.0)    # pct/yr, AI-industry insiders

# fixed light-friendly palette (SVGs are standalone files, no site CSS)
INK, MUTED, GRID = "#333333", "#777777", "#dddddd"
BLUE, BLUE_LT = "#2a78d6", "#a8c8ec"
RED_LT = "#f0b9b9"


def load_rows():
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def fnum(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def pctl(sorted_vals, p):
    """Linear-interpolation percentile (numpy default), p in [0,1]."""
    n = len(sorted_vals)
    idx = p * (n - 1)
    lo = int(idx)
    hi = min(lo + 1, n - 1)
    return sorted_vals[lo] + (idx - lo) * (sorted_vals[hi] - sorted_vals[lo])


def compute_stats(rows):
    by_strand = {s: 0 for s in STRAND_ORDER}
    for r in rows:
        by_strand[r["strand"]] = by_strand.get(r["strand"], 0) + 1
    micro_vals = sorted(v for r in rows if (v := fnum(r["effect_pct"])) is not None)
    macro = [r for r in rows if fnum(r["macro_pp_low"]) is not None]
    macro_lo = min(fnum(r["macro_pp_low"]) for r in macro) if macro else None
    macro_hi = max(fnum(r["macro_pp_high"]) or fnum(r["macro_pp_low"]) for r in macro) if macro else None
    prov = {"retrieved": 0, "author-supplied": 0, "verified": 0}
    for r in rows:
        src = r["source"]
        prov["verified" if src.startswith("verified") else src] += 1
    return {
        "n_studies": len(rows),
        "by_strand": by_strand,
        "micro": {
            "n": len(micro_vals),
            "median": round(statistics.median(micro_vals), 2) if micro_vals else None,
            "mean": round(statistics.mean(micro_vals), 2) if micro_vals else None,
            "iqr": [round(pctl(micro_vals, .25), 2), round(pctl(micro_vals, .75), 2)] if micro_vals else None,
            "min": micro_vals[0] if micro_vals else None,
            "max": micro_vals[-1] if micro_vals else None,
            "n_positive": sum(1 for v in micro_vals if v > 0),
        },
        "macro": {
            "n_quantified": len(macro),
            "pp_low": macro_lo,
            "pp_high": macro_hi,
            "ratio": round(macro_hi / macro_lo, 1) if macro else None,
        },
        "provenance": prov,
    }


# --------------------------------------------------------------- regions ---

def stats_block(st):
    m, mc, pv = st["micro"], st["macro"], st["provenance"]
    strands = " · ".join(f"{st['by_strand'][s]} {s}" for s in STRAND_ORDER
                         if st["by_strand"].get(s))
    return f"""*Key numbers, generated from evidence_table.csv:*

|  |  |
|---|---|
| Corpus | {st['n_studies']} studies ({pv['retrieved']} retrieved + {st['n_studies'] - pv['retrieved']} landmark supplements) |
| Strands | {strands} |
| Micro quantified effects | n = {m['n']}, median +{m['median']:g}%, mean +{m['mean']:g}%, IQR {m['iqr'][0]:g}–{m['iqr'][1]:g}%, range +{m['min']:g}% to +{m['max']:g}%, {m['n_positive']}/{m['n']} positive |
| Macro projections (annual pp) | {mc['pp_low']:g} to {mc['pp_high']:g} across {mc['n_quantified']} quantified sources — a ratio above {int(mc['ratio'])}:1 |
| Provenance | {pv['retrieved']} retrieved · {pv['verified']} verified · {pv['author-supplied']} author-supplied |"""


def md_escape(s):
    return (s or "").replace("|", "\\|").replace("\n", " ").strip()


def study_table(rows, strand, caption, label):
    sel = sorted((r for r in rows if r["strand"] == strand),
                 key=lambda r: (int(r["year"]), r["study_id"]))
    lines = ["| Study | Design | Setting / outcome | Headline effect |",
             "|---|---|---|---|"]
    for r in sel:
        setting = md_escape(r["setting"])
        outcome = md_escape(r["outcome"])
        effect = md_escape(r["effect_summary"]) or "not reported"
        lines.append(f"| {md_escape(r['authors_short'])} ({r['year']}) "
                     f"| {md_escape(r['design'])} "
                     f"| {setting}; {outcome} "
                     f"| {effect} |")
    lines.append("")
    lines.append(f": {caption} {{#{label}}}")
    return "\n".join(lines)


def landscape_block():
    with open(DATA_DIR / "top_cited.csv", newline="", encoding="utf-8") as f:
        top = list(csv.DictReader(f))[:10]
    with open(DATA_DIR / "gallery_authors.csv", newline="", encoding="utf-8") as f:
        gallery = list(csv.DictReader(f))
    lines = ["| Work | Year | Citations | Venue |",
             "|---|---|---|---|"]
    for r in top:
        title = md_escape(r["title"])
        if len(title) > 90:
            title = title[:87] + "…"
        year = str(int(float(r["year"]))) if r["year"] else ""
        cited = f"{int(float(r['cited'])):,}" if r["cited"] else ""
        lines.append(f"| {title} | {year} | {cited} | {md_escape(r['venue'])} |")
    lines.append("")
    lines.append(": The ten most-cited works in the broader 884-paper "
                 "landscape collection. {#tbl-topcited}")
    names = ", ".join(f"{g['author']} ({g['works_in_corpus']})"
                      for g in sorted(gallery, key=lambda g: -int(g["works_in_corpus"])))
    lines.append("")
    lines.append("Notable contributing authors in the landscape collection, "
                 f"with works in the collection: {names}.")
    return "\n".join(lines)


def replace_region(text, name, content):
    begin, end = f"<!-- {name}:begin -->", f"<!-- {name}:end -->"
    if begin not in text or end not in text:
        sys.exit(f"paper.qmd is missing the {name} marker region")
    pre, rest = text.split(begin, 1)
    _, post = rest.split(end, 1)
    return f"{pre}{begin}\n{content}\n{end}{post}"


# --------------------------------------------------------------- figures ---

SVG_STYLE = (f'<style>text{{font-family:system-ui,-apple-system,sans-serif;'
             f'fill:{INK}}}.tick{{font-size:11px;fill:{MUTED}}}'
             f'.lbl{{font-size:12px}}.cap{{font-size:11px;fill:{MUTED}}}'
             f'.grid{{stroke:{GRID};stroke-width:1}}'
             f'.axis{{stroke:{MUTED};stroke-width:1}}</style>')


def svg(w, h, body, label):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{label}">{SVG_STYLE}'
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>{body}</svg>\n')


def fig_micro(rows):
    """Strip plot of quantified micro effects, sorted ascending."""
    pts = sorted(((fnum(r["effect_pct"]), r) for r in rows
                  if fnum(r["effect_pct"]) is not None), key=lambda t: t[0])
    vals = [v for v, _ in pts]
    med = statistics.median(vals)
    w, row_h, pad_l, pad_r, pad_t, pad_b = 720, 24, 210, 50, 16, 34
    h = pad_t + pad_b + row_h * len(pts)
    vmax = max(vals) * 1.06

    def X(v):
        return pad_l + (w - pad_l - pad_r) * (v / vmax)

    parts = []
    for gv in (0, 20, 40, 60, 80):
        gx = X(gv)
        parts.append(f'<line x1="{gx:.1f}" y1="{pad_t}" x2="{gx:.1f}" '
                     f'y2="{h - pad_b}" class="grid"/>'
                     f'<text x="{gx:.1f}" y="{h - pad_b + 14}" class="tick" '
                     f'text-anchor="middle">{gv}%</text>')
    mx = X(med)
    parts.append(f'<line x1="{mx:.1f}" y1="{pad_t}" x2="{mx:.1f}" '
                 f'y2="{h - pad_b}" stroke="{INK}" stroke-width="1" '
                 f'stroke-dasharray="4 3"/>'
                 f'<text x="{mx + 4:.1f}" y="{pad_t + 10}" class="cap">'
                 f'median {med:.0f}%</text>')
    for i, (v, r) in enumerate(pts):
        cy = pad_t + row_h * (i + 0.5)
        fill = BLUE if r["strand"] == "micro-experimental" else BLUE_LT
        parts.append(f'<text x="{pad_l - 8}" y="{cy:.1f}" class="lbl" '
                     f'text-anchor="end" dy="0.32em">'
                     f'{v_esc(r["authors_short"])} ({r["year"]})</text>'
                     f'<line x1="{X(0):.1f}" y1="{cy:.1f}" x2="{X(v):.1f}" '
                     f'y2="{cy:.1f}" stroke="{GRID}" stroke-width="1"/>'
                     f'<circle cx="{X(v):.1f}" cy="{cy:.1f}" r="5" '
                     f'fill="{fill}"/>'
                     f'<text x="{X(v) + 9:.1f}" y="{cy:.1f}" class="tick" '
                     f'dy="0.32em">{v:g}%</text>')
    parts.append(f'<line x1="{pad_l}" y1="{h - pad_b}" x2="{w - pad_r}" '
                 f'y2="{h - pad_b}" class="axis"/>')
    return svg(w, h, "".join(parts),
               "Quantified micro productivity effects by study")


def fig_macro(rows):
    """Economist vs insider forecast bands (log axis) with the three
    named economist projections from the evidence table."""
    import math
    named = [(r["authors_short"], fnum(r["macro_pp_low"]), fnum(r["macro_pp_high"]))
             for r in rows if fnum(r["macro_pp_low"]) is not None]
    named.sort(key=lambda t: t[1])
    w, h, pad_l, pad_r, pad_t, pad_b = 720, 60 + 28 * len(named) + 70, 190, 30, 46, 40
    lo, hi = 0.03, 40.0

    def X(v):
        return pad_l + (w - pad_l - pad_r) * (
            (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)))

    parts = []
    for name, (b0, b1), color, ty in (
            ("economists 0.1–1.5 %/yr", ECONOMIST_BAND, BLUE_LT, pad_t - 30),
            ("AI-industry insiders 3–30 %/yr", INSIDER_BAND, RED_LT, pad_t - 30)):
        parts.append(f'<rect x="{X(b0):.1f}" y="{pad_t}" '
                     f'width="{X(b1) - X(b0):.1f}" height="{h - pad_t - pad_b}" '
                     f'fill="{color}" opacity="0.45"/>'
                     f'<text x="{(X(b0) + X(b1)) / 2:.1f}" y="{ty}" class="cap" '
                     f'text-anchor="middle">{name}</text>')
    for gv in (0.05, 0.1, 0.5, 1, 5, 10, 30):
        gx = X(gv)
        parts.append(f'<line x1="{gx:.1f}" y1="{pad_t}" x2="{gx:.1f}" '
                     f'y2="{h - pad_b}" class="grid"/>'
                     f'<text x="{gx:.1f}" y="{h - pad_b + 14}" class="tick" '
                     f'text-anchor="middle">{gv:g}</text>')
    for i, (name, v0, v1) in enumerate(named):
        cy = pad_t + 24 + 28 * i
        v1 = v1 or v0
        parts.append(f'<text x="{pad_l - 8}" y="{cy:.1f}" class="lbl" '
                     f'text-anchor="end" dy="0.32em">{v_esc(name)}</text>')
        if v1 > v0:
            parts.append(f'<line x1="{X(v0):.1f}" y1="{cy:.1f}" '
                         f'x2="{X(v1):.1f}" y2="{cy:.1f}" stroke="{BLUE}" '
                         f'stroke-width="4" stroke-linecap="round"/>')
        parts.append(f'<circle cx="{X(v0):.1f}" cy="{cy:.1f}" r="5" fill="{BLUE}"/>')
        if v1 > v0:
            parts.append(f'<circle cx="{X(v1):.1f}" cy="{cy:.1f}" r="5" fill="{BLUE}"/>')
    parts.append(f'<line x1="{pad_l}" y1="{h - pad_b}" x2="{w - pad_r}" '
                 f'y2="{h - pad_b}" class="axis"/>'
                 f'<text x="{(pad_l + w - pad_r) / 2}" y="{h - 8}" class="cap" '
                 f'text-anchor="middle">projected annual growth contribution, '
                 f'%/yr (log scale)</text>')
    return svg(w, h, "".join(parts),
               "AI growth forecasts: economist band vs insider band")


def hbar_figure(items, label, value_fmt="{:g}", segments=None):
    """Horizontal bars: items = [(label, value)] or with segments
    [(label, [(seg_value, color), ...])]."""
    w, row_h, pad_l, pad_r, pad_t, pad_b = 720, 26, 260, 60, 12, 12
    h = pad_t + pad_b + row_h * len(items)
    vals = [sum(s for s, _ in v) if segments else v for _, v in items]
    peak = max(vals) if vals else 1

    def W(v):
        return (w - pad_l - pad_r) * (v / peak)

    parts = []
    for i, (lab, v) in enumerate(items):
        cy = pad_t + row_h * i + row_h / 2
        y0 = pad_t + row_h * i + 4
        bar_h = row_h - 8
        parts.append(f'<text x="{pad_l - 8}" y="{cy:.1f}" class="lbl" '
                     f'text-anchor="end" dy="0.32em">{v_esc(lab)}</text>')
        if segments:
            x = pad_l
            total = sum(s for s, _ in v)
            for s, color in v:
                bw = W(s)
                parts.append(f'<rect x="{x:.1f}" y="{y0}" width="{bw:.1f}" '
                             f'height="{bar_h}" fill="{color}"/>')
                x += bw
            val_txt = value_fmt.format(total)
            parts.append(f'<text x="{x + 8:.1f}" y="{cy:.1f}" class="tick" '
                         f'dy="0.32em">{val_txt}</text>')
        else:
            parts.append(f'<rect x="{pad_l}" y="{y0}" width="{W(v):.1f}" '
                         f'height="{bar_h}" fill="{BLUE}"/>'
                         f'<text x="{pad_l + W(v) + 8:.1f}" y="{cy:.1f}" '
                         f'class="tick" dy="0.32em">{value_fmt.format(v)}</text>')
    return svg(w, h, "".join(parts), label)


def v_esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def fig_corpus(st):
    items = [(s, st["by_strand"][s]) for s in STRAND_ORDER if st["by_strand"].get(s)]
    return hbar_figure(items, "Corpus composition by research strand")


def fig_landscape_themes():
    with open(DATA_DIR / "theme_summary.csv", newline="", encoding="utf-8") as f:
        themes = [r for r in csv.DictReader(f) if r.get("theme")]
    themes.sort(key=lambda r: -int(r["n"]))
    items = [(r["theme"], [(int(r["published"]), BLUE), (int(r["arxiv"]), BLUE_LT)])
             for r in themes]
    body = hbar_figure(items, "Landscape theme composition", segments=True)
    legend = (f'<g><rect x="262" y="2" width="10" height="10" fill="{BLUE}"/>'
              f'<text x="276" y="11" class="tick">published</text>'
              f'<rect x="342" y="2" width="10" height="10" fill="{BLUE_LT}"/>'
              f'<text x="356" y="11" class="tick">arXiv preprints</text></g></svg>\n')
    return body.replace("</svg>\n", legend)


def fig_landscape_shift():
    with open(DATA_DIR / "growth.csv", newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("theme")]
    rows.sort(key=lambda r: float(r["delta"]))
    w, row_h, pad_l, pad_r, pad_t, pad_b = 720, 26, 260, 60, 16, 30
    h = pad_t + pad_b + row_h * len(rows)
    peak = max(abs(float(r["delta"])) for r in rows)
    mid = pad_l + (w - pad_l - pad_r) / 2

    def W(v):
        return (w - pad_l - pad_r) / 2 * (abs(v) / peak)

    parts = [f'<line x1="{mid:.1f}" y1="{pad_t}" x2="{mid:.1f}" '
             f'y2="{h - pad_b}" class="axis"/>']
    for i, r in enumerate(rows):
        d = float(r["delta"]) * 100  # share points
        cy = pad_t + row_h * i + row_h / 2
        y0 = pad_t + row_h * i + 4
        bw = W(float(r["delta"]))
        x0 = mid - bw if d < 0 else mid
        color = BLUE_LT if d < 0 else BLUE
        # value label on the empty side of the axis so it never collides
        # with the row label or the bar
        tx = mid + 8 if d < 0 else mid - 8
        anchor = "start" if d < 0 else "end"
        parts.append(f'<text x="{pad_l - 8}" y="{cy:.1f}" class="lbl" '
                     f'text-anchor="end" dy="0.32em">{v_esc(r["theme"])}</text>'
                     f'<rect x="{x0:.1f}" y="{y0}" width="{bw:.1f}" '
                     f'height="{row_h - 8}" fill="{color}"/>'
                     f'<text x="{tx:.1f}" y="{cy:.1f}" class="tick" '
                     f'text-anchor="{anchor}" dy="0.32em">{d:+.1f}pp</text>')
    parts.append(f'<text x="{mid:.1f}" y="{h - 8}" class="cap" '
                 f'text-anchor="middle">change in share of new papers, '
                 f'pre- vs post-ChatGPT (percentage points)</text>')
    return svg(w, h, "".join(parts), "Post-ChatGPT shift in landscape themes")


# ----------------------------------------------------------------- modes ---

def render_all(rows, st):
    """Return {path: content} for everything this script owns."""
    qmd = QMD_PATH.read_text(encoding="utf-8")
    qmd = replace_region(qmd, "stats", stats_block(st))
    qmd = replace_region(qmd, "table1", study_table(
        rows, "micro-experimental",
        "Micro evidence: field experiments and quasi-experiments on "
        "generative-AI productivity effects.", "tbl-micro"))
    qmd = replace_region(qmd, "table2", study_table(
        rows, "macro-projection",
        "Macro assessments: model-based projections of AI's aggregate "
        "productivity/GDP effect.", "tbl-macro"))
    qmd = replace_region(qmd, "landscape", landscape_block())
    return {
        QMD_PATH: qmd,
        FIG_DIR / "fig1-micro-gains.svg": fig_micro(rows),
        FIG_DIR / "fig2-macro-projections.svg": fig_macro(rows),
        FIG_DIR / "fig3-corpus.svg": fig_corpus(st),
        FIG_DIR / "fig4-landscape-themes.svg": fig_landscape_themes(),
        FIG_DIR / "fig5-landscape-shift.svg": fig_landscape_shift(),
    }


def check_refs():
    qmd = QMD_PATH.read_text(encoding="utf-8")
    bib = BIB_PATH.read_text(encoding="utf-8")
    bib_keys = set(re.findall(r"^@\w+\{([^,\s]+),", bib, re.M))
    cited = set(re.findall(r"@([a-z][a-z0-9_-]*[a-z0-9])", qmd))
    # strip false positives (emails, fig/tbl cross-refs)
    cited = {c for c in cited if not c.startswith(("fig-", "tbl-", "sec-"))}
    missing = sorted(cited - bib_keys)
    unused = sorted(bib_keys - cited)
    if missing:
        print(f"MISSING from references.bib: {missing}", file=sys.stderr)
        return 1
    if unused:
        print(f"note: bib entries never cited (ok if intentional): {unused}")
    print(f"check-refs OK: {len(cited)} cited keys all present in references.bib")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true",
                    help="regenerate paper.qmd marker regions and figures/")
    ap.add_argument("--check", action="store_true",
                    help="exit 1 if --write would change any file")
    ap.add_argument("--check-refs", action="store_true",
                    help="exit 1 if a cited @key is missing from references.bib")
    args = ap.parse_args()

    if args.check_refs:
        sys.exit(check_refs())

    rows = load_rows()
    st = compute_stats(rows)

    if args.write or args.check:
        FIG_DIR.mkdir(exist_ok=True)
        drift = []
        for path, content in render_all(rows, st).items():
            current = path.read_text(encoding="utf-8") if path.exists() else None
            if current != content:
                drift.append(path.relative_to(ROOT))
                if args.write:
                    path.write_text(content, encoding="utf-8")
        if args.check:
            if drift:
                print("DRIFT — these files differ from what --write would "
                      f"produce: {[str(p) for p in drift]}", file=sys.stderr)
                sys.exit(1)
            print("check OK: paper.qmd regions and figures match the data")
        else:
            print(f"wrote {len(drift)} changed file(s)" if drift
                  else "all files already up to date")
    else:
        print(json.dumps(st, indent=1))


if __name__ == "__main__":
    main()
