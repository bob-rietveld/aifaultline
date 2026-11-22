#!/usr/bin/env python3
"""The research map on each question page (added 2026-11-22 at Bob's request:
"publish the umap charts to help navigation").

convex/paperMap.ts lays out each debate question's published papers with UMAP
on their embeddings and groups them with k-means, into the derived document
`research/data/paper_map.json` (rewritten after every sync). This script names
the groups: the session reads each unnamed group's titles and writes a short
topic name, merged with validation into `research/data/paper_map_labels.jsonl`
(append-only). A name is stored with the group's members, so it follows the
group when a later run renumbers or slightly changes it (matched by member
overlap >= LABEL_MATCH, like the network's cluster labels).

  python3 research/scripts/paper_map.py --pending-labels   # unnamed groups (JSON)
  # -> [{question, group, label, evidence: [>= 2 member titles]}], then:
  python3 research/scripts/paper_map.py --merge <labels.json>
  python3 research/scripts/paper_map.py --ls                # groups and names per question

A name says what the papers are about (a topic in 1-5 plain words), never
which side they take or who wrote them.
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402

MAP_DOC = ROOT / "research" / "data" / "paper_map.json"
LABELS = ROOT / "research" / "data" / "paper_map_labels.jsonl"
PAPERS = ROOT / "research" / "data" / "papers.jsonl"
LABEL_MATCH = 0.5
LABEL_MAX_WORDS = 5
LABEL_MAX_CHARS = 40
MIN_EVIDENCE = 2
LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 ,&'’\-]*$")
# a topic, not a verdict or a ranking
DENY = {"best", "leading", "top", "key", "important", "landmark", "optimists", "pessimists",
        "doomers", "hype", "skeptics", "sceptics", "believers", "for", "against", "pro", "anti"}


def load():
    """question -> [{key, x, y, group}] from the latest map ({} when none)."""
    try:
        text = datastore.read_text(MAP_DOC)
    except Exception:  # noqa: BLE001  (no map yet: the site leaves it out)
        return {}
    if not text:
        return {}
    return (json.loads(text) or {}).get("questions") or {}


def members(points):
    out = {}
    for p in points:
        out.setdefault(p["group"], set()).add(p["key"])
    return out


def load_labels():
    return datastore.read_jsonl(LABELS)


def match(question, points, rows=None):
    """group -> label for one question: each group takes the stored label whose
    members overlap it best (Jaccard >= LABEL_MATCH), larger groups first,
    latest row winning ties."""
    rows = [r for r in (load_labels() if rows is None else rows) if r.get("question") == question]
    mem = members(points)
    used, out = set(), {}
    for g in sorted(mem, key=lambda g: (-len(mem[g]), g)):
        cur, best, bj = mem[g], None, 0.0
        for i, r in enumerate(rows):
            if i in used:
                continue
            old = set(r.get("members") or [])
            j = len(cur & old) / len(cur | old) if cur | old else 0.0
            if j >= LABEL_MATCH and j >= bj:
                best, bj = i, j
        if best is not None:
            used.add(best)
            out[g] = rows[best]["label"]
    return out


def titles():
    return {p["key"]: p.get("title") or p["key"] for p in datastore.read_jsonl(PAPERS)}


def pending():
    maps, t = load(), titles()
    out = []
    for q, pts in maps.items():
        named = match(q, pts)
        for g, keys in sorted(members(pts).items()):
            if g in named:
                continue
            out.append({"question": q, "group": g, "size": len(keys),
                        "titles": sorted(t.get(k, k) for k in keys)})
    print(json.dumps({
        "instructions": ("Name each group by the topic its papers share, in 1-5 plain words a "
                         "newcomer understands (e.g. 'Coding assistants at work', 'Exposure of "
                         "occupations'). Never a side, a verdict or a ranking. Return "
                         "[{question, group, label, evidence: [>= 2 titles copied from the group]}]."),
        "groups": out,
    }, ensure_ascii=False, indent=1))


def validate(rec, maps, t):
    q, g, label = rec.get("question"), rec.get("group"), rec.get("label")
    w = f"{q}/{g}"
    pts = maps.get(q)
    if not pts:
        return [f"{w}: no map for question {q!r}"]
    mem = members(pts)
    if g not in mem:
        return [f"{w}: no such group (have {sorted(mem)})"]
    errs = []
    extra = set(rec) - {"question", "group", "label", "evidence"}
    if extra:
        errs.append(f"{w}: unknown fields {sorted(extra)}")
    if not isinstance(label, str) or not LABEL_RE.match(label) or len(label) > LABEL_MAX_CHARS \
            or len(label.split()) > LABEL_MAX_WORDS:
        errs.append(f"{w}: label must be plain text, at most {LABEL_MAX_WORDS} words / {LABEL_MAX_CHARS} chars")
    elif {x.lower().strip(",") for x in label.split()} & DENY:
        errs.append(f"{w}: label names a side or a ranking ({label!r})")
    own = {t.get(k, k) for k in mem[g]}
    ev = rec.get("evidence") or []
    if len({e for e in ev if e in own}) < MIN_EVIDENCE or any(e not in own for e in ev):
        errs.append(f"{w}: evidence must be >= {MIN_EVIDENCE} titles of the group's own papers")
    return errs


def merge(paths):
    recs = []
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        recs += data if isinstance(data, list) else [data]
    maps, t = load(), titles()
    errs = [e for r in recs for e in validate(r, maps, t)]
    ids = [(r.get("question"), r.get("group")) for r in recs]
    errs += [f"{q}/{g}: twice in batch" for q, g in {i for i in ids if ids.count(i) > 1}]
    if errs:
        sys.exit("paper_map: rejected, nothing written:\n  " + "\n  ".join(errs))
    today = date.today().isoformat()
    rows = [{"question": r["question"], "label": r["label"],
             "members": sorted(members(maps[r["question"]])[r["group"]]),
             "evidence": r["evidence"], "written": today, "ai_generated": True} for r in recs]
    datastore.append_jsonl(LABELS, rows)
    print(f"paper_map: {len(rows)} group names appended to {LABELS.relative_to(ROOT)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pending-labels", action="store_true")
    ap.add_argument("--merge", nargs="+")
    ap.add_argument("--ls", action="store_true")
    a = ap.parse_args()
    if a.pending_labels:
        pending()
    elif a.merge:
        merge(a.merge)
    elif a.ls:
        rows = load_labels()
        for q, pts in load().items():
            named = match(q, pts, rows)
            print(f"{q}: {len(pts)} papers")
            for g, keys in sorted(members(pts).items()):
                print(f"  {g}  {len(keys):4d}  {named.get(g, '(unnamed)')}")
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
