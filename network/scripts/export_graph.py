#!/usr/bin/env python3
"""Export the trimmed graph for the website: network/graph.json.

Combines the derived node/edge stores with the latest stance per
(author, claim) from the append-only stance store. Edge agreement/
disagreement is NOT stored — the page computes it per selected claim from
the two endpoints' stances, so polarity always reflects positions on a
stated claim, never stored sentiment between people.

Also attaches the network statistics from graph_stats.py (centrality,
steps from the centre, Leiden clusters) to each node and as "netstats".

Run after build_network.py (and merge_stances.py when stances changed):
  python3 network/scripts/export_graph.py
"""
import json
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "network" / "scripts"))
from build_network import CLAIMS, datastore, latest_stances, load_jsonl  # noqa: E402
import graph_stats  # noqa: E402
import fields  # noqa: E402  (economist / computer scientist, from OpenAlex)

OUT = ROOT / "network" / "graph.json"


def paper_titles(keys_needed):
    titles = {}
    for path in [ROOT / "network" / "data" / "works.jsonl",
                 ROOT / "research" / "data" / "papers.jsonl"]:
        for r in load_jsonl(path):
            if r["key"] in keys_needed:
                titles[r["key"]] = {
                    "title": r["title"], "url": r.get("url"),
                    "date": (r.get("date") or "")[:4],
                }
    return titles


def main():
    nodes = load_jsonl(ROOT / "network" / "data" / "authors.jsonl")
    edges = load_jsonl(ROOT / "network" / "data" / "coauthorships.jsonl")
    stances = latest_stances()

    keys_needed = set()
    for e in edges:
        keys_needed.update(e["paper_keys"][:3])
    for r in stances.values():
        for ev in r.get("evidence", []):
            if "paper_key" in ev:
                keys_needed.add(ev["paper_key"])
    titles = paper_titles(keys_needed)

    out_nodes = []
    for n in nodes:
        st = {}
        for claim in CLAIMS:
            r = stances.get((n["id"], claim))
            if r:
                st[claim] = {
                    "stance": r["stance"],
                    "confidence": r["confidence"],
                    "rationale": r["rationale"],
                    "evidence": [
                        {**({"paper": titles.get(ev["paper_key"],
                                                 {"title": ev["paper_key"]})}
                            if "paper_key" in ev else ev)}
                        for ev in r.get("evidence", [])[:3]
                    ],
                }
        out_nodes.append({
            "id": n["id"], "name": n["name"],
            "inst": n["institutions"][0] if n["institutions"] else None,
            "sig": n["signatory"], "seed": n["seed"],
            "sector": n["sector"], "country": n["country"],
            "works": n["n_works"], "cites": n["citations"],
            "more": n["more_coauthors"],
            "stances": st,
        })

    out_edges = [
        {"a": e["a"], "b": e["b"], "w": e["n_joint_papers"],
         "papers": [titles[k] for k in e["paper_keys"][:3] if k in titles],
         "y0": e["first_year"], "y1": e["last_year"]}
        for e in edges
    ]

    # centrality, steps from the centre, Leiden clusters (see graph_stats.py)
    per_node, netstats = graph_stats.compute(out_nodes, out_edges)
    for n in out_nodes:
        n.update(per_node[n["id"]])
    fields.node_fields(out_nodes, authors=nodes)

    n_with_stances = sum(1 for n in out_nodes if n["stances"])
    graph = {
        "generated": date.today().isoformat(),
        "claims": CLAIMS,
        "stats": {
            "nodes": len(out_nodes),
            "edges": len(out_edges),
            "signatories": sum(1 for n in out_nodes if n["sig"]),
            "with_stances": n_with_stances,
        },
        "netstats": netstats,
        "nodes": out_nodes,
        "links": out_edges,
    }
    text = json.dumps(graph, ensure_ascii=False, separators=(",", ":"))
    datastore.write_text(OUT, text)
    graph_stats.append_history(graph["generated"], len(out_nodes), len(out_edges), netstats)
    kb = len(text.encode("utf-8")) / 1024
    print(f"graph.json: {len(out_nodes)} nodes, {len(out_edges)} edges, "
          f"stances for {n_with_stances} authors, "
          f"{len(netstats['clusters'])} clusters — {kb:.0f} KB")


if __name__ == "__main__":
    main()
