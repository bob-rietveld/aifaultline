#!/usr/bin/env python3
"""Is this URL, DOI or paper already in the database? (Bob, 2026-11-01)

Looks a link, DOI, arXiv id or title up in every paper and news item the
collectors have stored (the private Convex stores, read with the deploy key)
and in the curated reference lists, and says where it stands:

  not seen     nothing matches: no collector or list has it
  on a list    on a reference list but not yet ingested (fetch_references.py)
  collected    in the store, held back, and why: not screened yet, a screen
               said "out" (with its reason), off-topic, low priority, no abstract
  published    on the site, with its page link

  python3 scripts/lookup.py https://institute.deepmind.com/essays/economic-policy-for-agi/
  python3 scripts/lookup.py 10.3386/w31161
  python3 scripts/lookup.py "Generative AI at Work"
  python3 scripts/lookup.py --json <query>    # machine-readable

Private: it prints the curation decision and screen reasons, which never go
on the site. The public counterpart (published items only) is GET
/api/lookup?q= and the MCP tool `lookup` on the Convex backend
(convex/lookup.ts), which use the same normalisation as norm_link() here.

To add a missing item: write a reference row {title, url, abstract (the
source's own words), date, authors} and ingest it as a screened pick, so it
still needs both scope screens to publish:
  python3 research/scripts/references.py add owner_picks <refs.json>
  python3 research/scripts/fetch_references.py owner_picks
"""
import argparse
import difflib
import importlib.util
import json
import re
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402
import debate  # noqa: E402

SITE = "https://aifaultline.com"
DROP_PARAMS = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|ref|ref_src|source|s|share|via)$")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.I)
ARXIV_RE = re.compile(r"^(?:arxiv:)?(\d{4}\.\d{4,5})(?:v\d+)?$", re.I)


def norm_doi(s):
    """'https://doi.org/10.3386/W31161' / 'doi:10.3386/w31161' -> '10.3386/w31161'."""
    m = DOI_RE.search(urllib.parse.unquote(s or ""))
    return m.group(1).rstrip(".,;)/").lower() if m else None


