#!/usr/bin/env python3
"""Backfill the seed authors' back-catalog from OpenAlex into an append-only
works store (network/data/works.jsonl) used to build the co-authorship graph.

The daily research collector only looks back a few days, so the paper DB
barely connects the seed authors. This script fetches, once per seed author:

  - their works since 2010 that pass the same AI x economics keyword gate as
    the research collector (the topical collaborations we care about), and
  - their ~10 most-cited works regardless of topic (so famous long-running
    collaborations still appear in the graph).

Kept separate from research/data/papers.jsonl on purpose: these are
historical works for edge-building, not daily "new AI-economy research", and
mixing them in would flood the research browser and its freshness semantics.

Author identity is matched conservatively: a returned work is kept only if
one of its authorships' display names normalizes to exactly the seed's
"first last" form; fuzzy search hits are logged to review.log and dropped.

Usage:
  python3 network/scripts/backfill_openalex.py             # all seed authors
  python3 network/scripts/backfill_openalex.py --only "Daron Acemoglu"
  python3 network/scripts/backfill_openalex.py --start 100 # resume mid-run
"""
import argparse
import json
import sys
import time
import urllib.parse
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "research" / "scripts"))
import collect  # noqa: E402  (reuse fetch, norm_name, gate, themes, dedupe)

STORE = ROOT / "network" / "data" / "works.jsonl"
REVIEW_LOG = ROOT / "network" / "data" / "review.log"
SINCE = "2010-01-01"
TOP_CITED_KEEP = 10   # per author, kept even if off-topic
MAX_PER_AUTHOR = 60

SELECT = ",".join([
    "id", "doi", "display_name", "authorships", "abstract_inverted_index",
    "publication_date", "primary_location", "cited_by_count", "open_access",
    "primary_topic",
])

# Off-topic top-cited keeps must come from these OpenAlex domains. Health and
# Life Sciences are excluded to defuse homonyms: e.g. seed "Niall Ferguson"
# (the historian) name-matches Niall D. Ferguson, a heavily cited ICU
# physician, whose medical papers would otherwise flood the graph.
OK_DOMAINS = {"Social Sciences", "Physical Sciences"}


def fetch_author_works(name):
    """Two queries per author: most-cited and most-recent, merged by work id."""
    flt = urllib.parse.quote(
        f"raw_author_name.search:{name},from_publication_date:{SINCE}"
    )
    works = {}
    for sort, per_page in [("cited_by_count:desc", 100), ("publication_date:desc", 200)]:
        url = (
            f"https://api.openalex.org/works?filter={flt}"
            f"&sort={sort}&per-page={per_page}&select={SELECT}"
            f"&mailto=bob.rietveld@gmail.com"
        )
        data = collect.fetch(url, tries=6)
        if data:
            for w in data.get("results", []):
                works[w["id"]] = w
        time.sleep(1.2)  # stay well under OpenAlex's polite-pool rate limit
    return list(works.values())


def to_record(w):
    authors = []
    for a in w.get("authorships", [])[:20]:
        au = a.get("author") or {}
        authors.append({
            "name": au.get("display_name") or "?",
            "oa_id": (au.get("id") or "").rsplit("/", 1)[-1] or None,
            "institutions": [i["display_name"] for i in a.get("institutions", [])][:4],
        })
    doi = (w.get("doi") or "").replace("https://doi.org/", "") or None
    abstract = collect.invert_abstract(w.get("abstract_inverted_index"))
    domain = (((w.get("primary_topic") or {}).get("domain")) or {}).get("display_name")
    return {
        "domain": domain,
        "source": "openalex-backfill",
        "source_id": w["id"].rsplit("/", 1)[-1],
        "doi": doi,
        "title": w.get("display_name") or "",
        "authors": authors,
        "abstract": abstract[:1500] if abstract else None,
        "date": w.get("publication_date"),
        "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
        "url": (w.get("primary_location") or {}).get("landing_page_url")
        or (("https://doi.org/" + doi) if doi else w["id"]),
        "cited_by": w.get("cited_by_count", 0),
        "open_access": (w.get("open_access") or {}).get("is_oa", False),
    }


