#!/usr/bin/env python3
"""Mirror the site's published content into the Convex backend.

Stdlib only. The pipeline stores live in Convex's private store tables
(scripts/store.py, read here with the deploy key); this script copies into
the public tables exactly what the
site shows — the records that pass the publish gates, without any score —
so search, the /api routes and the MCP server answer from the same set.

  python3 scripts/convex_sync.py            # sync (needs CONVEX_SITE_URL, SYNC_SECRET)
  python3 scripts/convex_sync.py --dry-run  # build the records, print counts, send nothing
  python3 scripts/convex_sync.py --dump DIR # also write each table's records as JSON
  python3 scripts/convex_sync.py --mirror-only   # only the public tables (no Jev, Clairic
                                                 #   or decision posts; for testing on dev)
  python3 scripts/convex_sync.py --pages _site   # after the build: every page's markdown
                                                 #   copy (site/agent_md.py) into pageDocs

The public tables hold everything the site publishes, so Ask the guide and
the MCP server can reach it (2026-11-09, Bob: "all data to live in Convex"):
papers (with their coded findings, assumptions and source standing), news,
researcher profiles, the debate claims, the letter, the AI economic
indicators (series, the canary lines the dashboards draw, the transformation
test) and, from the built site, the text of every page (`pageDocs`).

Records that drop out of the publish set are unpublished on the Convex side,
never deleted. Re-running is safe: every record is an upsert by key.
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "site"))
import build  # noqa: E402  (reuses the site's loaders, slugs and publish gates)
sys.path.insert(0, str(ROOT / "scripts"))
import lookup  # noqa: E402  (each item's normalised links, for /api/lookup)
sys.path.insert(0, str(ROOT / "network" / "scripts"))
from build_network import CLAIMS as CLAIM_STATEMENTS  # noqa: E402
sys.path.insert(0, str(ROOT / "research" / "scripts"))
import references  # noqa: E402  (the curated reference lists: full-text excerpts for Clairic)
import datapoints  # noqa: E402  (the per-paper numbers behind the question-page charts)
import viewpoints  # noqa: E402  (site/: forecaster groups and gain/loss direction)
import source_rank  # noqa: E402  (where each paper appeared: public journal rankings)
import assumptions as assumptions_mod  # noqa: E402  (each paper's coded assumptions)
import arguments as arguments_mod  # noqa: E402  (the main-argument lists, for Jev's reading)
import indicators as indicators_site  # noqa: E402  (site/indicators.py: series names, canary lines)

CHUNK = 50

# fields the site never shows (collector relevance score, seed matching
# internals); the Convex ingest also refuses any record carrying a score
DROP_PAPER = {"score", "seed_authors", "seed_institutions", "nber_new"}
DROP_ARTICLE = {"score"}


def text(*parts):
    out = []
    for p in parts:
        if isinstance(p, (list, tuple)):
            out.extend(str(x) for x in p if x)
        elif p:
            out.append(str(p))
    return "\n".join(out)


def feed_fields(papers, news):
    """Each published item's source, category and debate questions, exactly as
    /sources/ groups them; the RSS feeds (convex/feeds.ts) filter on these."""
    pub_p = build.assess.published_keys(papers)
    pub_n = build.news_assess.published_keys(news)
    srcs = build.item_sources([p for p in papers if p.get("key") in pub_p],
                              [a for a in news if a.get("key") in pub_n])
    qs = build.item_questions()
    return {item: {"source_name": name, "source_slug": slug, "source_category": cat,
                   "questions": qs.get(item, [])}
            for item, (name, slug, cat) in srcs.items()}


POINT_FIELDS = datapoints.POINT_FIELDS + ("subgroup",)


def point_fields(papers):
    """paper key -> the numbers the question pages chart for it (validated, each
    with its verbatim quote), plus who made the estimate and whether it shows a
    productivity gain, exactly as site/viewpoints.py draws them. Ask the guide
    (convex/ask.ts) builds its tables and charts from these, never from the
    model's own numbers."""
    recs = datapoints.all_records(papers)
    refs = viewpoints.forecast_refs(papers)
    out = {}
    for p in papers:
        rec = recs.get(p.get("key"))
        if not rec:
            continue
        ref = refs.get(p["key"])
        pts = []
        for x in rec.get("points") or []:
            y = {k: x[k] for k in POINT_FIELDS if x.get(k) is not None}
            y["group"] = viewpoints.forecaster(p, ref, x)
            y["direction"] = viewpoints.direction(x)
            pts.append(y)
        if pts:
            out[p["key"]] = pts
    return out


