#!/usr/bin/env python3
"""Build the author network stores from the paper databases.

Reads network/data/works.jsonl (OpenAlex back-catalog of the seed authors)
plus research/data/papers.jsonl (daily collection), joins signature metadata
from data/signatures.jsonl, and writes:

  network/data/authors.jsonl        one line per kept author (node store)
  network/data/coauthorships.jsonl  one line per co-author pair (edge store)

Node admission — the full author set is unreadably large, so we keep:
  - every seed author appearing in >= 1 work, and
  - every other author with >= MIN_JOINT joint works with a seed author,
capped at MAX_NODES total (extras ranked by joint-work count). Everyone
else still counts toward the "+n more co-authors" number on node cards.

Both stores are regenerated from the append-only paper stores on each run
(they are derived data, like report/). Stances live separately in
network/data/stances.jsonl and are never touched here.

Usage:
  python3 network/scripts/build_network.py                   # rebuild stores
  python3 network/scripts/build_network.py --pending-stances # authors needing
      stance classification, with their abstracts as evidence (JSON)
"""
import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WORKS = ROOT / "network" / "data" / "works.jsonl"
PAPERS = ROOT / "research" / "data" / "papers.jsonl"
SIGNATURES = ROOT / "data" / "signatures.jsonl"
SEEDS = ROOT / "research" / "seeds.json"
AUTHORS_OUT = ROOT / "network" / "data" / "authors.jsonl"
EDGES_OUT = ROOT / "network" / "data" / "coauthorships.jsonl"
STANCES = ROOT / "network" / "data" / "stances.jsonl"
# Jev's check of each coded stance's cited evidence (convex/jevCoding.ts)
STANCE_CHECKS = ROOT / "network" / "data" / "jev_stance_checks.jsonl"
WEAK_EVIDENCE = 0.5  # Jev "documented" below this sends a stance back for better evidence
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)

MIN_JOINT = 2      # non-seed authors need this many joint works with a seed
MAX_NODES = 400
MAX_EDGE_PAPERS = 8

# The fixed debate claims (see network/PLAN.md). Frozen taxonomy — extend
# only by appending, never rewording, so stance records stay comparable.
CLAIMS = {
    "productivity": "AI will substantially boost productivity and economic growth",
    "jobs": "AI will displace more jobs than it creates",
    "inequality": "AI is likely to increase inequality unless policy intervenes",
    "regulation": "Governments need to act on AI regulation now",
    "pace": "Transformative economic effects of AI will arrive fast (within ~a decade)",
}
STANCE_VALUES = ["agree", "lean_agree", "mixed", "lean_disagree", "disagree", "unknown"]


def norm_name(name):
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    parts = [p for p in re.sub(r"[^a-z\s]", " ", name.lower()).split() if len(p) > 1]
    if not parts:
        return ""
    return f"{parts[0]} {parts[-1]}" if len(parts) > 1 else parts[0]


def author_id(name):
    return norm_name(name).replace(" ", "-")


def load_jsonl(path):
    return datastore.read_jsonl(path)


def load_all_works():
    """Works + daily papers, deduped by key (works store wins on collision)."""
    by_key = {}
    for rec in load_jsonl(PAPERS) + load_jsonl(WORKS):
        by_key[rec["key"]] = rec
    return list(by_key.values())


def build(works, seeds, signatures):
    seed_ids = {author_id(a["name"]) for a in seeds["authors"]}
    sig_by_id = {}
    for s in signatures:
        aid = author_id(s["name"])
        if aid and (aid not in sig_by_id or s.get("source") == "featured"):
            sig_by_id[aid] = s

    # Pass 1: collect per-author stats and per-work author-id lists.
    stats = defaultdict(lambda: {"names": defaultdict(int), "insts": defaultdict(int),
                                 "oa_ids": defaultdict(int), "n": 0, "cites": 0})
    work_authors = []
    for w in works:
        ids = []
        for a in w.get("authors", []):
            aid = author_id(a.get("name") or "")
            if not aid:
                continue
            st = stats[aid]
            st["names"][a["name"]] += 1
            st["n"] += 1
            st["cites"] += w.get("cited_by", 0)
            for inst in a.get("institutions", []):
                st["insts"][inst] += 1
            if a.get("oa_id"):
                st["oa_ids"][a["oa_id"]] += 1
            ids.append(aid)
        work_authors.append((w, sorted(set(ids))))

    # Joint-work counts between every author and the seed set.
    joint_with_seed = defaultdict(int)
    for _, ids in work_authors:
        has_seed = any(i in seed_ids for i in ids)
        if not has_seed:
            continue
        for i in ids:
            if i not in seed_ids:
                joint_with_seed[i] += 1

    kept = {i for i in seed_ids if i in stats}
    extras = sorted(
        (i for i, n in joint_with_seed.items() if n >= MIN_JOINT),
        key=lambda i: (-joint_with_seed[i], i),
    )
    for i in extras:
        if len(kept) >= MAX_NODES:
            break
        kept.add(i)

    # Pass 2: edges among kept nodes; hidden-co-author counts per node.
    edges = {}
    hidden = defaultdict(set)
    for w, ids in work_authors:
        kept_ids = [i for i in ids if i in kept]
        for i in ids:
            if i not in kept:
                continue
            for j in ids:
                if j != i and j not in kept:
                    hidden[i].add(j)
        for x in range(len(kept_ids)):
            for y in range(x + 1, len(kept_ids)):
                pair = (kept_ids[x], kept_ids[y])
                e = edges.setdefault(pair, {"n": 0, "papers": [], "years": []})
                e["n"] += 1
                if len(e["papers"]) < MAX_EDGE_PAPERS:
                    e["papers"].append(w["key"])
                if w.get("date"):
                    e["years"].append(w["date"][:4])

    nodes = []
    for aid in sorted(kept):
        st = stats[aid]
        display = max(st["names"], key=st["names"].get)
        sig = sig_by_id.get(aid)
        oa_id = max(st["oa_ids"], key=st["oa_ids"].get) if st["oa_ids"] else None
        nodes.append({
            "id": aid,
            "name": sig["name"] if sig else display,
            "oa_id": oa_id,
            "institutions": sorted(st["insts"], key=st["insts"].get, reverse=True)[:3],
            "signatory": bool(sig),
            "seed": aid in seed_ids,
            "sector": (sig or {}).get("category"),
            "country": (sig or {}).get("country"),
            "n_works": sum(1 for _, ids in work_authors if aid in ids),
            "citations": st["cites"],
            "more_coauthors": len(hidden[aid]),
        })

    edge_rows = [
        {"a": a, "b": b, "n_joint_papers": e["n"], "paper_keys": e["papers"],
         "first_year": min(e["years"]) if e["years"] else None,
         "last_year": max(e["years"]) if e["years"] else None}
        for (a, b), e in sorted(edges.items())
    ]
    return nodes, edge_rows


