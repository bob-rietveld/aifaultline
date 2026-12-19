#!/usr/bin/env python3
"""Merge AI-written cluster labels into network/data/cluster_labels.jsonl.

Input files contain JSON: a list of
  {"cluster": <today's cluster id, from graph_stats.py --pending-labels>,
   "label": "<the research topic the members share, 1-5 words>",
   "evidence": ["<title of a paper two members wrote together>", ...]}

A label names what the group writes about, never who they are or how they
rank: it must be plain text of at most LABEL_MAX_CHARS characters and
LABEL_MAX_WORDS words, must not contain a member's surname or
characterization language, and must cite at least MIN_EVIDENCE of the
cluster's own joint papers (titles exactly as --pending-labels emits them).

The cluster id is resolved here to its member list, so the stored record
outlives renumbering: graph_stats.match_labels() names a later cluster from
the record whose members overlap it best. The store is append-only; a new
record for the same group simply wins.

Usage: python3 network/scripts/merge_cluster_labels.py labels.json [...]
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "network" / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)
import graph_stats  # noqa: E402

LABEL_MAX_CHARS = 40
LABEL_MAX_WORDS = 5
MIN_EVIDENCE = 2
LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 ,&'’\-]*$")
DENY_TERMS = [
    "leading", "top", "elite", "best", "influential", "prominent", "renowned",
    "star", "famous", "notable", "important", "key", "core", "camp", "school",
    "optimists", "pessimists", "doomers", "boosters", "skeptics", "sceptics",
    "hype", "alarmist",
]
DENY_RE = re.compile(r"\b(" + "|".join(DENY_TERMS) + r")\b", re.IGNORECASE)


def validate(rec, clusters, mem, joint, nodes):
    errs = []
    cid = rec.get("cluster")
    if cid not in clusters:
        return [f"unknown cluster {cid!r}"]
    label = (rec.get("label") or "").strip()
    if not label or len(label) > LABEL_MAX_CHARS or len(label.split()) > LABEL_MAX_WORDS:
        errs.append(f"label must be 1-{LABEL_MAX_WORDS} words, <= {LABEL_MAX_CHARS} chars")
    elif not LABEL_RE.match(label):
        errs.append("label must be plain text (letters, digits, spaces, , & ' -)")
    if DENY_RE.search(label):
        errs.append(f"characterization term in label: {DENY_RE.search(label).group(0)!r}")
    surnames = {nodes[v]["name"].split()[-1].lower() for v in mem[cid]}
    hit = [w for w in re.findall(r"[\w’']+", label.lower()) if w in surnames]
    if hit:
        errs.append(f"label names a member ({hit[0]}); name the topic instead")
    ev = rec.get("evidence") or []
    bad = [t for t in ev if t not in joint[cid]]
    if bad:
        errs.append(f"evidence not among the cluster's joint papers: {bad[0]!r}")
    if len(set(ev)) < min(MIN_EVIDENCE, len(joint[cid])):
        errs.append(f"cite at least {MIN_EVIDENCE} joint papers")
    return errs


def main(paths):
    g = datastore.read_json(graph_stats.GRAPH)
    per, ns = graph_stats.compute(g["nodes"], g["links"])
    nodes = {n["id"]: n for n in g["nodes"]}
    mem = graph_stats.members(per)
    clusters = {c["id"]: c for c in ns["clusters"]}
    joint = {cid: graph_stats.joint_papers(mem[cid], g["links"]) for cid in clusters}
    today = date.today().isoformat()
    out, rejected = [], 0
    for path in paths:
        for rec in json.loads(Path(path).read_text()):
            errs = validate(rec, clusters, mem, joint, nodes)
            if errs:
                rejected += 1
                print(f"REJECT cluster {rec.get('cluster')}: " + "; ".join(errs), file=sys.stderr)
                continue
            cid = rec["cluster"]
            ids = sorted(mem[cid], key=lambda v: per[v]["pr_rank"])
            out.append({
                "anchor": ids[0],
                "members": ids,
                "label": rec["label"].strip(),
                "evidence": [{"title": t, "url": joint[cid][t]} for t in dict.fromkeys(rec["evidence"])],
                "graph": g.get("generated"),
                "written": today,
                "by": "claude",
            })
    if out:
        datastore.append_jsonl(graph_stats.LABELS, out)
    print(f"merged {len(out)} cluster label(s), rejected {rejected}")
    sys.exit(1 if rejected else 0)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