def paper_extras(papers):
    """paper key -> what the paper pages say about where a paper sits in the
    debate: its finding on each question as Jev coded it (the "papers by
    side" and "reaches a different conclusion" blocks), its coded
    assumptions with their verbatim quotes ("Why they disagree") and where it
    appeared (source standing, from public rankings; never a curation
    score, so the field is not called a tier)."""
    stances = build.latest_by(build.load_optional_jsonl(
        ROOT / "research" / "data" / "paper_stances.jsonl"), "key")
    try:
        coded = assumptions_mod.coded()
    except Exception as e:  # noqa: BLE001  (no assumption stores: leave them out)
        print(f"convex_sync: assumptions unavailable ({e})", file=sys.stderr)
        coded = {}
    try:
        ranks = source_rank.load_ranks()
    except Exception:  # noqa: BLE001  (no RePEc snapshot: curated lists only)
        ranks = source_rank.load_ranks([])
    out = {}
    for p in papers:
        key = p.get("key")
        if not key:
            continue
        x = {}
        st = (stances.get(key) or {}).get("stances") or {}
        found = {q: v.get("stance") for q, v in st.items()
                 if isinstance(v, dict) and v.get("stance") in ("supports", "mixed", "contradicts")}
        if found:
            x["findings"] = found
        drivers = []
        for d, a in sorted((coded.get(key) or {}).items()):
            spec = assumptions_mod.DRIVERS.get(d) or {}
            drivers.append({k: v for k, v in {
                "driver": d, "question": spec.get("question"), "value": a.get("value"),
                "meaning": (spec.get("values") or {}).get(a.get("value")),
                "quote": a.get("quote"), "read_by": "AI model" if a.get("by") == "jev" else "checked quote",
            }.items() if v})
        if drivers:
            x["assumptions"] = drivers
        tier, basis = source_rank.standing(p, ranks)
        x["source_standing"] = {"label": source_rank.label(tier), "basis": basis or None}
        out[key] = x
    return out


def paper_records(papers, slugs, explainers, feeds=None, points=None):
    published = build.assess.published_keys(papers)
    extras = paper_extras([p for p in papers if p.get("key") in published])
    out = []
    for p in papers:
        key = p.get("key")
        if not key or key not in published:
            continue
        data = {k: v for k, v in p.items() if k not in DROP_PAPER}
        data.update((feeds or {}).get(("paper", key), {}))
        data.update(extras.get(key) or {})
        if (points or {}).get(key):
            data["points"] = points[key]
        ex = explainers.get(key)
        if ex:
            data["explainer"] = {k: ex.get(k) for k in
                                 ("question", "approach", "findings", "limitations", "method_type")}
        authors = [a.get("name") for a in p.get("authors") or [] if a.get("name")]
        rec = {
            "key": key, "slug": slugs[key], "title": p.get("title") or key,
            "year": build.paper_year(p.get("date")), "theme": p.get("theme") or None,
            "data": data,
            "links": sorted(lookup.record_links(p)),
            "searchText": text(p.get("title"), authors, p.get("venue"), p.get("theme"),
                               p.get("summary"), p.get("abstract"),
                               ex and ex.get("question"), ex and ex.get("findings")),
        }
        out.append({k: v for k, v in rec.items() if v is not None})
    return out


def article_records(news, feeds=None):
    published = build.news_assess.published_keys(news)
    out = []
    for a in news:
        key = a.get("key")
        if not key or key not in published:
            continue
        rec = {
            "key": key, "title": a.get("title") or key, "kind": a.get("kind") or "article",
            "topic": a.get("topic") or None, "region": a.get("region") or None,
            "date": (a.get("date") or "")[:10] or None,
            "data": {**{k: v for k, v in a.items() if k not in DROP_ARTICLE},
                     **(feeds or {}).get(("news", key), {})},
            "links": sorted(lookup.record_links(a)),
            "searchText": text(a.get("title"), a.get("outlet"), a.get("show"), a.get("topic"),
                               a.get("region"), a.get("summary"), a.get("description"),
                               a.get("people")),
        }
        out.append({k: v for k, v in rec.items() if v is not None})
    return out


