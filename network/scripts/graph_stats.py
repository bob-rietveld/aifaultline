#!/usr/bin/env python3
"""Network statistics for the co-authorship graph (stdlib only).

Called by export_graph.py, which stores the results in network/graph.json
(per-node fields plus a graph-level "netstats" block), and by site/build.py
as a fallback when graph.json predates them. Everything here describes THIS
map — researchers reached from the letter's signatories — not the whole
field, and the site says so next to every number.

Per node:
  degree        distinct co-authors on the map
  pagerank      weighted PageRank (d = 0.85, weight = papers together)
  pr_rank       1 = highest PageRank
  betweenness   normalised Brandes betweenness on unweighted hops
  bt_rank       1 = highest betweenness
  steps         co-author hops to the centre (the PageRank #1); None when
                not connected to it — the map's "Erdős number"
  cluster       Leiden community id (1 = largest); None for researchers in
                groups of MIN_CLUSTER - 1 or fewer (Bob, 2026-10-21: only
                clusters of more than 3 people)

Each cluster in netstats carries its "top" members and, once a session has
written one (--pending-labels → merge_cluster_labels.py), a topic "label"
read from network/data/cluster_labels.jsonl. Cluster numbers change when the
graph does, so a stored label is matched to today's cluster by membership
(best Jaccard overlap >= LABEL_MATCH), not by number.

Communities use the Leiden algorithm (Traag, Waltman & van Eck 2019,
"From Louvain to Leiden: guaranteeing well-connected communities") on
modularity with resolution 1.0, best of SEEDS fixed seeds, so the result is
reproducible run to run on the same graph.

  python3 network/scripts/graph_stats.py          # print a summary
  python3 network/scripts/graph_stats.py --check  # sanity checks (CI, scheduled runs)
  python3 network/scripts/graph_stats.py --pending-labels  # clusters lacking a label (JSON)

export_graph.py also appends one row per run to network/data/netstats_history.csv.
"""
import csv
import io
import json
import math
import random
from collections import defaultdict, deque
from pathlib import Path
import sys

DAMPING = 0.85
RESOLUTION = 1.0
THETA = 0.01          # Leiden refinement randomness
SEEDS = range(1, 11)
MIN_CLUSTER = 4       # clusters of more than 3 people (Bob, 2026-10-21)
LABEL_MATCH = 0.5     # Jaccard overlap for a stored label to name today's cluster


# ----------------------------------------------------------------- basics --

def adjacency(node_ids, links):
    adj = {v: {} for v in node_ids}
    for l in links:
        a, b, w = l["a"], l["b"], float(l.get("w") or 1)
        if a == b or a not in adj or b not in adj:
            continue
        adj[a][b] = adj[a].get(b, 0) + w
        adj[b][a] = adj[b].get(a, 0) + w
    return adj


def components(adj):
    seen, comps = set(), []
    for v in adj:
        if v in seen:
            continue
        seen.add(v)
        stack, comp = [v], []
        while stack:
            x = stack.pop()
            comp.append(x)
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        comps.append(comp)
    comps.sort(key=len, reverse=True)
    return comps


def bfs(adj, src):
    dist = {src: 0}
    q = deque([src])
    while q:
        v = q.popleft()
        for w in adj[v]:
            if w not in dist:
                dist[w] = dist[v] + 1
                q.append(w)
    return dist


def pagerank(adj, d=DAMPING, iters=200, tol=1e-12):
    n = len(adj)
    pr = {v: 1 / n for v in adj}
    strength = {v: sum(adj[v].values()) for v in adj}
    for _ in range(iters):
        dangling = sum(pr[v] for v in adj if not strength[v])
        new = {v: (1 - d) / n + d * dangling / n for v in adj}
        for v in adj:
            if strength[v]:
                share = d * pr[v] / strength[v]
                for u, w in adj[v].items():
                    new[u] += share * w
        delta = sum(abs(new[v] - pr[v]) for v in adj)
        pr = new
        if delta < tol:
            break
    return pr


def betweenness(adj):
    """Brandes (2001), unweighted shortest paths, normalised to [0, 1]."""
    bc = dict.fromkeys(adj, 0.0)
    for s in adj:
        stack, preds = [], {v: [] for v in adj}
        sigma = dict.fromkeys(adj, 0)
        sigma[s] = 1
        dist = {s: 0}
        q = deque([s])
        while q:
            v = q.popleft()
            stack.append(v)
            for w in adj[v]:
                if w not in dist:
                    dist[w] = dist[v] + 1
                    q.append(w)
                if dist[w] == dist[v] + 1:
                    sigma[w] += sigma[v]
                    preds[w].append(v)
        delta = dict.fromkeys(adj, 0.0)
        while stack:
            w = stack.pop()
            for v in preds[w]:
                delta[v] += sigma[v] / sigma[w] * (1 + delta[w])
            if w != s:
                bc[w] += delta[w]
    n = len(adj)
    scale = 1 / ((n - 1) * (n - 2)) if n > 2 else 1.0  # undirected: pairs counted twice
    return {v: bc[v] * scale for v in adj}


