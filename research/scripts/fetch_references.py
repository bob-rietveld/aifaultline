#!/usr/bin/env python3
"""Backfill a curated reference list into the paper database.

Reads a reference list from the Convex store (research/scripts/references.py,
store research/data/references.jsonl), looks each
work up on OpenAlex — by DOI when given, else by title search with a
first-author/year sanity check, else by arXiv id — and appends the records
to research/data/papers.jsonl in the collector's schema. Works that no
scholarly index carries (consultancy reports, bank research notes) are
stored as `source: "manual"` records built from the reference entry itself.

Curated references bypass the relevance-score gate (`force=True`): a work
cited by a paper we track is in scope by definition. Records are tagged
with `curated: <list name>` so they can be told apart from collector finds.

Reader picks (SCREENED_LISTS: `refader`, links Bob saves in his Refader
bookmark manager, added 2026-10-23) skip the score gate on ingest too, but
are tagged `found_via: <list>` instead of `curated`, so they still need both
debate-scope screens (Claude and Jev) to publish, like any collector find.
`owner_picks` (2026-11-01) works the same way for links Bob asks a session to
add after scripts/lookup.py found them missing, and `newsletters` (2026-11-01)
for links in the newsletters the project subscribes to at sources@
(research/scripts/inbox.py), tagged with the newsletter in `found_in`, and
`x_accounts` (2026-11-28) for links posted by the X accounts the guide follows
(research/scripts/x_source.py), tagged with the account in `found_in`.

Usage:
  python3 research/scripts/references.py add ai_growth_forecasts <refs.json>  # new entries
  python3 research/scripts/fetch_references.py ai_growth_forecasts

Dedupe follows collect.py exactly (DOI key + normalized-title key), so
re-running is safe and never duplicates or overwrites.
"""
import argparse
import sys
import time
import urllib.parse
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect import (  # noqa: E402
    STORE, datastore, dedupe_key, fetch, invert_abstract, load_seeds, load_store,
    norm_name, norm_title, score_and_enrich, title_key,
)
import references  # noqa: E402

# lists whose works must still pass the scope screens before they publish
SCREENED_LISTS = {"refader", "owner_picks", "newsletters", "x_accounts"}


def openalex_to_record(w):
    """Convert an OpenAlex work into the collector's record shape."""
    authors = [
        {
            "name": (a.get("author") or {}).get("display_name") or "?",
            "institutions": [i["display_name"] for i in a.get("institutions", [])],
        }
        for a in w.get("authorships", [])[:12]
    ]
    doi = (w.get("doi") or "").replace("https://doi.org/", "") or None
    return {
        "source": "openalex",
        "source_id": w["id"].rsplit("/", 1)[-1],
        "doi": doi,
        "title": w.get("display_name") or "",
        "authors": authors,
        "abstract": invert_abstract(w.get("abstract_inverted_index")),
        "date": w.get("publication_date"),
        "venue": ((w.get("primary_location") or {}).get("source") or {}).get(
            "display_name"
        ),
        "url": (w.get("primary_location") or {}).get("landing_page_url")
        or w.get("doi")
        or w["id"],
        "cited_by": w.get("cited_by_count", 0),
        "open_access": (w.get("open_access") or {}).get("is_oa", False),
    }


def title_matches(ref_title, cand_title):
    a, b = norm_title(ref_title), norm_title(cand_title)
    return a == b or a.startswith(b) or b.startswith(a)


def author_matches(ref, w):
    fam = norm_name(ref.get("first_author", "")).split()[-1] if ref.get("first_author") else ""
    if not fam:
        return True
    return any(
        fam in norm_name((a.get("author") or {}).get("display_name") or "")
        for a in w.get("authorships", [])
    )


def lookup_openalex(ref):
    """Best OpenAlex work for a reference, or None."""
    if ref.get("doi"):
        w = fetch("https://api.openalex.org/works/doi:" + urllib.parse.quote(ref["doi"]))
        if w and title_matches(ref["title"], w.get("display_name") or ""):
            return w
        print(f"  ! DOI lookup failed or title mismatch for {ref['doi']}", file=sys.stderr)
    if ref.get("arxiv"):
        w = fetch(
            "https://api.openalex.org/works/doi:"
            + urllib.parse.quote(f"10.48550/arXiv.{ref['arxiv']}")
        )
        if w and title_matches(ref["title"], w.get("display_name") or ""):
            return w
    # title search: filter syntax reserves ',' and ':', so query on a cleaned title
    q = ref["title"].replace(",", " ").replace(":", " ")
    data = fetch(
        "https://api.openalex.org/works?filter="
        + urllib.parse.quote(f"title.search:{q}")
        + "&per-page=25"
    )
    cands = [
        w for w in (data or {}).get("results", [])
        if title_matches(ref["title"], w.get("display_name") or "") and author_matches(ref, w)
    ]
    if ref.get("year"):
        cands = [w for w in cands
                 if abs((w.get("publication_year") or ref["year"]) - ref["year"]) <= 2]
    # prefer the canonical (most-cited) version among matching candidates
    return max(cands, key=lambda w: w.get("cited_by_count", 0)) if cands else None


def manual_record(ref):
    return {
        "source": "manual",
        "source_id": None,
        "doi": ref.get("doi"),
        "title": ref["title"],
        "authors": [{"name": n, "institutions": []}
                    for n in ref.get("authors", [ref.get("first_author", "?")])],
        # a manual record may carry the source's own summary words, so it can
        # be summarized and appraised like any abstract-bearing paper
        "abstract": ref.get("abstract"),
        "date": ref.get("date") or (f"{ref['year']}-01-01" if ref.get("year") else None),
        "venue": ref.get("venue_hint"),
        "url": ref.get("url")
        or (f"https://arxiv.org/abs/{ref['arxiv']}" if ref.get("arxiv") else None)
        or "https://scholar.google.com/scholar?q=" + urllib.parse.quote(ref["title"]),
        "cited_by": 0,
        "open_access": False,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("list", help=f"reference list name (one of {', '.join(references.lists()) or 'none yet'})")
    args = ap.parse_args()

    refs = references.load(args.list)
    if not refs:
        raise SystemExit(f"no reference list {args.list!r} in the store")
    store, titles = load_store()
    seed_authors, seed_insts = load_seeds()
    today = date.today().isoformat()

    added = skipped = 0
    rows = []
    for ref in refs:
        if title_key(ref["title"]) in titles:  # known title: skip the lookup
            print(f"have    {ref['title'][:70]}")
            skipped += 1
            continue
        w = lookup_openalex(ref)
        rec = openalex_to_record(w) if w else manual_record(ref)
        via = rec["source"]
        key = dedupe_key(rec)
        tkey = title_key(rec["title"])
        if key in store or tkey in titles or title_key(ref["title"]) in titles:
            print(f"have    [{via}] {ref['title'][:70]}")
            skipped += 1
            continue
        rec = score_and_enrich(rec, seed_authors, seed_insts, force=True)
        rec["key"] = key
        rec["collected"] = today
        rec["summary"] = None
        if args.list in SCREENED_LISTS:
            rec["found_via"] = args.list
            if ref.get("found_in"):
                rec["found_in"] = ref["found_in"]
        else:
            rec["curated"] = args.list
        store[key] = rec
        titles.add(tkey)
        titles.add(title_key(ref["title"]))
        rows.append(rec)
        print(f"added   [{via}] {ref['title'][:70]}")
        added += 1
        time.sleep(1)
    datastore.append_jsonl(STORE, rows)

    print(f"\n{added} added, {skipped} already present (store total: {len(store)})")


if __name__ == "__main__":
    main()