def decision_records(papers, news):
    """Every collected paper's and news item's in/out call, for the private
    Convex `decisions` table (the record of each curation decision; no
    scores — only the decision, the relevance screen and its reason)."""
    ctx = build.assess.load_context()
    out = []
    for p in papers:
        a = build.assess.assess_paper(p, ctx)
        screen = ctx["screens"].get(p["key"]) or {}
        out.append({
            "kind": "paper", "key": p["key"], "title": p.get("title") or p["key"],
            "published": build.assess.is_published(p, a, ctx["cited"]),
            "decision": a["decision"], "modelDecision": a["model_decision"],
            "screen": screen.get("verdict"), "reason": screen.get("reason"),
            "questions": screen.get("questions"), "basis": a["basis"]})
    screens = build.news_assess.load_screens()
    for n in news:
        a = build.news_assess.assess_article(n, screens)
        screen = screens["screen"].get(n["key"]) or {}
        out.append({
            "kind": "article", "key": n["key"], "title": n.get("title") or n["key"],
            "published": a["decision"] == "publish", "decision": a["decision"],
            "modelDecision": a["model_decision"], "screen": screen.get("verdict"),
            "questions": screen.get("questions"),
            "reason": a.get("veto") or screen.get("reason")})
    return [{k: v for k, v in r.items() if v is not None} for r in out]


def cite(items, refs):
    """Add the title and link the site prints next to each cited paper key
    (render_sources in site/build.py), so API readers need no second lookup.
    `published` says whether /api/papers/<paper_key> has the full record."""
    out = []
    for s in items or []:
        p = refs.get(s.get("paper_key")) if isinstance(s, dict) else None
        if p:
            s = {**s, "title": p["title"], "url": p["url"], "published": p["published"]}
        out.append(s)
    return out


def stance_out(r, refs):
    return {"claim": r.get("claim"), "stance": r.get("stance"), "confidence": r.get("confidence"),
            "rationale": r.get("rationale"), "evidence": cite(r.get("evidence"), refs),
            "classified": r.get("classified")}


def people_records(people, stance_latest, refs, graph=None):
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
    by_author = {}
    for (aid, _claim), r in stance_latest.items():
        if r.get("stance") in build.STANCE_ORDER:
            by_author.setdefault(aid, []).append(stance_out(r, refs))
    out = []
    for aid, p in people.items():
        if not aid:
            continue
        stances = sorted(by_author.get(aid, []), key=lambda s: build.CLAIMS_ORDER.index(s["claim"])
                         if s["claim"] in build.CLAIMS_ORDER else 99)
        data = {k: p.get(k) for k in ("role_line", "bio_md", "links", "notable_works",
                                      "sources", "updated")}
        data["stances"] = stances
        data["sources"] = cite(data["sources"], refs)
        n = nodes.get(aid) or {}
        if n:
            # the co-authorship map's facts about this researcher (network stats)
            data["network"] = {k: v for k, v in {
                "field": n.get("field"), "coauthors_on_map": n.get("degree"),
                "steps_from_centre": n.get("steps"), "influence_rank": n.get("pr_rank"),
                "bridge_rank": n.get("bt_rank"), "of_researchers": len(nodes),
            }.items() if v is not None}
        out.append({
            "personId": aid, "name": p.get("name") or aid, "data": data,
            "searchText": text(p.get("name"), p.get("role_line"), p.get("bio_md"),
                               [w.get("title") if isinstance(w, dict) else w
                                for w in p.get("notable_works") or []]),
        })
    return out


def claim_records(claim_notes, stance_latest, graph, refs):
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
    n_nodes = (graph or {}).get("stats", {}).get("nodes", len(nodes))
    out = []
    for i, claim in enumerate(build.CLAIMS_ORDER):
        coded = []
        counts = {s: 0 for s in build.STANCE_ORDER}
        for (aid, cl), r in stance_latest.items():
            if cl != claim or r.get("stance") not in counts:
                continue
            counts[r["stance"]] += 1
            coded.append({"id": aid, "name": nodes.get(aid, {}).get("name") or aid,
                          **stance_out(r, refs)})
        coded.sort(key=lambda c: (build.STANCE_ORDER.index(c["stance"]), c["name"]))
        note = claim_notes.get(claim) or {}
        note_out = {k: note.get(k) for k in ("summary_md", "agree_md", "disagree_md",
                                             "open_questions_md", "sources", "updated")} if note else None
        out.append({
            "claim": claim, "title": build.CLAIM_QUESTIONS[claim],
            "data": {
                "order": i, "statement": CLAIM_STATEMENTS.get(claim),
                "stance_counts": {**counts, "coded": len(coded), "of_researchers": n_nodes},
                "note": note_out, "coded_authors": coded,
            },
            "searchText": text(build.CLAIM_QUESTIONS[claim], CLAIM_STATEMENTS.get(claim),
                               note.get("summary_md"), note.get("agree_md"),
                               note.get("disagree_md"), note.get("open_questions_md")),
        })
    return out