def load_existing_keys():
    keys, titles = set(), set()
    for path in [STORE, ROOT / "research" / "data" / "papers.jsonl"]:
        if path.exists():
            with open(path, encoding="utf-8") as f:
                for line in f:
                    r = json.loads(line)
                    keys.add(r["key"])
                    titles.add(collect.title_key(r["title"]))
    return keys, titles


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="backfill a single seed author by name")
    ap.add_argument("--start", type=int, default=0, help="seed index to resume from")
    args = ap.parse_args()

    seed_authors, seed_insts = collect.load_seeds()
    seeds = json.loads((ROOT / "research" / "seeds.json").read_text())
    names = [a["name"] for a in seeds["authors"]]
    if args.only:
        names = [n for n in names if n.lower() == args.only.lower()]
    names = names[args.start:]

    keys, titles = load_existing_keys()
    today = date.today().isoformat()
    STORE.parent.mkdir(parents=True, exist_ok=True)
    review = open(REVIEW_LOG, "a", encoding="utf-8")
    added = 0

    with open(STORE, "a", encoding="utf-8") as out:
        for idx, name in enumerate(names):
            target = collect.norm_name(name)
            raw = fetch_author_works(name)
            verified, rejected = [], 0
            for w in raw:
                names_in_work = [
                    (a.get("author") or {}).get("display_name") or ""
                    for a in w.get("authorships", [])
                ]
                if any(collect.norm_name(n) == target for n in names_in_work):
                    verified.append(w)
                else:
                    rejected += 1
            if rejected:
                review.write(f"{today} {name}: dropped {rejected} fuzzy search hits\n")

            verified.sort(key=lambda w: -w.get("cited_by_count", 0))
            top_ids = {w["id"] for w in verified[:TOP_CITED_KEEP]}
            kept = []
            for w in verified:
                rec = to_record(w)
                if not rec["title"]:
                    continue
                text = " %s %s " % (rec["title"].lower(), (rec.get("abstract") or "").lower())
                econ_hits = sum(1 for t in collect.ECON_TERMS if t in text)
                # >=2 econ terms: one hit is usually a generic word ("task",
                # "skill") in an unrelated ML/science paper, not economics.
                on_topic = collect.keyword_score(text) > 0 and econ_hits >= 2
                if not on_topic and (
                    w["id"] not in top_ids
                    or (rec["domain"] and rec["domain"] not in OK_DOMAINS)
                ):
                    continue
                kept.append((rec, text, on_topic))
                if len(kept) >= MAX_PER_AUTHOR:
                    break

            n_new = 0
            for rec, text, on_topic in kept:
                key = collect.dedupe_key(rec)
                tkey = collect.title_key(rec["title"])
                if key in keys or tkey in titles:
                    continue
                matched = sorted(
                    {seed_authors[collect.norm_name(a["name"])] for a in rec["authors"]
                     if collect.norm_name(a["name"]) in seed_authors}
                )
                inst_text = " ".join(
                    i.lower() for a in rec["authors"] for i in a.get("institutions", [])
                )
                rec["theme"] = collect.classify_theme(text) if on_topic else "Other"
                rec["seed_authors"] = matched
                rec["seed_institutions"] = sorted(
                    {s for s in seed_insts if s and s in inst_text}
                )
                rec["score"] = collect.keyword_score(text) + 5 * len(matched)
                rec["key"] = key
                rec["collected"] = today
                keys.add(key)
                titles.add(tkey)
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n_new += 1
            out.flush()
            added += n_new
            print(f"[{args.start + idx + 1}/{args.start + len(names)}] {name}: "
                  f"{len(raw)} fetched, {len(verified)} verified, +{n_new} new")

    review.close()
    print(f"Backfill added {added} works (store: {STORE})")


if __name__ == "__main__":
    main()
