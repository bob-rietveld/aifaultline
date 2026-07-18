#!/usr/bin/env python3
"""Merge AI-written author bios into network/data/people.jsonl.

Input files contain JSON: a list of bio objects
  {"author_id", "name", "role_line", "bio_md", "links", "notable_works",
   "sources"}
where
  - author_id must be a node id in network/graph.json,
  - role_line is a factual one-liner (<= 80 chars, e.g. "Economist, MIT"),
  - bio_md is <= 120 words of documented facts only,
  - links is a list of {"kind": homepage|scholar|orcid|wikipedia|other, "url"},
  - notable_works items are {"paper_key": <key in works.jsonl/papers.jsonl>}
    or {"title", "url"},
  - sources is a NON-EMPTY list; every biographical claim must be traceable
    to one of {"paper_key"} | {"quote", "url"} | {"url", "title"}.

Validation is strict by design (defamation rule — see network/PLAN.md):
profiles carry documented facts with cited sources, never characterization,
sentiment, or inferred opinion. A modest deny-list rejects records whose
text contains characterization language; it is a backstop, not a substitute
for writing documented facts only.

The store is append-only and dated: re-merging an author_id appends a new
record (preserving the original `added` date) and the latest wins at read.

Usage: python3 network/scripts/merge_bios.py bios1.json [...]
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "network" / "data" / "people.jsonl"
GRAPH = ROOT / "network" / "graph.json"

LINK_KINDS = ["homepage", "scholar", "orcid", "wikipedia", "other"]
ROLE_LINE_MAX_CHARS = 80
BIO_MAX_WORDS = 120

# Characterization / sentiment deny-list (case-insensitive, word-boundary).
# Bios state documented facts ("author of work on X", "professor at Y"),
# never judgments about the person. Extend the list, don't bypass it.
DENY_TERMS = [
    "controversial", "brilliant", "notorious", "infamous", "famously",
    "famous", "legendary", "genius", "visionary", "renowned", "celebrated",
    "acclaimed", "influential", "eminent", "preeminent", "pioneering",
    "trailblazing", "groundbreaking", "world-class", "world-leading",
    "outspoken", "provocative", "polarizing", "discredited", "maverick",
    "guru", "luminary", "alarmist", "doomer", "optimist", "pessimist",
    "hype", "overrated", "underrated",
]
DENY_RE = re.compile(
    r"\b(" + "|".join(re.escape(t) for t in DENY_TERMS) + r")\b",
    re.IGNORECASE)


def known_paper_keys():
    keys = set()
    for path in [ROOT / "network" / "data" / "works.jsonl",
                 ROOT / "research" / "data" / "papers.jsonl"]:
        if path.exists():
            with open(path, encoding="utf-8") as f:
                for line in f:
                    keys.add(json.loads(line)["key"])
    return keys


def graph_node_ids():
    return {n["id"] for n in
            json.loads(GRAPH.read_text(encoding="utf-8"))["nodes"]}


def existing_added_dates():
    """author_id -> original `added` date, so re-merges preserve it."""
    added = {}
    if STORE.exists():
        with open(STORE, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    added.setdefault(rec["author_id"], rec.get("added"))
    return added


def http_url(u):
    return isinstance(u, str) and u.startswith("http")


def validate(rec, paper_keys, node_ids, errors):
    where = rec.get("author_id", "?")
    if rec.get("author_id") not in node_ids:
        errors.append(f"{where}: author_id not a node id in graph.json")
        return None
    if not (rec.get("name") or "").strip():
        errors.append(f"{where}: empty name")
        return None

    role = (rec.get("role_line") or "").strip()
    if not role:
        errors.append(f"{where}: empty role_line")
        return None
    if len(role) > ROLE_LINE_MAX_CHARS:
        errors.append(f"{where}: role_line over {ROLE_LINE_MAX_CHARS} chars "
                      f"({len(role)})")
        return None

    bio = (rec.get("bio_md") or "").strip()
    if not bio:
        errors.append(f"{where}: empty bio_md")
        return None
    n_words = len(bio.split())
    if n_words > BIO_MAX_WORDS:
        errors.append(f"{where}: bio_md over {BIO_MAX_WORDS} words ({n_words})")
        return None

    m = DENY_RE.search(role) or DENY_RE.search(bio)
    if m:
        errors.append(
            f"{where}: characterization language {m.group(0)!r} — bios must "
            f"be documented facts only, never characterization or sentiment "
            f"(see network/PLAN.md)")
        return None

    links = rec.get("links") or []
    for lk in links:
        if not isinstance(lk, dict) or lk.get("kind") not in LINK_KINDS:
            errors.append(f"{where}: link kind must be one of {LINK_KINDS}")
            return None
        if not http_url(lk.get("url")):
            errors.append(f"{where}: link needs an http(s) url")
            return None

    works = rec.get("notable_works") or []
    for w in works:
        if not isinstance(w, dict):
            errors.append(f"{where}: notable_works item must be an object")
            return None
        if "paper_key" in w:
            if w["paper_key"] not in paper_keys:
                errors.append(f"{where}: unknown paper_key {w['paper_key']!r}")
                return None
        elif not ((w.get("title") or "").strip() and http_url(w.get("url"))):
            errors.append(f"{where}: notable_works item needs paper_key "
                          f"or title+url")
            return None

    sources = rec.get("sources") or []
    if not sources:
        errors.append(f"{where}: sources must be non-empty — every "
                      f"biographical claim needs a cited source")
        return None
    for s in sources:
        if not isinstance(s, dict):
            errors.append(f"{where}: source item must be an object")
            return None
        if "paper_key" in s:
            if s["paper_key"] not in paper_keys:
                errors.append(f"{where}: unknown source paper_key "
                              f"{s['paper_key']!r}")
                return None
        elif "quote" in s:
            if not ((s.get("quote") or "").strip() and http_url(s.get("url"))):
                errors.append(f"{where}: quote source needs quote + url")
                return None
        elif not (http_url(s.get("url")) and (s.get("title") or "").strip()):
            errors.append(f"{where}: source item needs paper_key, "
                          f"quote+url, or url+title")
            return None

    return {
        "author_id": rec["author_id"],
        "name": rec["name"].strip(),
        "role_line": role,
        "bio_md": bio,
        "links": links,
        "notable_works": works,
        "sources": sources,
    }


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: merge_bios.py bios1.json [...]")
    paper_keys = known_paper_keys()
    node_ids = graph_node_ids()
    added_dates = existing_added_dates()
    today = date.today().isoformat()

    incoming, errors = [], []
    for arg in sys.argv[1:]:
        for rec in json.loads(Path(arg).read_text()):
            v = validate(rec, paper_keys, node_ids, errors)
            if v:
                v["added"] = added_dates.get(v["author_id"], today)
                v["updated"] = today
                v["ai_generated"] = True
                incoming.append(v)

    if errors:
        print(f"Rejected {len(errors)} records:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)

    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(STORE, "a", encoding="utf-8") as f:
        for rec in incoming:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"Appended {len(incoming)} bio records "
          f"({len(errors)} rejected) → {STORE.name}")
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