def latest_stances():
    """(author_id, claim) -> latest record from the append-only stance store."""
    latest = {}
    for r in load_jsonl(STANCES):
        latest[(r["author_id"], r["claim"])] = r
    return latest


def pending_stances(nodes, edges, works, limit):
    degree = defaultdict(int)
    for e in edges:
        degree[e["a"]] += e["n_joint_papers"]
        degree[e["b"]] += e["n_joint_papers"]
    have = latest_stances()
    by_author_works = defaultdict(list)
    for w in works:
        for a in w.get("authors", []):
            by_author_works[author_id(a.get("name") or "")].append(w)

    seeds_ranked = sorted(
        (n for n in nodes if n["seed"]),
        key=lambda n: (-degree[n["id"]], -n["citations"]),
    )
    out = []
    for n in seeds_ranked:
        missing = [c for c in CLAIMS if (n["id"], c) not in have]
        if not missing:
            continue
        topical = sorted(
            (w for w in by_author_works[n["id"]]
             if w.get("abstract") and w.get("theme") != "Other"),
            key=lambda w: -(w.get("score") or 0),
        )[:6]
        if not topical:
            continue  # nothing to cite yet; waits until a topical work arrives
        out.append({
            "author_id": n["id"],
            "name": n["name"],
            "institutions": n["institutions"],
            "missing_claims": missing,
            "evidence_papers": [
                {"key": w["key"], "title": w["title"], "date": w.get("date"),
                 "abstract": (w["abstract"] or "")[:900]}
                for w in topical
            ],
        })
        if len(out) >= limit:
            break
    print(json.dumps({"claims": CLAIMS, "stance_values": STANCE_VALUES,
                      "authors": out, "recheck": recheck_stances(have, by_author_works, limit)},
                     ensure_ascii=False, indent=1))


def recheck_stances(have, by_author_works, limit):
    """Coded stances whose cited evidence Jev scored as not documenting the
    position (documented < WEAK_EVIDENCE) for the record as it stands. The
    session re-reads them and appends a revision: better evidence, or
    `unknown` when no documented position can be cited."""
    checks = {}
    for c in load_jsonl(STANCE_CHECKS):
        checks[(c["author_id"], c["claim"])] = c
    out = []
    for (aid, claim), r in sorted(have.items(), key=lambda kv: (checks.get(kv[0]) or {}).get("documented", 1)):
        c = checks.get((aid, claim))
        if (not c or r.get("stance") == "unknown" or c.get("classified") != str(r.get("classified") or "")
                or c.get("documented", 1) >= WEAK_EVIDENCE):
            continue
        topical = sorted((w for w in by_author_works[aid] if w.get("abstract") and w.get("theme") != "Other"),
                         key=lambda w: -(w.get("score") or 0))[:6]
        out.append({
            "author_id": aid, "claim": claim, "stance": r["stance"], "rationale": r.get("rationale"),
            "evidence": r.get("evidence"), "jev_documented": c["documented"], "jev_stance": c.get("jev_stance"),
            "evidence_papers": [{"key": w["key"], "title": w["title"], "date": w.get("date"),
                                 "abstract": (w["abstract"] or "")[:900]} for w in topical],
        })
        if len(out) >= limit:
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pending-stances", action="store_true",
                    help="print top authors needing stance classification (JSON)")
    ap.add_argument("--limit", type=int, default=50,
                    help="max authors listed by --pending-stances")
    args = ap.parse_args()

    works = load_all_works()
    seeds = datastore.read_json(SEEDS)
    signatures = load_jsonl(SIGNATURES)
    nodes, edges = build(works, seeds, signatures)

    if args.pending_stances:
        pending_stances(nodes, edges, works, args.limit)
        return

    datastore.write_jsonl(AUTHORS_OUT, nodes)
    datastore.write_jsonl(EDGES_OUT, edges)

    n_seed = sum(1 for n in nodes if n["seed"])
    print(f"{len(nodes)} nodes ({n_seed} seed authors), {len(edges)} edges "
          f"from {len(works)} works — {date.today().isoformat()}")


if __name__ == "__main__":
    main()
