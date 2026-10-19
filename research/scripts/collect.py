#!/usr/bin/env python3
"""Collect academic papers on the impact of AI on the economy, productivity,
and policy into an append-only database (research/data/papers.jsonl).

Sources:
  - OpenAlex works search (journals, working papers, preprints — broadest net)
  - arXiv (econ.GN, q-fin.EC, cs.CY + keyword queries — freshest preprints)
  - NBER working papers (where many seed economists publish first)
  - AI labs' and adjacent institutes' economic reports and blog posts
    (OpenAI, Anthropic, Google DeepMind, Google Research, Microsoft
    Research, Amazon Science, Hugging Face, Ai2, Stanford HAI, METR,
    Epoch AI) via their RSS/Atom feeds or sitemaps; only items on economic outcomes (work, jobs, productivity,
    growth…) are kept, customer stories are skipped (source "lab")

Every candidate must mention both an AI term and an economics term
(title + abstract). Relevance score combines keyword hits, seed-author and
seed-institution matches (from research/seeds.json, derived from
wemustactnow.ai signatories), and citations.

Usage:
  python3 research/scripts/collect.py            # default 4-day window (daily run)
  python3 research/scripts/collect.py --days 60  # backfill
  python3 research/scripts/collect.py --days 730 --sources labs  # one source
  python3 research/scripts/collect.py --pending  # print papers with no summary (JSON)
  python3 research/scripts/collect.py --pending-explainers  # papers with no
      structured explainer (JSON), prioritized by likelihood of being read:
      cited elsewhere in the guide first, then already-summarized, then score.
      The session writes {key, question, approach, findings, limitations,
      method_type} records grounded in the emitted abstract only; merge with
      research/scripts/merge_explainers.py.

Dedupe key: DOI when present, else normalized title. Re-running never
duplicates or overwrites existing records (append-only; `summary` and
other enrichments are preserved).
"""
import argparse
import csv
import gzip
import hashlib
import html
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SEEDS = ROOT / "research" / "seeds.json"
SEEDS_EXTRA = ROOT / "research" / "seeds_extra.json"
STORE = ROOT / "research" / "data" / "papers.jsonl"
UA = {"User-Agent": "wemustactnow-research/1.0 (mailto:bob.rietveld@gmail.com)"}
# Optional: an OpenAlex API key lifts the keyless rate limit (keyless runs
# from shared cloud IPs often get HTTP 429). Read from the environment only.
OPENALEX_API_KEY = os.environ.get("OPENALEX_API_KEY", "").strip()


def openalex_auth():
    """Query-string suffix for OpenAlex requests ('' when no key is set)."""
    if OPENALEX_API_KEY:
        return "&api_key=" + urllib.parse.quote(OPENALEX_API_KEY)
    return "&mailto=bob.rietveld@gmail.com"

AI_TERMS = [
    "artificial intelligence", " ai ", "generative ai", "genai",
    "large language model", "llm", "machine learning", "chatgpt",
    "foundation model", "automation", "algorithmic", "gpt-", "deep learning",
    "ai adoption", "ai agents", "agentic",
]
ECON_TERMS = [
    "productivity", "labor market", "labour market", "employment", "wage",
    "economic growth", "economy", "economic", "gdp", "macroeconomic",
    "workforce", "jobs", "occupation", "policy", "regulation", "governance",
    "inequality", "firm", "innovation", "market", "welfare", "taxation",
    "unemployment", "skill", "task", "workers", "trade", "competition",
]

# theme -> keywords used both for classification and per-theme queries
THEMES = {
    "Productivity & Firms": [
        "productivity", "firm performance", "total factor productivity",
        "output", "efficiency", "firm adoption", "management",
    ],
    "Labor & Work": [
        "labor market", "labour market", "employment", "wage", "jobs",
        "occupation", "workforce", "workers", "skill", "task", "unemployment",
        "hiring", "displacement",
    ],
    "Growth & Macro": [
        "economic growth", "gdp", "macroeconomic", "growth model",
        "aggregate", "capital", "singularity", "transformative",
    ],
    "Policy & Governance": [
        "policy", "regulation", "governance", "antitrust", "taxation",
        "safety", "welfare", "redistribution", "public sector", "government",
    ],
    "Inequality & Society": [
        "inequality", "distribution", "social", "education", "gender",
        "developing countries", "digital divide",
    ],
}

