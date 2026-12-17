"""The "Why they disagree" section of a question page (added 2026-10-31 at
Bob's request; plan in the project's why-they-disagree/plan.md).

From the question's crux note (content/data/crux_notes.jsonl, validated by
content/scripts/cruxes.py) and every published paper's coded assumptions
(research/scripts/assumptions.py: coded()), each crux is one ruled row: the
question the sides answer differently, the positions side by side, and for
each position how many of the question's published papers make that
assumption (by who read them: quote-checked by the session or read by an AI
model), where their own findings point, the middle half of their estimates
on the question's timeline, and up to three example papers with the
sentence that shows the assumption. Then what evidence would settle it.

A table below compares the documented positions of economists and computer
scientists on the map, always with its denominator.

Static HTML only, nothing folded away, the site's tokens only.
"""
import html
import math
import statistics
from collections import Counter

import viewpoints

esc = html.escape

CSS = """
.wd-crux { border-top: 1px solid var(--border); padding: 16px 0 8px; }
.wd-crux h3 { margin: 0 0 8px; }
.wd-row { display: grid; grid-template-columns: minmax(150px, 220px) minmax(0, 1fr) 170px; gap: 4px 20px;
  align-items: center; padding: 8px 0; }
.wd-row.no-est { grid-template-columns: minmax(150px, 220px) 170px; }
.wd-head { padding: 0; font-size: 12px; text-transform: uppercase; letter-spacing: .04em; color: var(--ink-2); }
.wd-side b { display: block; font-weight: 500; font-size: 14px; color: var(--ink-1); }
.wd-side span, .wd-find span, .wd-none { font-size: 12px; color: var(--ink-2); }
.wd-strip { position: relative; height: 24px; }
.wd-strip::before { content: ""; position: absolute; left: 0; right: 0; top: 12px; border-top: 1px solid var(--grid); }
.wd-strip .band { position: absolute; top: 5px; height: 14px; background: var(--grid); border-radius: 2px; }
.wd-strip a { position: absolute; top: 7px; width: 10px; height: 10px; margin-left: -5px; border-radius: 50%;
  background: var(--accent); border: 1px solid var(--page); }
.wd-strip a.ex { background: var(--page); border: 2px solid var(--accent); }
.wd-axis { position: relative; height: 16px; font-size: 12px; color: var(--ink-2); }
.wd-axis span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
.wd-axis span:first-child { transform: none; }
.wd-axis span:last-child { transform: translateX(-100%); }
.wd-find .stance-bar { min-width: 0; gap: 4px; }
.wd-settle { margin: 8px 0 0; font-size: 14px; }
.wd-fields { width: 100%; border-collapse: collapse; font-size: 14px; margin: 8px 0; }
.wd-fields th, .wd-fields td { text-align: left; padding: 6px 8px 6px 0; border-top: 1px solid var(--border); }
.wd-fields td { font-variant-numeric: tabular-nums; }
@media (max-width: 640px) {
  .wd-row, .wd-row.no-est { grid-template-columns: 1fr; }
  .wd-head { display: none; }
}
"""

FINDINGS = [("supports", "agree", "for"), ("mixed", "mixed", "mixed"), ("contradicts", "disagree", "against")]
FIELD_LABELS = {"economics": "Economists", "computer_science": "Computer scientists"}
STANCE_SIDE = {"agree": "agree", "lean_agree": "agree", "mixed": "mixed",
               "disagree": "disagree", "lean_disagree": "disagree"}
MIN_FIELD = 5
TOPICS = {
    "task_exposure": "Tasks at risk", "adoption_speed": "Adoption",
    "substitution": "Replacement", "capability_path": "AI capabilities",
    "reallocation": "New jobs", "bottlenecks": "Barriers",
    "method": "Evidence", "time_horizon": "Time frame", "distribution": "Who benefits",
}


