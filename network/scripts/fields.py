#!/usr/bin/env python3
"""Research field of each researcher: economics or computer science.

The field is read from OpenAlex, never guessed from a name: an author's
OpenAlex profile lists the topics of their papers with a count each, and
every topic sits in one OpenAlex field. A researcher is

  economics         when ECON_FIELDS hold the larger share of their topic
                    counts (economics, econometrics and finance; business
                    and management, where much of the economics of
                    technology is published), at least MIN_SHARE,
  computer_science  the same for CS_FIELDS (computer science),
  other             when neither reaches MIN_SHARE (law, philosophy,
                    physics, medicine, ...),
  unknown           when OpenAlex has no topics for them.

Rows go to the append-only store network/data/fields.jsonl, keyed by
OpenAlex author id (latest row wins), with the two shares and the top
fields as evidence. To place the published papers, each one is resolved
to its OpenAlex work once (by work id, DOI, arXiv or NBER number, or exact
title) and its authorships stored in network/data/paper_authors.jsonl.

A co-author pair is cross-field when one is an economist and the other a
computer scientist; a paper is blended when its authors include both.

Usage (weekly, with the network run; no LLM involved, the rule decides):
  python3 network/scripts/fields.py            # resolve papers + classify new authors
  python3 network/scripts/fields.py --stats    # print the field counts and blended share
"""
import argparse
import json
import re
import sys
import time
import urllib.parse
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "research" / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)

FIELDS_STORE = ROOT / "network" / "data" / "fields.jsonl"
PAPER_AUTHORS = ROOT / "network" / "data" / "paper_authors.jsonl"
AUTHORS = ROOT / "network" / "data" / "authors.jsonl"
PAPERS = ROOT / "research" / "data" / "papers.jsonl"

# Frozen taxonomy (see CLAUDE.md "Fixed taxonomies"): extend, never reword.
FIELDS = ["economics", "computer_science", "other", "unknown"]
FIELD_LABELS = {"economics": "Economist", "computer_science": "Computer scientist",
                "other": "Other field", "unknown": "Field not known"}
ECON_FIELDS = {"Economics, Econometrics and Finance", "Business, Management and Accounting"}
CS_FIELDS = {"Computer Science"}
MIN_SHARE = 0.25
METHOD = "openalex-topics-v1"
BATCH = 50


def classify(topics):
    """(field, econ_share, cs_share, top_fields) from an OpenAlex author's topics."""
    weight = Counter()
    for t in topics or []:
        f = ((t.get("field") or {}).get("display_name")) or "?"
        weight[f] += t.get("count") or 1
    total = sum(weight.values())
    if not total:
        return "unknown", 0.0, 0.0, []
    econ = sum(weight[f] for f in ECON_FIELDS) / total
    cs = sum(weight[f] for f in CS_FIELDS) / total
    if max(econ, cs) < MIN_SHARE:
        field = "other"
    else:
        field = "economics" if econ >= cs else "computer_science"
    top = [{"field": f, "share": round(w / total, 2)} for f, w in weight.most_common(3)]
    return field, round(econ, 2), round(cs, 2), top


def latest_fields():
    """{oa_id: row}, the latest classification per OpenAlex author id."""
    out = {}
    for r in datastore.read_jsonl(FIELDS_STORE):
        out[r["oa_id"]] = r
    return out


def latest_paper_authors():
    out = {}
    for r in datastore.read_jsonl(PAPER_AUTHORS):
        out[r["key"]] = r
    return out


def node_fields(nodes, authors=None, fields=None):
    """Attach "field" to each graph node (by its OpenAlex id in authors.jsonl)."""
    authors = authors if authors is not None else datastore.read_jsonl(AUTHORS)
    fields = fields if fields is not None else latest_fields()
    oa = {a["id"]: a.get("oa_id") for a in authors}
    for n in nodes:
        row = fields.get(oa.get(n["id"]) or "")
        n["field"] = row["field"] if row else "unknown"
    return nodes


def blended(published_keys, paper_authors=None, fields=None):
    """How many published papers were written by economists and computer
    scientists together. Denominator: published papers with at least two
    authors whose field is known (a single author can't blend)."""
    paper_authors = paper_authors if paper_authors is not None else latest_paper_authors()
    fields = fields if fields is not None else latest_fields()
    counted, mixed, kinds = 0, [], Counter()
    for key in sorted(published_keys):
        r = paper_authors.get(key)
        if not r:
            continue
        fs = [fields[a["oa_id"]]["field"] for a in r.get("authors", [])
              if a.get("oa_id") in fields and fields[a["oa_id"]]["field"] != "unknown"]
        if len(fs) < 2:
            continue
        counted += 1
        has_e, has_c = "economics" in fs, "computer_science" in fs
        if has_e and has_c:
            kinds["blended"] += 1
            mixed.append({"key": key, "economists": fs.count("economics"),
                          "computer_scientists": fs.count("computer_science"),
                          "authors": len(fs)})
        elif has_e:
            kinds["economics"] += 1
        elif has_c:
            kinds["computer_science"] += 1
        else:
            kinds["other"] += 1
    return {"counted": counted, "blended": kinds["blended"], "kinds": dict(kinds),
            "papers": mixed, "resolved": sum(1 for k in published_keys if k in paper_authors)}