OPENALEX_QUERIES = [
    '"artificial intelligence" productivity',
    '"artificial intelligence" "labor market"',
    '"generative AI" economic',
    '"large language models" labor productivity',
    '"artificial intelligence" "economic growth"',
    '"artificial intelligence" policy regulation economy',
    '"AI adoption" firms workers',
    'automation employment wages',
    # coverage for the micro/macro AI-productivity literature mapped by the
    # ai_productivity_review reference backfill: RCT/field-experiment
    # evidence on generative-AI tools, developer-productivity studies, and
    # aggregate TFP/growth assessments
    '"generative AI" "field experiment"',
    '"generative AI" productivity experiment workers',
    '"GitHub Copilot" productivity developers',
    '"artificial intelligence" "total factor productivity"',
]
ARXIV_QUERIES = [
    '(cat:econ.GN OR cat:q-fin.EC) AND (abs:"artificial intelligence" OR abs:"language model" OR abs:automation OR abs:"generative AI")',
    'cat:cs.CY AND (abs:productivity OR abs:"labor market" OR abs:economic OR abs:employment OR abs:policy)',
    'abs:"large language model" AND (abs:"labor market" OR abs:productivity OR abs:"economic growth")',
    'abs:"generative AI" AND (abs:"field experiment" OR abs:"randomized controlled" OR abs:"natural experiment") AND abs:productivity',
    '(abs:"GitHub Copilot" OR abs:"AI pair programmer" OR abs:"coding assistant") AND (abs:productivity OR abs:developers)',
]


def fetch(url, tries=4, as_json=True):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            return json.loads(data) if as_json else data.decode("utf-8", "replace")
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            code = getattr(e, "code", None)
            if i < tries - 1 and code in (429, 500, 502, 503, None):
                time.sleep(3 * (i + 1))
                continue
            shown = re.sub(r"api_key=[^&]*", "api_key=***", url)
            print(f"  ! fetch failed ({e}): {shown[:120]}", file=sys.stderr)
            return None


def norm_name(name):
    """Normalize a person name for matching: strip accents, initials, case."""
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    parts = [p for p in re.sub(r"[^a-z\s]", " ", name.lower()).split() if len(p) > 1]
    if not parts:
        return ""
    return f"{parts[0]} {parts[-1]}" if len(parts) > 1 else parts[0]


def norm_title(title):
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def load_seeds():
    seeds = json.loads(SEEDS.read_text())
    authors = {norm_name(a["name"]): a["name"] for a in seeds["authors"]}
    # curated additions (e.g. authors of reference lists we backfilled);
    # kept in a separate file because build_seeds.py regenerates seeds.json
    if SEEDS_EXTRA.exists():
        extra = json.loads(SEEDS_EXTRA.read_text())
        authors.update(
            {norm_name(a["name"]): a["name"] for a in extra.get("authors", [])}
        )
    inst_alias = {
        "mit": "massachusetts institute of technology",
        "london school of economics": "london school of economics and political science",
    }
    institutions = set()
    for inst in seeds["institutions"]:
        n = inst["name"].lower()
        institutions.add(inst_alias.get(n, n))
        institutions.add(n)
    return authors, institutions


def dedupe_key(rec):
    if rec.get("doi"):
        return "doi:" + rec["doi"].lower().replace("https://doi.org/", "")
    return "title:" + hashlib.sha1(norm_title(rec["title"]).encode()).hexdigest()[:16]


def keyword_score(text):
    ai = sum(1 for t in AI_TERMS if t in text)
    econ = sum(1 for t in ECON_TERMS if t in text)
    if ai == 0 or econ == 0:
        return 0
    return min(ai, 4) + min(econ, 6)


def classify_theme(text):
    best, best_hits = "Other", 0
    for theme, kws in THEMES.items():
        hits = sum(1 for k in kws if k in text)
        if hits > best_hits:
            best, best_hits = theme, hits
    return best