class Scale:
    """The question's timeline numbers (viewpoints.TIMELINES) on one shared
    axis, so every side of every crux is drawn on the same scale."""

    def __init__(self, claim, claim_keys, records, papers_by_key):
        specs = viewpoints.CLAIM_TIMELINES.get(claim) or []
        self.spec = specs[0] if specs else None
        self.points = {}
        if not self.spec:
            return
        sp = viewpoints.TIMELINES[self.spec]
        src = "productivity" if self.spec == "growth" else claim
        for p, x, _ in viewpoints.collect(src, records, papers_by_key):
            if p["key"] in claim_keys and sp["test"](x):
                self.points.setdefault(p["key"], []).append((p, x))
        vals = [x["value"] for pts in self.points.values() for _, x in pts]
        if len(vals) < 3:
            self.spec = None
            return
        self.log = sp["log"]
        self.axis = sp["axis"]
        lo, hi = min(vals), max(vals)
        if self.log:
            self.lo = 10 ** math.floor(math.log10(max(0.01, lo)))
            self.hi = 10 ** math.ceil(math.log10(hi))
            t, self.ticks = self.lo, []
            while t <= self.hi * 1.0001:
                self.ticks.append(t)
                t *= 10
        else:
            step = viewpoints.nice_step(max(hi - lo, 1))
            self.lo = math.floor(lo / step) * step if self.spec == "pace" else 0
            self.hi = math.ceil(hi / step) * step
            self.ticks = [self.lo + i * step for i in range(int(round((self.hi - self.lo) / step)) + 1)]
            while len(self.ticks) > 6:
                self.ticks = self.ticks[::2]

    def fmt(self, v):
        return str(int(round(v))) if self.spec == "pace" else viewpoints.fmt_num(v)

    def pos(self, v):
        if self.log:
            f = lambda u: math.log10(max(self.lo, min(self.hi, u)))  # noqa: E731
        else:
            f = lambda u: u  # noqa: E731
        return 100 * (f(v) - f(self.lo)) / ((f(self.hi) - f(self.lo)) or 1)

    def axis_html(self):
        return ('<div class="wd-axis" aria-hidden="true">'
                + "".join(f'<span style="left:{self.pos(t):.1f}%">{esc(self.fmt(t))}</span>' for t in self.ticks)
                + '</div>')

    def median(self, keys):
        vals = sorted(x["value"] for k in keys for _, x in self.points.get(k, []))
        return self.fmt(statistics.median(vals)) if len(vals) >= 2 else None

    def strip(self, keys, examples, slugs, root):
        pts = [(p, x) for k in sorted(keys) for p, x in self.points.get(k, [])]
        if not pts:
            return '<div class="wd-none">No estimates</div>'
        vals = [x["value"] for _, x in pts]
        band = ""
        if len(vals) >= 3:
            q1, q3 = viewpoints.quartiles(vals)
            band = (f'<i class="band" style="left:{self.pos(q1):.1f}%;width:{max(0.8, self.pos(q3) - self.pos(q1)):.1f}%" '
                    f'title="Middle half: {esc(self.fmt(q1))} to {esc(self.fmt(q3))} {esc(self.axis)}"></i>')
        dots = []
        for p, x in sorted(pts, key=lambda t: t[1]["value"]):
            value = self.fmt(x["value"]) if self.spec == "pace" else viewpoints.fmt_value(x)
            tip = f'{viewpoints.short_name(p)}: {value}. {p.get("title") or ""}'
            cls = ' class="ex"' if p["key"] in examples else ""
            dots.append(f'<a{cls} href="{esc(viewpoints.paper_url(root, p, slugs), quote=True)}" '
                        f'style="left:{self.pos(x["value"]):.1f}%" title="{esc(tip, quote=True)}" '
                        f'aria-label="{esc(tip, quote=True)}"></a>')
        return f'<div class="wd-strip">{band}{"".join(dots)}</div>'


def findings(claim, keys, stances):
    side = {s: 0 for s, _, _ in FINDINGS}
    for k in keys:
        s = (((stances.get(k) or {}).get("stances") or {}).get(claim) or {}).get("stance")
        if s in side:
            side[s] += 1
    n = sum(side.values())
    if not n:
        return '<span>Not read yet</span>'
    bar = "".join(f'<span class="{cls}" style="flex:{side[s]}"></span>' for s, cls, _ in FINDINGS if side[s])
    text = ", ".join(f"{side[s]} {lbl}" for s, _, lbl in FINDINGS if side[s])
    return (f'<div class="stance-bar"><div class="bar" role="img" aria-label="{text}">{bar}</div></div>'
            f'<span>{text}</span>')