# --- collection (OpenAlex) ---------------------------------------------------

def _get(path, flt, select):
    import collect  # research/scripts/collect.py: fetch with retries, API key
    url = (f"https://api.openalex.org/{path}?filter={urllib.parse.quote(flt, safe=':|,')}"
           f"&per-page={BATCH}&select={select}" + collect.openalex_auth())
    data = collect.fetch(url, tries=6)
    time.sleep(0.4)
    return (data or {}).get("results", [])


def _norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def _work_authors(w):
    return [{"name": (a.get("author") or {}).get("display_name") or a.get("raw_author_name"),
             "oa_id": ((a.get("author") or {}).get("id") or "").rsplit("/", 1)[-1] or None}
            for a in w.get("authorships", [])]


def _doi_for(p):
    if p.get("doi"):
        return p["doi"].lower()
    sid = p.get("source_id") or ""
    if p["source"] == "arxiv" and sid:
        return "10.48550/arxiv." + re.sub(r"v\d+$", "", sid).lower()
    if p["source"] == "nber" and re.fullmatch(r"w\d+", sid):
        return "10.3386/" + sid
    return None


def resolve_papers(papers, known):
    """Find each paper's OpenAlex work and its authorships; append new rows."""
    sel = "id,doi,title,authorships"
    todo = [p for p in papers if p["key"] not in known]
    rows = []
    by_w = {p["source_id"]: p for p in todo
            if p["source"] == "openalex" and re.fullmatch(r"W\d+", p.get("source_id") or "")}
    ws = list(by_w)
    for i in range(0, len(ws), BATCH):
        for w in _get("works", "ids.openalex:" + "|".join(ws[i:i + BATCH]), sel):
            p = by_w.get(w["id"].rsplit("/", 1)[-1])
            if p:
                rows.append((p, w, "work id"))
    done = {p["key"] for p, _, _ in rows}
    by_doi = {_doi_for(p): p for p in todo if p["key"] not in done and _doi_for(p)}
    ds = list(by_doi)
    for i in range(0, len(ds), BATCH):
        for w in _get("works", "doi:" + "|".join(ds[i:i + BATCH]), sel):
            p = by_doi.get((w.get("doi") or "").replace("https://doi.org/", "").lower())
            if p:
                rows.append((p, w, "doi"))
    done = {p["key"] for p, _, _ in rows}
    # exact-title match for the rest that name authors (lab posts without a byline can't blend)
    for p in todo:
        if p["key"] in done or not p.get("authors") or not p.get("title"):
            continue
        t = _norm_title(p["title"])
        if len(t) < 20:
            continue
        hits = _get("works", "title.search:" + p["title"].replace(",", " ").replace("|", " ")[:200], sel)
        w = next((h for h in hits if _norm_title(h.get("title")) == t), None)
        if w:
            rows.append((p, w, "title"))
    today = date.today().isoformat()
    out = [{"key": p["key"], "work_id": w["id"].rsplit("/", 1)[-1], "matched_by": how,
            "authors": _work_authors(w), "resolved": today} for p, w, how in rows]
    if out:
        datastore.append_jsonl(PAPER_AUTHORS, out)
    return out


def classify_authors(oa_ids, known):
    todo = sorted(i for i in oa_ids if i and i not in known)
    today = date.today().isoformat()
    out = []
    for i in range(0, len(todo), BATCH):
        for a in _get("authors", "ids.openalex:" + "|".join(todo[i:i + BATCH]),
                      "id,display_name,topics"):
            field, econ, cs, top = classify(a.get("topics"))
            out.append({"oa_id": a["id"].rsplit("/", 1)[-1], "name": a.get("display_name"),
                        "field": field, "econ_share": econ, "cs_share": cs,
                        "top_fields": top, "method": METHOD, "classified": today})
    if out:
        datastore.append_jsonl(FIELDS_STORE, out)
    return out


def published_keys():
    import assess  # research/scripts/assess.py: the publish gate
    return assess.published_keys(datastore.read_jsonl(PAPERS))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stats", action="store_true", help="print counts only, fetch nothing")
    args = ap.parse_args()
    pub = published_keys()
    if not args.stats:
        papers = [p for p in datastore.read_jsonl(PAPERS) if p["key"] in pub]
        new_pa = resolve_papers(papers, latest_paper_authors())
        print(f"papers resolved to OpenAlex: {len(new_pa)} new")
        ids = {a.get("oa_id") for a in datastore.read_jsonl(AUTHORS)}
        ids |= {a.get("oa_id") for r in latest_paper_authors().values() for a in r["authors"]}
        new_f = classify_authors(ids, latest_fields())
        print(f"authors classified: {len(new_f)} new")
    fields = latest_fields()
    nodes = node_fields([{"id": a["id"]} for a in datastore.read_jsonl(AUTHORS)], fields=fields)
    print("map researchers by field:", dict(Counter(n["field"] for n in nodes)))
    b = blended(pub, fields=fields)
    share = f"{b['blended'] / b['counted']:.0%}" if b["counted"] else "–"
    print(f"published papers: {len(pub)}, resolved {b['resolved']}, with 2+ classified "
          f"authors {b['counted']}, blended {b['blended']} ({share}); {b['kinds']}")


if __name__ == "__main__":
    main()