def ranks(score):
    """1 = highest; ties share the better rank."""
    order = sorted(score, key=lambda v: -score[v])
    out, prev, rank = {}, None, 0
    for i, v in enumerate(order, 1):
        if score[v] != prev:
            rank, prev = i, score[v]
        out[v] = rank
    return out


# ----------------------------------------------------------------- Leiden --
# Works on integer-indexed graphs: A[i] = {j: weight}, with A[i][i] holding
# the (doubled) internal weight of an aggregated node, so k[i] = sum(A[i])
# and m2 = sum(k) stay consistent across aggregation levels.

def _modularity(A, k, m2, part, gamma=RESOLUTION):
    internal, tot = defaultdict(float), defaultdict(float)
    for i, row in A.items():
        tot[part[i]] += k[i]
        for j, w in row.items():
            if part[i] == part[j]:
                internal[part[i]] += w
    return sum(internal[c] / m2 - gamma * (tot[c] / m2) ** 2 for c in tot)


def _move_nodes_fast(A, k, m2, part, rnd, gamma):
    tot = defaultdict(float)
    for i in A:
        tot[part[i]] += k[i]
    order = list(A)
    rnd.shuffle(order)
    queue, queued = deque(order), set(order)
    moved = False
    free = max(part.values()) + 1  # an always-empty community id
    while queue:
        i = queue.popleft()
        queued.discard(i)
        own = part[i]
        links = defaultdict(float)
        for j, w in A[i].items():
            if j != i:
                links[part[j]] += w
        tot[own] -= k[i]
        best, best_gain = own, links.get(own, 0.0) - gamma * k[i] * tot[own] / m2
        for c, w in links.items():
            gain = w - gamma * k[i] * tot[c] / m2
            if gain > best_gain + 1e-12:
                best, best_gain = c, gain
        if best_gain < -1e-12:  # alone is better than anywhere
            best, free = free, free + 1
        tot[best] += k[i]
        if best != own:
            part[i] = best
            moved = True
            for j in A[i]:
                if j != i and part[j] != best and j not in queued:
                    queue.append(j)
                    queued.add(j)
    return moved


def _refine(A, k, m2, part, rnd, gamma, theta):
    """Leiden refinement: merge singletons only inside their community and
    only into well-connected subsets, so every refined community is
    connected."""
    members = defaultdict(list)
    for i in A:
        members[part[i]].append(i)
    ref = {i: i for i in A}
    for comp_nodes in members.values():
        S = set(comp_nodes)
        K_C = sum(k[i] for i in comp_nodes)
        # w(v, C - v) and per-refined-community totals
        w_to_C = {i: sum(w for j, w in A[i].items() if j in S and j != i) for i in comp_nodes}
        r_tot = {i: k[i] for i in comp_nodes}
        r_ext = dict(w_to_C)  # weight from refined community to rest of C
        size = {i: 1 for i in comp_nodes}
        order = list(comp_nodes)
        rnd.shuffle(order)
        for v in order:
            if size[ref[v]] != 1:
                continue
            if w_to_C[v] < gamma * k[v] * (K_C - k[v]) / m2:
                continue
            links = defaultdict(float)
            for j, w in A[v].items():
                if j in S and j != v:
                    links[ref[j]] += w
            own = ref[v]
            cands = []
            for c, w in links.items():
                if c == own:
                    continue
                if r_ext[c] < gamma * r_tot[c] * (K_C - r_tot[c]) / m2:
                    continue
                gain = w - gamma * k[v] * r_tot[c] / m2
                if gain >= 0:
                    cands.append((c, gain))
            if not cands:
                continue
            top = max(g for _, g in cands)
            weights = [math.exp((g - top) / (theta * m2 / 2 or 1)) for _, g in cands]
            x, acc = rnd.random() * sum(weights), 0.0
            target = cands[-1][0]
            for (c, _), wgt in zip(cands, weights):
                acc += wgt
                if x <= acc:
                    target = c
                    break
            # move v (a singleton) into target
            w_v_target = links[target]
            ref[v] = target
            size[own] = 0
            size[target] += 1
            r_ext[target] = r_ext[target] + w_to_C[v] - 2 * w_v_target
            r_tot[target] += k[v]
    return ref


def _aggregate(A, ref):
    ids = {c: n for n, c in enumerate(sorted(set(ref.values())))}
    B = {n: defaultdict(float) for n in ids.values()}  # keep isolated nodes
    for i, row in A.items():
        for j, w in row.items():
            B[ids[ref[i]]][ids[ref[j]]] += w
    return {i: dict(row) for i, row in B.items()}, {i: ids[ref[i]] for i in A}