def page_records():
    letter = ROOT / "content" / "letter.md"
    out = []
    if letter.exists():
        md = letter.read_text(encoding="utf-8")
        out.append({"name": "letter", "searchText": md,
                    "data": {"title": "We Must Act Now: A Statement on AI's Transformation of the Economy",
                             "source_url": "https://wemustactnow.ai", "markdown": md,
                             "labels": ["The summary section is AI-written and labeled as such"]}})
    return out


INDICATOR_PAGE = (("lfs.", "canaries"), ("occ.", "canaries"), ("jobs.", "canaries"),
                  ("canary_tier.", "canaries"), ("genai", "adoption"), ("firms.", "adoption"),
                  ("ai_postings", "adoption"), ("surplus_", "surplus"))
AGE_LABEL = {"Y15-24": "15-24", "Y25-29": "25-29", "Y30-59": "30-59"}
TIER_LABEL = {"high": "most exposed third of occupations", "middle": "middle third of occupations",
              "low": "least exposed third of occupations"}


def site_url():
    return build._url_env("SITE_URL", "https://aifaultline.com").rstrip("/")


def indicator_page(measure):
    page = next((pg for pre, pg in INDICATOR_PAGE if measure.startswith(pre)), "transformation")
    return f"{site_url()}/indicators/{page}/"


def series_detail(measure):
    """The plain words for a series' codes (technology, use, group, industry,
    occupation, age), from the dashboards' own label lists."""
    part = measure.split(".")
    I = indicators_site  # noqa: E741,N806
    lookup = {**dict(I.FIRM_TECH), "E_AI_TANY": "at least one AI technology", **dict(I.GENAI_USES),
              **{k: f"aged {v}" if v[0].isdigit() else v for k, v in I.GENAI_GROUPS}, "IND_TOTAL": "aged 16-74",
              **I.ISCO_NAMES, **dict(I.SPOTLIGHT)}
    if part[0] == "jobs" and len(part) == 3:
        ind = dict(I.INDUSTRIES).get(part[1], part[1])
        return f"{ind}, " + ("all ages" if part[2] == "all" else f"aged {part[2]}")
    if part[0] == "lfs" and len(part) == 3:
        return f"{I.ISCO_NAMES.get(part[1], part[1])}, aged {part[2][1:]}"
    words = [lookup.get(x) for x in part[1:]]
    return ", ".join(w for w in words if w) if any(words) else ""


def indicator_records():
    """The AI economic indicators (site/indicators.py, /indicators/): every
    published series with its observations, the NL and EU canary lines the
    dashboards draw (employment by age and exposure, late 2022 = 100), and
    the latest transformation-test result per indicator and region. Stanford's
    own US series stay out, as in the downloads (their licence)."""
    data = indicators_site.load()
    if not data["series"]:
        return []
    out = []
    geo_name = lambda g: indicators_site.GEO_NAMES.get(g) or indicators_site.COUNTRY_NAMES.get(g) or g  # noqa: E731
    for sid in sorted(data["series"]):
        if not indicators_site.publishable(sid):
            continue
        geo, measure, what, src = indicators_site.describe(sid)
        what = what.replace(" (indicator.group)", "")
        detail = series_detail(measure)
        what = f"{what}: {detail}" if detail and what else (what or detail)
        obs = data["series"][sid]
        periods = indicators_site.ordered(obs)
        if not periods:
            continue
        out.append({
            "key": sid, "kind": "series", "geo": geo, "title": f"{what or measure} ({geo_name(geo)})",
            "data": {"geo_name": geo_name(geo), "measure": measure, "description": what, "source": src,
                     "url": indicator_page(measure),
                     "observations": [{"period": p, "value": obs[p]} for p in periods]},
            "searchText": text(geo_name(geo), geo, measure.replace(".", " "), what, src),
        })
    tiers, _ = indicators_site.exposure_tiers(data["exposure"])
    for geo in ("NL", "EU"):
        for age in AGE_LABEL:
            lines = indicators_site.tier_lines(data["series"], geo, age, tiers)
            for tier, line in lines.items():
                periods = indicators_site.ordered(line)
                if not periods:
                    continue
                title = (f"Employees aged {AGE_LABEL[age]} in the {TIER_LABEL[tier]} by generative AI "
                         f"exposure, index late 2022 = 100 ({geo_name(geo)})")
                out.append({
                    "key": f"{geo}.canary_tier.{age}.{tier}", "kind": "canary", "geo": geo, "title": title,
                    "data": {"geo_name": geo_name(geo), "measure": f"canary_tier.{age}.{tier}",
                             "description": title, "age": AGE_LABEL[age], "exposure_group": tier,
                             "groups": [indicators_site.ISCO_NAMES.get(g, g) for g in tiers[tier]],
                             "source": "Eurostat lfsq_eegais, 4-quarter average; exposure thirds from the "
                                       "ILO (2025) generative AI exposure index",
                             "url": indicator_page("canary_tier."),
                             "observations": [{"period": p, "value": round(line[p], 1)} for p in periods]},
                    "searchText": text(geo_name(geo), title, "canaries young workers employment exposure"),
                })
    latest = {}
    for r in data["evidence"]:
        k = (r["indicator"], r["geo"])
        if k not in latest or indicators_site.t_of(r["period"]) > indicators_site.t_of(latest[k]["period"]):
            latest[k] = r
    for (ind, geo), r in sorted(latest.items()):
        spec = indicators_site.evidence.BY_ID.get(ind) or {}
        name = spec.get("name") or ind
        cat = r.get("category")
        out.append({
            "key": f"evidence.{ind}.{geo}", "kind": "evidence", "geo": geo,
            "title": f"Transformation test: {name} ({geo_name(geo)})",
            "data": {"geo_name": geo_name(geo), "indicator": ind, "name": name, "group": spec.get("group"),
                     "period": r["period"], "value": r["value"],
                     "expected_range": {"p20": r.get("p20"), "p50": r.get("p50"), "p80": r.get("p80"),
                                        "p95": r.get("p95")},
                     "percentile": r.get("pct"), "category": cat,
                     "category_label": indicators_site.CAT_LABEL.get(cat, cat),
                     "method": "Stanford DEL transformation test: linear trend + AR(p) fitted on "
                               f"{r.get('fit') or '1995-2019'}, bootstrapped; contradictory at or below the "
                               "20th percentile, mild 80th-95th, strong at or above the 95th",
                     "url": indicator_page("evidence")},
            "searchText": text(geo_name(geo), name, spec.get("group"), "transformation test evidence", cat),
        })
    return out