def score_and_enrich(rec, seed_authors, seed_insts, force=False):
    """Return None if the paper fails the AI x economics relevance gate.

    force=True (curated backfills) skips the gate but still enriches:
    theme, seed matches, and score are computed either way.
    """
    text = " %s %s " % (rec["title"].lower(), (rec.get("abstract") or "").lower())
    kw = keyword_score(text)
    if kw == 0 and not force:
        return None
    matched_authors = sorted(
        {seed_authors[norm_name(a["name"])] for a in rec["authors"]
         if norm_name(a["name"]) in seed_authors}
    )
    inst_text = " ".join(
        i.lower() for a in rec["authors"] for i in a.get("institutions", [])
    )
    matched_insts = sorted({s for s in seed_insts if s and s in inst_text})
    rec["theme"] = classify_theme(text)
    rec["seed_authors"] = matched_authors
    rec["seed_institutions"] = matched_insts
    rec["score"] = round(
        kw
        + 5 * len(matched_authors)
        + 2 * min(len(matched_insts), 3)
        + min(5, math.log2(1 + rec.get("cited_by", 0))),
        2,
    )
    return rec


def invert_abstract(inv):
    if not inv:
        return None
    pos = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))[:2000]


# ---------------- sources ----------------

def collect_openalex(since, until):
    out = []
    for q in OPENALEX_QUERIES:
        url = (
            "https://api.openalex.org/works?filter="
            + urllib.parse.quote(
                f"title_and_abstract.search:{q},"
                f"from_publication_date:{since},to_publication_date:{until}"
            )
            + "&per-page=50&sort=relevance_score:desc"
            + openalex_auth()
        )
        data = fetch(url)
        if not data:
            continue
        for w in data.get("results", []):
            authors = [
                {
                    "name": (a.get("author") or {}).get("display_name") or "?",
                    "institutions": [
                        i["display_name"] for i in a.get("institutions", [])
                    ],
                }
                for a in w.get("authorships", [])[:12]
            ]
            doi = (w.get("doi") or "").replace("https://doi.org/", "") or None
            out.append({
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
            })
        time.sleep(1)
    return out


def collect_arxiv(since, until):
    out = []
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for q in ARXIV_QUERIES:
        url = (
            "https://export.arxiv.org/api/query?search_query="
            + urllib.parse.quote(q)
            + "&sortBy=submittedDate&sortOrder=descending&max_results=100"
        )
        raw = fetch(url, as_json=False)
        if not raw:
            continue
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            continue
        for e in root.findall("a:entry", ns):
            pub = (e.findtext("a:published", "", ns) or "")[:10]
            if not (since <= pub <= until):
                continue
            aid = (e.findtext("a:id", "", ns) or "").rsplit("/", 1)[-1]
            out.append({
                "source": "arxiv",
                "source_id": aid,
                "doi": None,
                "title": re.sub(r"\s+", " ", e.findtext("a:title", "", ns)).strip(),
                "authors": [
                    {"name": a.findtext("a:name", "", ns), "institutions": []}
                    for a in e.findall("a:author", ns)[:12]
                ],
                "abstract": re.sub(
                    r"\s+", " ", e.findtext("a:summary", "", ns)
                ).strip()[:2000],
                "date": pub,
                "venue": "arXiv",
                "url": f"https://arxiv.org/abs/{aid}",
                "cited_by": 0,
                "open_access": True,
            })
        time.sleep(2)
    return out


def collect_nber(since, until):
    out = []
    for page in range(1, 4):
        url = (
            "https://www.nber.org/api/v1/working_page_listing/contentType/"
            f"working_paper/_/_/search?page={page}&perPage=100&sortBy=public_date"
        )
        data = fetch(url)
        if not data:
            break
        for r in data.get("results", []):
            authors = [
                {"name": re.sub(r"<[^>]+>", "", a).strip(), "institutions": []}
                for a in r.get("authors", [])
            ]
            wp = (r.get("url") or "").rsplit("/", 1)[-1]
            out.append({
                "source": "nber",
                "source_id": wp,
                "doi": None,
                "title": r.get("title") or "",
                "authors": authors,
                "abstract": (r.get("abstract") or "")[:2000],
                # API gives "July 2026"; keep collection-window date granularity
                "date": r.get("displaydate"),
                "venue": "NBER Working Papers",
                "url": "https://www.nber.org" + (r.get("url") or ""),
                "cited_by": 0,
                "open_access": False,
                "nber_new": bool(r.get("newthisweek")),
            })
        time.sleep(1)
    return out