def leiden(A, seed=1, gamma=RESOLUTION, theta=THETA, max_levels=50):
    rnd = random.Random(seed)
    k = {i: sum(row.values()) for i, row in A.items()}
    m2 = sum(k.values())
    if not m2:
        return {i: i for i in A}
    node_map = {i: i for i in A}       # original node -> current aggregate node
    part = {i: i for i in A}           # aggregate node -> community
    G = A
    for _ in range(max_levels):
        kG = {i: sum(row.values()) for i, row in G.items()}
        _move_nodes_fast(G, kG, m2, part, rnd, gamma)
        if len(set(part.values())) == len(G):
            break
        ref = _refine(G, kG, m2, part, rnd, gamma, theta)
        G2, agg = _aggregate(G, ref)
        # each aggregate starts in the community its members were in
        new_part = {}
        for i, a in agg.items():
            new_part[a] = part[i]
        node_map = {v: agg[a] for v, a in node_map.items()}
        G, part = G2, new_part
    return {v: part[a] for v, a in node_map.items()}


def communities(adj, seeds=SEEDS):
    ids = {v: n for n, v in enumerate(sorted(adj))}
    back = {n: v for v, n in ids.items()}
    A = {ids[v]: {ids[u]: w for u, w in row.items()} for v, row in adj.items()}
    k = {i: sum(r.values()) for i, r in A.items()}
    m2 = sum(k.values())
    best, best_q = None, -1
    for s in seeds:
        p = leiden(A, seed=s)
        q = _modularity(A, k, m2, p)
        if q > best_q + 1e-12:
            best, best_q = p, q
    return {back[i]: c for i, c in best.items()}, best_q


# ------------------------------------------------------------------ entry --

def compute(nodes, links):
    """Returns ({node_id: {...metrics}}, netstats dict)."""
    node_ids = [n["id"] for n in nodes]
    adj = adjacency(node_ids, links)
    comps = components(adj)
    giant = set(comps[0]) if comps else set()
    pr = pagerank(adj)
    bt = betweenness(adj)
    pr_rank, bt_rank = ranks(pr), ranks(bt)
    centre = min(pr, key=lambda v: (-pr[v], v)) if pr else None
    steps = bfs(adj, centre) if centre else {}

    raw, modularity = communities(adj)
    groups = defaultdict(list)
    for v, c in raw.items():
        groups[c].append(v)
    kept = [g for g in groups.values() if len(g) >= MIN_CLUSTER]
    kept.sort(key=lambda g: (-len(g), -max(pr[v] for v in g)))
    cluster = {}
    clusters = []
    for cid, g in enumerate(kept, 1):
        g.sort(key=lambda v: -pr[v])
        for v in g:
            cluster[v] = cid
        clusters.append({"id": cid, "size": len(g), "top": g[:3]})

    dists, diameter = [], 0
    for v in giant:
        d = bfs(adj, v)
        diameter = max(diameter, max(d.values()))
        dists.extend(x for x in d.values() if x)

    per_node = {}
    for v in node_ids:
        per_node[v] = {
            "degree": len(adj[v]),
            "pagerank": round(pr[v], 6),
            "pr_rank": pr_rank[v],
            "betweenness": round(bt[v], 6),
            "bt_rank": bt_rank[v],
            "steps": steps.get(v),
            "cluster": cluster.get(v),
        }
    netstats = {
        "components": len(comps),
        "giant": len(giant),
        "isolated": sum(1 for c in comps if len(c) == 1),
        "avg_steps": round(sum(dists) / len(dists), 2) if dists else None,
        "diameter": diameter,
        "centre": centre,
        "max_steps": max((s for s in steps.values()), default=0),
        "clusters": clusters,
        "modularity": round(modularity, 3),
        "method": {"pagerank_damping": DAMPING, "leiden_resolution": RESOLUTION,
                   "leiden_seeds": len(SEEDS), "min_cluster": MIN_CLUSTER},
    }
    return per_node, netstats


_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)

HISTORY = _ROOT / "network" / "data" / "netstats_history.csv"
GRAPH = _ROOT / "network" / "graph.json"
LABELS = _ROOT / "network" / "data" / "cluster_labels.jsonl"
HISTORY_FIELDS = ["date", "nodes", "edges", "components", "giant", "isolated",
                  "avg_steps", "diameter", "centre", "max_steps", "clusters", "modularity"]


def append_history(day, n_nodes, n_edges, ns):
    """One row per export, so the network's shape can be compared over time.
    Re-running on the same day replaces that day's row."""
    row = {"date": day, "nodes": n_nodes, "edges": n_edges,
           **{k: ns[k] for k in HISTORY_FIELDS if k in ns and k != "clusters"},
           "clusters": len(ns["clusters"])}
    rows = [r for r in csv.DictReader(io.StringIO(datastore.read_text(HISTORY) or ""))
            if r["date"] != day]
    rows.append(row)
    f = io.StringIO(newline="")
    w = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
    w.writeheader()
    w.writerows(rows)
    datastore.write_text(HISTORY, f.getvalue())