def page_doc_records(site_dir):
    """Every page's markdown copy (site/agent_md.py) split into sections of
    at most ~3,500 characters, so Ask and the MCP server can find and quote
    any page: question pages (why they disagree, who says what), Essentials,
    profiles and light author pages, sources, the indicator dashboards, the
    network. Paper pages are left out: the paper records carry the same."""
    site_dir = Path(site_dir)
    out = []
    for md in sorted(site_dir.rglob("index.md")):
        rel = md.parent.relative_to(site_dir).as_posix()
        path = "/" if rel == "." else f"/{rel}/"
        if path.startswith(("/research/p/", "/search/")):
            continue
        raw = md.read_text(encoding="utf-8")
        meta, body = {}, raw
        if raw.startswith("---\n"):
            head, _, body = raw[4:].partition("\n---\n")
            for line in head.splitlines():
                k, _, v = line.partition(":")
                meta[k.strip()] = v.strip().strip('"')
        title = meta.get("title") or path
        url = meta.get("url") or site_url() + path
        sections, cur, heading = [], [], ""
        for line in body.splitlines():
            if line.startswith("## ") and cur:
                sections.append((heading, "\n".join(cur).strip()))
                cur, heading = [], line[3:].strip()
            elif line.startswith("## "):
                heading = line[3:].strip()
            cur.append(line)
        sections.append((heading, "\n".join(cur).strip()))
        chunks = []
        for h, t in sections:
            while len(t) > 3500:
                cut = t.rfind("\n\n", 0, 3500)
                cut = cut if cut > 1000 else 3500
                chunks.append((h, t[:cut].strip()))
                t = t[cut:].strip()
            if t:
                chunks.append((h, t))
        for i, (h, t) in enumerate(chunks):
            # the section's text is the searchText itself (not repeated in data), so a
            # sync of ~4,000 sections stays well inside Convex's per-call limits
            out.append({"key": f"{path}#{i}", "path": path, "title": title,
                        "data": {"url": url, "heading": h or None, "section": i, "sections": len(chunks)},
                        "searchText": t})
    return out