# AI labs' economic research. Feeds carry everything a lab publishes, so
# items must name an economic outcome (LAB_ECON_RE, stricter than
# ECON_TERMS, which would admit every policy or governance post) and are
# skipped when they read as customer stories, product news or corporate announcements.
LAB_FEEDS = [
    # (lab, feed url, categories to keep or None for all)
    ("OpenAI", "https://openai.com/news/rss.xml",
     {"research", "publication", "global affairs", "intelligence age",
      "economic research", "company"}),
    ("Google DeepMind", "https://deepmind.google/blog/rss.xml", None),
    ("Microsoft Research", "https://www.microsoft.com/en-us/research/feed/", None),
    ("METR", "https://metr.org/feed.xml", None),
    ("Epoch AI", "https://epoch.ai/atom.xml", None),
    ("Ai2", "https://allenai.org/rss.xml", None),
    ("Google Research", "https://research.google/blog/rss/", None),
    ("Google", "https://blog.google/innovation-and-ai/technology/ai/rss/", None),
    ("Hugging Face", "https://huggingface.co/blog/feed.xml", None),
    ("Amazon Science", "https://www.amazon.science/index.rss", None),
]
# Sites with no feed: walk the sitemap and open pages in the report/blog
# sections that are not yet stored and whose slug points at economics or
# that changed inside the window (lastmod), so economic posts with neutral
# slugs (e.g. /research/expectations-for-the-future) still reach the gate.
LAB_SITEMAPS = [
    # (lab, sitemap url, section re)
    ("Anthropic", "https://www.anthropic.com/sitemap.xml",
     re.compile(r"anthropic\.com/(research|news)/")),
    ("Stanford HAI", "https://hai.stanford.edu/sitemap.xml",
     re.compile(r"hai\.stanford\.edu/(news|research|policy|ai-index)/")),
]
LAB_SLUG_RE = re.compile(
    r"/[^<]*(econom|labou?r|jobs?|work|productiv|wage|employ|"
    r"occupation|81k)", re.I)
# Pages without article:published_time: first spelled-out date in the page.
PAGE_DATE_RE = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]{0,6}\.? "
    r"(\d{1,2}), (20\d\d)\b")
LAB_ECON_RE = re.compile(
    r"\b(econom\w*|labou?r( market)?s?|jobs?|productivity|wages?|employment|"
    r"unemployment|gdp|workforce|occupations?|income|inequality|"
    r"growth rates?|economic growth)\b", re.I)
CORPORATE_RE = re.compile(
    r"\b(with|using) (codex|chatgpt|gpt[-‑]?\S*|claude|gemini|copilot|openai)\b|"
    r"\b(brings?|partners? with|partnership|collaborat\w*|customers?|webinar|"
    r"academy|team up|helps|launch(es)?|announc\w*|stargate|datacenters?|"
    r"infrastructure|supply chain|foundation|fund|students|community|"
    r"(openai|anthropic|claude) for \w+)\b", re.I)