def norm_link(s):
    """One comparable form of a link: no scheme, no www., no fragment, no
    tracking parameters, no trailing slash; DOIs and arXiv ids reduced to
    'doi:<doi>' / 'arxiv:<id>' whatever page or PDF they point at. Must match
    convex/lookup.ts: normLink()."""
    s = (s or "").strip()
    if not s:
        return None
    m = ARXIV_RE.match(s)
    if m:
        return f"arxiv:{m.group(1)}"
    if not re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I):
        if re.match(r"^(doi:)?10\.\d{4,9}/", s, re.I):
            return f"doi:{norm_doi(s)}"
        if not re.match(r"^[\w-]+(\.[\w-]+)+(/|$)", s):
            return None  # not a link (a title)
        s = "https://" + s
    u = urllib.parse.urlsplit(s)
    host = (u.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = re.sub(r"/+$", "", u.path or "")
    if host in ("doi.org", "dx.doi.org") and norm_doi(path.lstrip("/")):
        return f"doi:{norm_doi(path.lstrip('/'))}"
    if host == "arxiv.org" or host.endswith(".arxiv.org"):
        m = re.match(r"^/(?:abs|pdf|html)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?$", path, re.I)
        if m:
            return f"arxiv:{m.group(1)}"
    q = urllib.parse.parse_qsl(u.query, keep_blank_values=True)
    q = sorted((k, v) for k, v in q if not DROP_PARAMS.match(k.lower()))
    query = ("?" + urllib.parse.urlencode(q)) if q else ""
    return f"{host}{path.lower()}{query}"


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def record_links(r):
    """Every normalised link a stored record answers to."""
    out = set()
    for f in ("url", "source_id", "pdf_url", "landing_url"):
        v = r.get(f)
        if isinstance(v, str) and (v.startswith("http") or ARXIV_RE.match(v)):
            n = norm_link(v)
            if n:
                out.add(n)
    for f in ("doi", "arxiv"):
        v = r.get(f)
        if v:
            n = norm_link(str(v)) if f == "arxiv" else (f"doi:{norm_doi(v)}" if norm_doi(v) else None)
            if n:
                out.add(n)
    for n in list(out):  # arXiv's own DOIs (10.48550/arxiv.<id>) are arXiv ids too
        m = re.match(r"^doi:10\.48550/arxiv\.(\d{4}\.\d{4,5})", n)
        if m:
            out.add(f"arxiv:{m.group(1)}")
    return out


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def match(query, records):
    """(how, record) pairs for records matching the query: exact link/DOI first,
    then exact title, then close titles."""
    link = norm_link(query)
    if link:
        hits = [("link", r) for r in records if link in record_links(r)]
        if hits or not link.startswith("doi:"):
            return hits
    t = norm_title(query)
    if len(t) < 4:
        return []
    hits = [("title", r) for r in records if norm_title(r.get("title")) == t]
    if hits:
        return hits
    scored = []
    for r in records:
        rt = norm_title(r.get("title"))
        if not rt:
            continue
        ratio = difflib.SequenceMatcher(None, t, rt).ratio()
        if ratio >= 0.8 or (len(t) >= 12 and t in rt):
            scored.append((ratio, r))
    scored.sort(key=lambda x: -x[0])
    return [("similar title", r) for _, r in scored[:5]]


def paper_status(p, paper_assess, ctx, screens, jev):
    a = paper_assess.assess_paper(p, ctx)
    pub = paper_assess.is_published(p, a, ctx["cited"])
    sc, jv = screens.get(p["key"]), jev.get(p["key"])
    why = []
    if not pub:
        if a["decision"] == "off-topic":
            why.append("a scope screen said out (unrelated to the five debate questions)")
        elif a["decision"] not in paper_assess.PUBLISH_DECISIONS:
            why.append({"needs-review": "no abstract to judge it by"}.get(
                a["decision"], f"the curation model rates it {a['decision']}"))
        if not sc:
            why.append("the Claude screen has not read it yet (next daily run)")
        if not jv:
            why.append("Jev has not read it yet (next sync)")
    slug = re.sub(r"[^a-z0-9]+", "-", p["key"].lower()).strip("-")[:80]
    return {
        "kind": "paper", "key": p["key"], "title": p.get("title"),
        "source": p.get("source"), "venue": p.get("venue"), "date": p.get("date"),
        "collected": p.get("collected"), "url": p.get("url"),
        "status": "published" if pub else "held",
        "page": f"{SITE}/research/p/{slug}/" if pub else None,
        "decision": a["decision"], "why_held": why or None,
        "claude_screen": sc and {k: sc.get(k) for k in ("verdict", "questions", "reason", "updated", "added")},
        "jev_screen": jv and {k: jv.get(k) for k in ("verdict", "questions", "screened")},
        "found_via": p.get("found_via") or p.get("curated"),
    }


def news_status(n, news_assess, screens):
    a = news_assess.assess_article(n, screens)
    sc, jv = screens["screen"].get(n["key"]), screens["jev"].get(n["key"])
    why = []
    if a["decision"] != "publish":
        if a.get("veto"):
            why.append(a["veto"])
        elif a["model_decision"] != "publish":
            why.append("the news model holds it (relevance, source, evidence, tone)")
        if not sc:
            why.append("the Claude screen has not read it yet")
        if not jv:
            why.append("Jev has not read it yet")
    return {
        "kind": n.get("kind") or "article", "key": n["key"], "title": n.get("title"),
        "outlet": n.get("outlet"), "date": n.get("date"), "collected": n.get("collected"),
        "url": n.get("url"),
        "status": "published" if a["decision"] == "publish" else "held",
        "page": f"{SITE}/news/" if a["decision"] == "publish" else None,
        "why_held": why or None,
        "claude_screen": sc and {k: sc.get(k) for k in ("verdict", "questions", "reason")},
        "jev_screen": jv and {k: jv.get(k) for k in ("verdict", "questions")},
    }


def lookup(query):
    paper_assess = _module("paper_assess", ROOT / "research" / "scripts" / "assess.py")
    news_assess = _module("news_assess", ROOT / "news" / "scripts" / "assess.py")
    papers = paper_assess.load_papers()
    news = news_assess.load()
    out = []
    p_hits = match(query, papers)
    if p_hits:
        ctx = paper_assess.load_context()
        screens, jev = ctx["screens"], ctx["jev"]
        for how, p in p_hits:
            out.append({"matched_on": how, **paper_status(p, paper_assess, ctx, screens, jev)})
    n_hits = match(query, news)
    if n_hits:
        screens = news_assess.load_screens()
        for how, n in n_hits:
            out.append({"matched_on": how, **news_status(n, news_assess, screens)})
    if not out:
        refs = datastore.read_jsonl(ROOT / "research" / "data" / "references.jsonl")
        latest = {r["ref_id"]: r for r in refs}
        for how, r in match(query, list(latest.values())):
            out.append({"matched_on": how, "kind": "reference", "status": "on a list",
                        "list": r.get("list"), "title": r.get("title"), "url": r.get("url"),
                        "why_held": [f"on the {r.get('list')} list, not ingested yet: "
                                     f"run research/scripts/fetch_references.py {r.get('list')}"]})
    return {"query": query, "normalised": norm_link(query) or norm_title(query),
            "found": bool(out), "matches": out}


def show(res):
    print(f"Lookup: {res['query']}\n  (as {res['normalised']})\n")
    if not res["found"]:
        print("NOT SEEN: no paper, news item or reference list has it.\n"
              "To add it, see `python3 scripts/lookup.py --help`.")
        return
    for m in res["matches"]:
        status = m["status"].upper()
        print(f"{status:10} [{m['kind']}] {m.get('title')}")
        print(f"           matched on {m['matched_on']}; key {m.get('key', '-')}")
        meta = [m.get("venue") or m.get("outlet"), m.get("date") and f"dated {m['date']}",
                m.get("collected") and f"collected {m['collected']}",
                m.get("found_via") and f"via {m['found_via']}"]
        print("           " + ", ".join(x for x in meta if x))
        if m.get("page"):
            print(f"           on the site: {m['page']}")
        if m.get("decision"):
            print(f"           curation decision: {m['decision']}")
        for label, s in (("Claude screen", m.get("claude_screen")), ("Jev screen", m.get("jev_screen"))):
            if s:
                qs = ", ".join(s.get("questions") or []) or "no question"
                print(f"           {label}: {s.get('verdict')} ({qs})"
                      + (f": {s['reason']}" if label == "Claude screen" and s.get("reason") else ""))
        for w in m.get("why_held") or []:
            print(f"           held: {w}")
        print()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query", nargs="+", help="URL, DOI, arXiv id or title")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    res = lookup(" ".join(args.query))
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        show(res)


if __name__ == "__main__":
    main()