def collect():
    papers = build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl")
    news = build.load_jsonl(ROOT / "news" / "data" / "articles.jsonl")
    graph = build.datastore.read_json(ROOT / "network" / "graph.json")
    cdata = ROOT / "content" / "data"
    claim_notes = build.latest_by(build.load_optional_jsonl(cdata / "claim_notes.jsonl"), "claim")
    people = build.latest_by(build.load_optional_jsonl(
        ROOT / "network" / "data" / "people.jsonl"), "author_id")
    stance_latest = build.latest_by(build.load_optional_jsonl(
        ROOT / "network" / "data" / "stances.jsonl"), "author_id", "claim")
    explainers = build.latest_by(build.load_optional_jsonl(
        ROOT / "research" / "data" / "paper_explainers.jsonl"), "key")
    slugs = build.paper_slugs(papers)  # from the full store, like the site, so URLs match
    published = build.assess.published_keys(papers)
    # cited keys resolve from both stores, like the site's papers_by_key
    works = build.load_optional_jsonl(ROOT / "network" / "data" / "works.jsonl")
    refs = {p["key"]: {"title": p.get("title") or p["key"], "url": p.get("url") or "",
                       "published": p["key"] in published} for p in works + papers if p.get("key")}
    feeds = feed_fields(papers, news)
    return {
        "papers": paper_records(papers, slugs, explainers, feeds, point_fields(papers)),
        "articles": article_records(news, feeds),
        "people": people_records(people, stance_latest, refs, graph),
        "claims": claim_records(claim_notes, stance_latest, graph, refs),
        "pages": page_records(),
        "indicators": indicator_records(),
    }


def stance_check_records(papers, works, stance_latest):
    """Each coded researcher stance with its cited evidence as plain text, for
    Jev's "is this position documented?" check (convex/jevCoding.ts). The
    stance and rationale go along for the record but Jev sees only the claim
    and the evidence."""
    by_key = {p["key"]: p for p in works + papers if p.get("key")}
    out = []
    for (aid, claim), r in sorted(stance_latest.items()):
        if r.get("stance") in (None, "unknown") or claim not in CLAIM_STATEMENTS:
            continue
        parts = []
        for e in r.get("evidence") or []:
            if e.get("paper_key"):
                p = by_key.get(e["paper_key"])
                if p:
                    parts.append(f"Paper: {p.get('title') or p['key']} ({(p.get('date') or '')[:4]})\n"
                                 f"{(p.get('abstract') or '(no abstract)')[:1500]}")
            elif e.get("quote"):
                parts.append(f"Quote ({e.get('url') or e.get('source') or ''}): \"{e['quote']}\"")
        if parts:
            out.append({"authorId": aid, "claim": claim, "stance": r["stance"],
                        "classified": str(r.get("classified") or ""), "evidence": "\n\n".join(parts)})
    return out


def argument_paper_records(papers, published):
    """Each published paper with an abstract, once per debate question that has
    an argument list and that its screen names, for Jev's reading of the main
    arguments (convex/jevCoding.ts: argumentPapers_<question>)."""
    out = []
    for q in arguments_mod.ARGUMENTS:
        keys = arguments_mod.question_keys(q, published)
        out += [{"key": p["key"], "question": q, "title": (p.get("title") or p["key"])[:500],
                 "abstract": p["abstract"][:3000]}
                for p in papers if p.get("key") in keys and p.get("abstract")]
    return out


def assumption_check_records(session):
    """Each session-coded assumption with its quote, for Jev's "does the quote
    document it?" check (convex/jevCoding.ts: assumptionChecks)."""
    return [{"key": k, "driver": a["driver"], "value": a["value"], "quote": a["quote"]}
            for k, rec in sorted(session.items()) for a in rec.get("assumptions") or []
            if a.get("driver") and a.get("value") and a.get("quote")]


def evidence_study_records():
    """The living paper's evidence table (in git) for Jev's strand check; the
    coded strand and design are sent apart from the text Jev reads."""
    path = ROOT / "research" / "paper" / "evidence_table.csv"
    out = []
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            text = (f"Title: {r['title']}\nYear: {r['year']}\nVenue: {r['venue']}\n"
                    f"Setting: {r['setting']}\nOutcome measured: {r['outcome']}\n"
                    f"Reported result: {r['effect_summary']}")
            out.append({"studyId": r["study_id"], "strand": r["strand"], "text": text})
    return out


def post(base, secret, path, body):
    req = urllib.request.Request(
        base.rstrip("/") + path, data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {secret}"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        sys.exit(f"convex_sync: {path} failed with HTTP {e.code}: {detail}")


def git_commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True).stdout.strip() or None
    except OSError:
        return None


def target():
    base = os.environ.get("CONVEX_SITE_URL", "").strip()
    secret = os.environ.get("SYNC_SECRET", "").strip()
    if not base or not secret:
        sys.exit("convex_sync: set CONVEX_SITE_URL and SYNC_SECRET (or use --dry-run)")
    return base, secret