def members(per_node):
    """{cluster id: set of node ids}."""
    out = defaultdict(set)
    for v, m in per_node.items():
        if m.get("cluster"):
            out[m["cluster"]].add(v)
    return out


def match_labels(netstats, per_node, rows):
    """Name each cluster from the stored labels (network/data/cluster_labels.jsonl,
    append-only, latest row wins on ties): the row whose member set overlaps the
    cluster best, if that Jaccard is >= LABEL_MATCH and no larger cluster took
    it first. Sets c["label"] (and c["label_written"]) in place."""
    mem = members(per_node)
    used = set()
    for c in netstats["clusters"]:
        c.pop("label", None)
        c.pop("label_written", None)
        cur, best, bj = mem.get(c["id"], set()), None, 0.0
        for i, r in enumerate(rows):
            if i in used:
                continue
            old = set(r.get("members") or [])
            j = len(cur & old) / len(cur | old) if cur | old else 0.0
            if j >= LABEL_MATCH and j >= bj:
                best, bj = i, j
        if best is not None:
            used.add(best)
            c["label"] = rows[best]["label"]
            c["label_written"] = rows[best].get("written")
    return netstats


def load_labels():
    return datastore.read_jsonl(LABELS)


def joint_papers(cluster_members, links):
    """Papers written together by two members of the cluster: {title: url}."""
    out = {}
    for l in links:
        if l["a"] in cluster_members and l["b"] in cluster_members:
            for p in l.get("papers") or []:
                if p.get("title"):
                    out.setdefault(p["title"], p.get("url"))
    return out


def pending_labels(g, limit=None):
    """Clusters with no stored label, with what a session needs to name them
    by their shared research topic: members, institutions, joint papers."""
    per, ns = compute(g["nodes"], g["links"])
    match_labels(ns, per, load_labels())
    nodes = {n["id"]: n for n in g["nodes"]}
    mem = members(per)
    out = []
    for c in ns["clusters"]:
        if c.get("label"):
            continue
        ids = sorted(mem[c["id"]], key=lambda v: per[v]["pr_rank"])
        out.append({
            "cluster": c["id"],
            "size": c["size"],
            "members": [{"id": v, "name": nodes[v]["name"], "inst": nodes[v].get("inst")}
                        for v in ids],
            "joint_papers": sorted(joint_papers(mem[c["id"]], g["links"])),
        })
    return out[:limit] if limit else out


def check(nodes, links):
    """Sanity checks for the scheduled runs and CI: every node gets stats,
    two runs give identical results, and every cluster is connected (the
    Leiden guarantee). Returns a list of problems (empty = fine)."""
    problems = []
    per, ns = compute(nodes, links)
    per2, ns2 = compute(nodes, links)
    if (per, ns) != (per2, ns2):
        problems.append("results differ between two runs on the same graph")
    missing = [n["id"] for n in nodes if n["id"] not in per]
    if missing:
        problems.append(f"{len(missing)} nodes without stats, e.g. {missing[:3]}")
    adj = adjacency([n["id"] for n in nodes], links)
    for c in ns["clusters"]:
        members = {v for v, m in per.items() if m["cluster"] == c["id"]}
        sub = {v: {u: w for u, w in adj[v].items() if u in members} for v in members}
        if len(components(sub)) > 1:
            problems.append(f"cluster {c['id']} is not connected")
    if nodes and links and not ns["clusters"]:
        problems.append("no clusters found")
    return problems


def main():
    g = datastore.read_json(GRAPH)
    if "--pending-labels" in sys.argv:
        print(json.dumps(pending_labels(g), ensure_ascii=False, indent=1))
        return
    if "--check" in sys.argv:
        problems = check(g["nodes"], g["links"])
        for p in problems:
            print("FAIL:", p)
        print("network stats check:", "failed" if problems else "ok")
        sys.exit(1 if problems else 0)
    per, ns = compute(g["nodes"], g["links"])
    match_labels(ns, per, load_labels())
    names = {n["id"]: n["name"] for n in g["nodes"]}
    print({k: v for k, v in ns.items() if k != "clusters"})
    for c in ns["clusters"]:
        print(f'  cluster {c["id"]:>2}: {c["size"]:>3}  {c.get("label") or "(no label)"}: '
              + ", ".join(names[v] for v in c["top"]))
    top = sorted(per, key=lambda v: per[v]["pr_rank"])[:5]
    print("PageRank top:", [names[v] for v in top])


if __name__ == "__main__":
    main()
