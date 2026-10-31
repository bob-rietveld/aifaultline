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
from collections import Counter

import viewpoints

esc = html.escape

CSS = """
.wd-spread { font-size: 16px; margin: 0 0 8px; }
.wd-crux { border-top: 1px solid var(--border); padding: 16px 0; }
.wd-crux h3 { margin: 0 0 12px; }
.wd-pos { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px 24px; }
.wd-pos > div { min-width: 0; }
.wd-pos h4 { margin: 0 0 4px; font-size: 16px; font-weight: 500; }
.wd-pos p { margin: 0 0 8px; }
.wd-pos ul { list-style: none; margin: 0; padding: 0; }
.wd-pos li { margin: 0 0 8px; font-size: 14px; }
.wd-pos li q { display: block; color: var(--ink-2); font-size: 12px; }
.wd-settle { margin: 12px 0 0; font-size: 14px; }
.wd-fields { width: 100%; border-collapse: collapse; font-size: 14px; margin: 8px 0; }
.wd-fields th, .wd-fields td { text-align: left; padding: 6px 8px 6px 0; border-top: 1px solid var(--border); }
.wd-fields td { font-variant-numeric: tabular-nums; }
"""

SIDES = {"supports": "support the claim", "mixed": "mixed", "contradicts": "against"}
FIELD_LABELS = {"economics": "Economists", "computer_science": "Computer scientists"}
STANCE_SIDE = {"agree": "agree", "lean_agree": "agree", "mixed": "mixed",
               "disagree": "disagree", "lean_disagree": "disagree"}
MIN_FIELD = 5


def timeline_spec(claim):
    specs = viewpoints.CLAIM_TIMELINES.get(claim) or []
    return specs[0] if specs else None


def estimates(claim, keys, records, papers_by_key):
    """The question's timeline numbers from these papers: (n, q1, q3, axis)."""
    spec = timeline_spec(claim)
    if not spec:
        return None
    sp = viewpoints.TIMELINES[spec]
    src = "productivity" if spec == "growth" else claim
    vals = [x["value"] for p, x, _ in viewpoints.collect(src, records, papers_by_key)
            if p["key"] in keys and sp["test"](x)]
    if len(vals) < 2:
        return None
    q1, q3 = viewpoints.quartiles(vals)
    fmt = (lambda v: str(int(round(v)))) if spec == "pace" else viewpoints.fmt_num  # noqa: E731
    return len(vals), fmt(q1), fmt(q3), sp["axis"]


def position(claim, pos, driver, claim_keys, coded, stances, records, papers_by_key, slugs, root):
    vals = set(pos["values"])
    keys = {k for k in claim_keys if ((coded.get(k) or {}).get(driver) or {}).get("value") in vals}
    by = Counter(coded[k][driver]["by"] for k in keys)
    n = len(keys)
    reader = []
    if by["session"]:
        reader.append(f'{by["session"]} quote-checked')
    if by["jev"]:
        reader.append(f'{by["jev"]} read by an AI model')
    count = (f'{n} of the {len(claim_keys)} published {"paper" if len(claim_keys) == 1 else "papers"} '
             f'on this question ({", ".join(reader)})') if n else "No published papers coded this way yet"
    lines = [f'<p class="small muted">{count}</p>']
    side = Counter(((stances.get(k) or {}).get("stances") or {}).get(claim, {}).get("stance") for k in keys)
    pointed = [f'{side[s]} {label}' for s, label in SIDES.items() if side[s]]
    if pointed:
        lines.append(f'<p class="small muted">Their findings: {", ".join(pointed)}</p>')
    est = estimates(claim, keys, records, papers_by_key)
    if est:
        lines.append(f'<p class="small muted">Their estimates: {est[0]} numbers, middle half '
                     f'{esc(est[1])} to {esc(est[2])} ({esc(est[3])})</p>')
    items = []
    for k in pos.get("examples") or []:
        p = papers_by_key.get(k)
        if not p or k not in slugs:
            continue
        q = (coded.get(k) or {}).get(driver, {}).get("quote")
        items.append(f'<li><a href="{root}/research/p/{slugs[k]}/">{esc(p.get("title") or "")}</a>'
                     f'<span class="muted"> · {esc(viewpoints.short_name(p))}</span>'
                     + (f'<q>{esc(q)}</q>' if q else '') + '</li>')
    ex = f'<ul>{"".join(items)}</ul>' if items else ""
    return (f'<div><h4>{esc(pos["label"])}</h4><p>{esc(pos["view"])}</p>{"".join(lines)}{ex}</div>')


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
    cruxes = []
    for c in note["cruxes"]:
        cols = "".join(position(claim, p, c["driver"], claim_keys, coded, stances, records,
                                papers_by_key, slugs, root) for p in c["positions"])
        cruxes.append(f'<div class="wd-crux"><h3>{esc(c["question"])}</h3><div class="wd-pos">{cols}</div>'
                      f'<p class="wd-settle"><span class="muted">What would settle it:</span> '
                      f'{esc(c["settle"])}</p></div>')
    return (f'<section id="why" class="vp-section"><h2>Why they disagree {ai_chip}</h2>'
            f'<p class="wd-spread">{esc(note["spread"])}</p>'
            '<p class="small muted">Experts looking at the same developments start from different '
            'assumptions. Below are the assumptions that most separate the published papers on this '
            'question. A paper counts for a side when the sentence that states its assumption was found '
            'and checked word for word (quote-checked), or when an AI model read it and agreed with those '
            'checks often enough to be trusted; papers that state no assumption are not counted.</p>'
            + "".join(cruxes) + field_table(claim, nodes, stance_latest) + '</section>')