def sync_pages(args):
    recs = page_doc_records(args.pages)
    if len({r["path"] for r in recs}) < 20:
        # a failed or partial build would unpublish the whole page index
        sys.exit(f"convex_sync: only {len(recs)} page sections in {args.pages}; refusing to sync pages")
    if args.dry_run:
        print(json.dumps({"dry_run": True, "counts": {"pageDocs": len(recs),
                          "pages": len({r["path"] for r in recs})}}))
        return
    base, secret = target()
    commit = git_commit()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-pages"
    post(base, secret, "/sync/start", {"runId": run_id, "commit": commit or "unknown"})
    ins = upd = 0
    for i in range(0, len(recs), CHUNK):
        r = post(base, secret, "/sync/upsert", {"table": "pageDocs", "runId": run_id, "records": recs[i:i + CHUNK]})
        ins += r.get("inserted", 0)
        upd += r.get("updated", 0)
    fin = post(base, secret, "/sync/finish",
               {"runId": run_id, "tables": ["pageDocs"], "counts": {"pageDocs": len(recs)}})
    print(json.dumps({"run": run_id, "pageDocs": {"sent": len(recs), "inserted": ins, "updated": upd,
                                                  "unpublished": (fin.get("unpublished") or {}).get("pageDocs")}}))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--dump", metavar="DIR")
    ap.add_argument("--mirror-only", action="store_true",
                    help="send only the public tables (no Jev, Clairic or decision posts)")
    ap.add_argument("--pages", metavar="SITE_DIR",
                    help="sync only pageDocs, from the built site's index.md files")
    args = ap.parse_args()
    if args.pages:
        return sync_pages(args)

    tables = collect()
    if not tables["indicators"]:
        # the store read failed or the indicators run never ran: leave the
        # mirror's indicators as they are instead of unpublishing them
        print("convex_sync: no indicator data; indicators left as they are", file=sys.stderr)
        tables.pop("indicators")
    if not tables["papers"]:
        # an empty store means a wrong deploy key or a failed read; syncing
        # would unpublish every record on the public site
        sys.exit("convex_sync: the paper store is empty; refusing to sync")
    counts = {t: len(r) for t, r in tables.items()}
    decisions = decision_records(
        build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl"),
        build.load_jsonl(ROOT / "news" / "data" / "articles.jsonl"))
    counts["decisions"] = len(decisions)
    screen_papers = [{"key": p["key"], "title": p.get("title") or p["key"],
                      "abstract": (p.get("abstract") or "")[:3000], "venue": p.get("venue") or ""}
                     for p in build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl")
                     if p.get("key")]
    counts["screenPapers"] = len(screen_papers)
    # papers with an abstract, for Clairic's data-point extraction (convex/clairic.ts)
    # published papers first: the free Workers AI tier runs out after ~100 calls a
    # day, and an errored call is retried on the next sync
    # a curated forecast's verbatim full-text excerpts (references.py) are read
    # with its abstract, since some state their number only in the full text
    published = {r.get("key") for r in tables["papers"]}
    refs = references.load()
    clairic_papers = []
    for p in build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl"):
        rows = references.all_for_paper(p, refs) if p.get("key") else []
        ex = [x for r in rows for x in r.get("excerpts") or []]
        text = " ".join([(p.get("abstract") or "")[:3000]] + [x["quote"] for x in ex])
        if p.get("key") and text.strip():
            clairic_papers.append({"key": p["key"], "abstract": text.strip(), "curated": bool(rows)})
    # curated forecasts first (they feed the question-page charts), then published
    clairic_papers.sort(key=lambda r: (not r.pop("curated"), r["key"] not in published))
    counts["clairicPapers"] = len(clairic_papers)
    stance_checks = stance_check_records(
        build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl"),
        build.load_optional_jsonl(ROOT / "network" / "data" / "works.jsonl"),
        build.latest_by(build.load_optional_jsonl(ROOT / "network" / "data" / "stances.jsonl"),
                        "author_id", "claim"))
    evidence_studies = evidence_study_records()
    counts["stanceChecks"] = len(stance_checks)
    counts["evidenceStudies"] = len(evidence_studies)
    assumption_checks = assumption_check_records(
        build.latest_by(build.load_optional_jsonl(ROOT / "research" / "data" / "paper_assumptions.jsonl"), "key"))
    counts["assumptionPapers"] = len(screen_papers)
    argument_papers = argument_paper_records(
        build.load_jsonl(ROOT / "research" / "data" / "papers.jsonl"), published)
    counts["argumentPapers"] = len(argument_papers)
    counts["assumptionChecks"] = len(assumption_checks)
    screen_news = [{"key": n["key"], "title": n.get("title") or n["key"],
                    "text": (n.get("summary") or n.get("description") or "")[:2000],
                    "outlet": n.get("outlet") or ""}
                   for n in build.load_jsonl(ROOT / "news" / "data" / "articles.jsonl")
                   if n.get("key")]
    counts["screenNews"] = len(screen_news)
    if args.dump:
        d = Path(args.dump)
        d.mkdir(parents=True, exist_ok=True)
        for t, recs in tables.items():
            (d / f"{t}.json").write_text(json.dumps(recs, ensure_ascii=False, indent=1))
        (d / "decisions.json").write_text(json.dumps(decisions, ensure_ascii=False, indent=1))
    if args.dry_run:
        print(json.dumps({"dry_run": True, "counts": counts}))
        return

    base, secret = target()
    commit = git_commit()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + (f"-{commit}" if commit else "")

    post(base, secret, "/sync/start", {"runId": run_id, "commit": commit})
    totals = {}
    if args.mirror_only:
        screen_papers = screen_news = stance_checks = evidence_studies = assumption_checks = []
        argument_papers = []
        clairic_papers = decisions = []
    for table, recs in tables.items():
        ins = upd = 0
        for i in range(0, len(recs), CHUNK):
            r = post(base, secret, "/sync/upsert",
                     {"table": table, "runId": run_id, "records": recs[i:i + CHUNK]})
            ins += r.get("inserted", 0)
            upd += r.get("updated", 0)
        totals[table] = {"sent": len(recs), "inserted": ins, "updated": upd}
    # every collected paper and news item, published or held, for Jev to judge
    # against the five debate questions (convex/jev.ts)
    jev_sent = jev_changed = 0
    for i in range(0, len(screen_papers), CHUNK):
        r = post(base, secret, "/sync/screen-papers",
                 {"runId": run_id, "records": screen_papers[i:i + CHUNK]})
        jev_sent += r.get("sent", 0)
        jev_changed += r.get("changed", 0)
    totals["screenPapers"] = {"sent": jev_sent, "changed": jev_changed}
    # Jev as second reader on the debate coding (convex/jevCoding.ts)
    for path, recs, name in (("/sync/paper-stances", screen_papers, "stancePapers"),
                             ("/sync/stance-checks", stance_checks, "stanceChecks"),
                             ("/sync/evidence-studies", evidence_studies, "evidenceStudies"),
                             ("/sync/assumption-papers", screen_papers, "assumptionPapers"),
                             ("/sync/assumption-checks", assumption_checks, "assumptionChecks"),
                             ("/sync/argument-papers", argument_papers, "argumentPapers")):
        sent = chg = 0
        for i in range(0, len(recs), CHUNK):
            r = post(base, secret, path, {"records": recs[i:i + CHUNK]})
            sent += r.get("sent", 0)
            chg += r.get("changed", 0)
        totals[name] = {"sent": sent, "changed": chg}
    sent = chg = 0
    for i in range(0, len(clairic_papers), CHUNK):
        r = post(base, secret, "/sync/clairic-papers", {"records": clairic_papers[i:i + CHUNK], "offset": i})
        sent += r.get("sent", 0)
        chg += r.get("changed", 0)
    totals["clairicPapers"] = {"sent": sent, "changed": chg}
    jev_sent = jev_changed = 0
    for i in range(0, len(screen_news), CHUNK):
        r = post(base, secret, "/sync/screen-news",
                 {"runId": run_id, "records": screen_news[i:i + CHUNK]})
        jev_sent += r.get("sent", 0)
        jev_changed += r.get("changed", 0)
    totals["screenNews"] = {"sent": jev_sent, "changed": jev_changed}
    decided = changed = 0
    for i in range(0, len(decisions), CHUNK * 2):
        r = post(base, secret, "/sync/decisions",
                 {"runId": run_id, "records": decisions[i:i + CHUNK * 2]})
        decided += r.get("recorded", 0)
        changed += r.get("changed", 0)
    totals["decisions"] = {"sent": len(decisions), "recorded": decided, "changed": changed}
    fin = post(base, secret, "/sync/finish",
               {"runId": run_id, "tables": list(tables), "counts": counts})
    for t, n in (fin.get("unpublished") or {}).items():
        totals[t]["unpublished"] = n
    print(json.dumps({"run": run_id, "tables": totals}))


if __name__ == "__main__":
    main()