def _strip_html(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def _page_text(page):
    """Leading body paragraphs of an article page (skips nav/layout <p>s)."""
    paras = [_strip_html(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", page, re.S)
             if not re.search(r"<(div|nav|button|h\d)\b", p)]
    return " ".join(p for p in paras if len(p) > 80)[:2000]


def _fetch_text(url):
    """Like fetch(), but tolerates gzip bodies sent without negotiation."""
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
        print(f"  ! fetch failed ({e}): {url[:120]}", file=sys.stderr)
        return None
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return data.decode("utf-8", "replace")


def _iso(d):
    if not d:
        return ""
    if re.match(r"\d{4}-\d{2}-\d{2}", d):
        return d[:10]
    try:
        return parsedate_to_datetime(d).date().isoformat()
    except (TypeError, ValueError):
        return ""


def _lab_record(lab, title, url, text, pub):
    return {
        "source": "lab",
        "source_id": url,
        "doi": None,
        "title": title,
        "authors": [],
        "abstract": text[:2000],
        "date": pub,
        "venue": f"{lab} (AI lab research)",
        "url": url,
        "cited_by": 0,
        "open_access": True,
        "lab": lab,
    }


def _lab_keep(title, text):
    blob = f"{title} {text[:600]}"
    return bool(LAB_ECON_RE.search(blob)) and not CORPORATE_RE.search(title)


def _page_date(page):
    m = PAGE_DATE_RE.search(page)
    if not m:
        return ""
    month = "JanFebMarAprMayJunJulAugSepOctNovDec".index(m.group(1)) // 3 + 1
    return f"{m.group(3)}-{month:02d}-{int(m.group(2)):02d}"


def _collect_sitemap(lab, sitemap, section_re, since, until, known_urls):
    out = []
    raw = _fetch_text(sitemap)
    for entry in re.findall(r"<url>(.*?)</url>", raw or "", re.S):
        loc = re.search(r"<loc>([^<]+)</loc>", entry)
        url = loc.group(1).strip() if loc else ""
        lastmod = (re.search(r"<lastmod>([^<]+)</lastmod>", entry) or [0, ""])[1][:10]
        if (not section_re.search(url) or url in known_urls
                or not (LAB_SLUG_RE.search(url) or lastmod >= since)):
            continue
        page = _fetch_text(url)
        if not page:
            continue
        meta = lambda prop: (re.search(
            r'<meta[^>]+(?:property|name)="%s"[^>]+content="([^"]*)"' % prop, page)
            or [None, ""])[1]
        title = re.sub(r"\s*\|\s*%s\s*$" % re.escape(lab), "",
                       _strip_html(meta("og:title")))
        text = (_page_text(page)
                or _strip_html(meta("og:description") or meta("description")))
        pub = _iso(meta("article:published_time")) or _page_date(page)
        if title and since <= pub <= until and _lab_keep(title, text):
            out.append(_lab_record(lab, title, url, text, pub))
        time.sleep(0.5)
    print(f"  {lab}: {len(out)} economic items in window")
    return out


def collect_labs(since, until, known_urls=()):
    out = []
    atom = "{http://www.w3.org/2005/Atom}"
    for lab, feed, cats in LAB_FEEDS:
        raw = _fetch_text(feed)
        if not raw:
            continue
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            print(f"  ! {lab}: feed not parseable", file=sys.stderr)
            continue
        n = 0
        for it in root.iter():
            tag = it.tag.replace(atom, "")
            if tag not in ("item", "entry"):
                continue
            get = lambda name: (it.findtext(name) or it.findtext(atom + name) or "")
            title = _strip_html(get("title"))
            link = get("link").strip()
            if not link:
                el = it.find(atom + "link")
                link = el.get("href", "") if el is not None else ""
            pub = _iso(get("pubDate") or get("published") or get("updated"))
            if not (title and link and since <= pub <= until):
                continue
            cat_terms = {(c.text or c.get("term") or "").strip().lower()
                         for c in it.findall("category") + it.findall(atom + "category")}
            if cats is not None and not (cat_terms & cats):
                continue
            body = (get("description") or get("summary")
                    or get("{http://purl.org/rss/1.0/modules/content/}encoded"))
            text = _strip_html(body)
            if not _lab_keep(title, text):
                continue
            out.append(_lab_record(lab, title, link, text, pub))
            n += 1
        print(f"  {lab}: {n} economic items in window")
        time.sleep(1)

    for lab, sitemap, section_re in LAB_SITEMAPS:
        out.extend(_collect_sitemap(lab, sitemap, section_re, since, until, known_urls))
    return out


# ---------------- main ----------------

def title_key(title):
    return hashlib.sha1(norm_title(title).encode()).hexdigest()[:16]


def load_store():
    recs, titles = {}, set()
    if STORE.exists():
        with open(STORE) as f:
            for line in f:
                r = json.loads(line)
                recs[r["key"]] = r
                titles.add(title_key(r["title"]))
    return recs, titles


EXPLAINER_STORE = ROOT / "research" / "data" / "paper_explainers.jsonl"


def _jsonl_records(path):
    if not path.exists():
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def project_cited_keys():
    """Paper keys cited anywhere else in the guide — claim notes, stance
    evidence, editorial explainers, the living paper's evidence table."""
    keys = set()
    for path, field in [(ROOT / "content" / "data" / "claim_notes.jsonl", "sources"),
                        (ROOT / "content" / "data" / "explainers.jsonl", "sources"),
                        (ROOT / "network" / "data" / "stances.jsonl", "evidence")]:
        for r in _jsonl_records(path):
            for s in r.get(field) or []:
                if isinstance(s, dict) and s.get("paper_key"):
                    keys.add(s["paper_key"])
    table = ROOT / "research" / "paper" / "evidence_table.csv"
    if table.exists():
        with open(table, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if (row.get("paper_key") or "").strip():
                    keys.add(row["paper_key"].strip())
    return keys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=4, help="lookback window in days")
    ap.add_argument("--pending", action="store_true",
                    help="print top unsummarized papers as JSON and exit")
    ap.add_argument("--pending-explainers", action="store_true",
                    help="print papers lacking a structured explainer as JSON and exit")
    ap.add_argument("--sources", default="openalex,arxiv,nber,labs",
                    help="comma-separated sources to collect (default: all)")
    ap.add_argument("--limit", type=int, default=None,
                    help="max papers listed (default 25 for --pending, "
                         "5 for --pending-explainers)")
    args = ap.parse_args()

    store, titles = load_store()

    if args.pending:
        pending = [r for r in store.values() if not r.get("summary")]
        pending.sort(key=lambda r: -r["score"])
        print(json.dumps(pending[: args.limit or 25], ensure_ascii=False, indent=1))
        return

    if args.pending_explainers:
        limit = args.limit or 5
        done = {r.get("key") for r in _jsonl_records(EXPLAINER_STORE)}
        cited = project_cited_keys()
        pending = [r for r in store.values()
                   if r["key"] not in done and (r.get("abstract") or "").strip()]
        pending.sort(key=lambda r: (-(r["key"] in cited),
                                    -bool(r.get("summary")),
                                    -r["score"]))
        out = [{k: r.get(k) for k in ("key", "title", "abstract", "venue",
                                      "source", "date", "theme", "cited_by")}
               for r in pending[:limit]]
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return

    seed_authors, seed_insts = load_seeds()
    today = date.today().isoformat()
    since = (date.today() - timedelta(days=args.days)).isoformat()

    known_urls = {r.get("url") for r in store.values()}
    wanted = set(args.sources.split(","))
    candidates = []
    for name, fn in [("openalex", collect_openalex),
                     ("arxiv", collect_arxiv),
                     ("nber", collect_nber),
                     ("labs", lambda a, b: collect_labs(a, b, known_urls))]:
        if name not in wanted:
            continue
        got = fn(since, today)
        print(f"{name}: {len(got)} candidates")
        candidates.extend(got)

    added = 0
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(STORE, "a") as f:
        for rec in candidates:
            if not rec["title"]:
                continue
            key = dedupe_key(rec)
            tkey = title_key(rec["title"])
            if key in store or tkey in titles:
                continue
            # lab items are AI by definition and already passed the stricter
            # LAB_ECON_RE gate, so the keyword gate and score floor don't apply
            lab = rec["source"] == "lab"
            rec = score_and_enrich(rec, seed_authors, seed_insts, force=lab)
            if rec is None or (rec["score"] < 3 and not lab):
                continue
            rec["key"] = key
            rec["collected"] = today
            rec["summary"] = None
            store[key] = rec
            titles.add(tkey)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            added += 1

    print(f"Added {added} new papers (store total: {len(store)})")


if __name__ == "__main__":
    main()