def side_row(claim, pos, driver, claim_keys, coded, stances, scale, slugs, root):
    vals = set(pos["values"])
    keys = {k for k in claim_keys if ((coded.get(k) or {}).get(driver) or {}).get("value") in vals}
    est = (f'<div>{scale.strip(keys, set(pos.get("examples") or []), slugs, root)}</div>'
           if scale.spec else "")
    mid = scale.median(keys) if scale.spec else None
    mid = f" · middle estimate {esc(mid)}" if mid else ""
    return (f'<div class="wd-row{"" if scale.spec else " no-est"}">'
            f'<div class="wd-side" title="{esc(pos["view"], quote=True)}"><b>{esc(pos["label"])}</b>'
            f'<span>{len(keys)} {"paper" if len(keys) == 1 else "papers"}{mid}</span></div>'
            f'{est}<div class="wd-find">{findings(claim, keys, stances)}</div></div>')


def field_table(claim, nodes, stance_latest):
    """Documented positions on this claim by field, with the denominators."""
    counts = {f: Counter() for f in FIELD_LABELS}
    total = Counter(n.get("field") for n in nodes.values())
    for (aid, cl), r in stance_latest.items():
        f = (nodes.get(aid) or {}).get("field")
        if cl == claim and f in counts and r.get("stance") in STANCE_SIDE:
            counts[f][STANCE_SIDE[r["stance"]]] += 1
    rows = []
    for f, label in FIELD_LABELS.items():
        c = counts[f]
        n = sum(c.values())
        if n < MIN_FIELD:
            cells = f'<td colspan="3">Too few to say ({n} coded)</td>'
        else:
            cells = "".join(f'<td>{c[s]} of {n}</td>' for s in ("agree", "mixed", "disagree"))
        rows.append(f'<tr><th scope="row">{label} <span class="muted">({total[f]} on the map)</span></th>'
                    f'{cells}</tr>')
    return ('<h3>Economists and computer scientists</h3>'
            '<p class="small muted">Documented positions on this claim of researchers on the '
            '<a href="../../authors/network/">co-authorship map</a>, by field (from their OpenAlex topics). '
            'Researchers without a documented position are not counted.</p>'
            '<table class="wd-fields"><thead><tr><th scope="col">Field</th><th scope="col">Agree</th>'
            '<th scope="col">It’s complicated</th><th scope="col">Disagree</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def section(claim, note, claim_keys, coded, stances, records, papers_by_key, slugs, nodes, stance_latest,
            ai_chip, root="../.."):
    """The whole section, or "" when the question has no crux note yet."""
    if not note or not note.get("cruxes"):
        return ""
    scale = Scale(claim, claim_keys, records, papers_by_key)
    head = ('<div class="wd-row wd-head' + ("" if scale.spec else " no-est") + '" aria-hidden="true">'
            '<div>Assumes</div>'
            + (f'<div>Their estimates ({esc(scale.axis)})</div>' if scale.spec else "")
            + '<div>Their findings</div></div>')
    axis = (f'<div class="wd-row"><div></div>{scale.axis_html()}<div></div></div>' if scale.spec else "")
    cruxes = []
    for c in note["cruxes"]:
        rows = "".join(side_row(claim, p, c["driver"], claim_keys, coded, stances, scale, slugs, root)
                       for p in c["positions"])
        topic = TOPICS.get(c["driver"], c["question"])
        cruxes.append(f'<div class="wd-crux" data-topic="{esc(topic)}"><h3>{esc(c["question"])}</h3>{head}{rows}{axis}'
                      f'<p class="wd-settle"><span class="muted">Would settle it:</span> {esc(c["settle"])}</p></div>')
    n = len(claim_keys)
    how = (f"Each row is one assumption and the published papers that make it (of {n} on this question). "
           + ("Dots: their estimates, hover for the paper. " if scale.spec else "")
           + "Bar: where their findings point.")
    return (f'<section id="why" class="vp-section"><h2>Why they disagree {ai_chip}</h2>'
            f'<p class="small muted">{how}</p>'
            + "".join(cruxes) + field_table(claim, nodes, stance_latest) + '</section>')
