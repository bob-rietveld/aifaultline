#!/usr/bin/env python3
"""Collect academic papers on the impact of AI on the economy, productivity,
and policy into an append-only database (research/data/papers.jsonl).

Sources:
  - OpenAlex works search (journals, working papers, preprints — broadest net)
  - arXiv (econ.GN, q-fin.EC, cs.CY + keyword queries — freshest preprints)
  - NBER working papers (where many seed economists publish first)
  - AI labs' and adjacent institutes' economic reports and blog posts
    (OpenAI, Anthropic, Google DeepMind, Google Research, Microsoft
    Research and its AI Economy Institute, Amazon Science, Hugging Face,
    Ai2, Stanford HAI, METR, Epoch AI) via their RSS/Atom feeds or
    sitemaps; only items on economic outcomes (work, jobs, productivity,
    growth…) are kept, customer stories are skipped (source "lab")
  - economic and policy institutes (Indeed Hiring Lab, CEPR VoxEU, Fed,
    ECB, BIS, Brookings, Stanford Digital Economy Lab, MIT FutureTech, …;
    INSTITUTE_FEEDS / INSTITUTE_SITEMAPS): the same, but items must also
    name AI (source "lab", flagged "institute")
  - OpenAlex works by authors at OPENALEX_INSTITUTIONS (labs, IMF, OECD,
    World Bank, ILO, BIS, Fed, ECB, Brookings), newest first
  - OpenAlex works in the top and leading journals (source_rank.OPENALEX_VENUES:
    the "top five", Science, Nature, the Tinbergen A list, AEJs, Management
    Science, ...), newest first ("venues"; backfill with --days N --venue-pages K)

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
import http.client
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
sys.path.insert(0, str(ROOT / "scripts"))
import store as datastore  # noqa: E402  (the stores live in Convex: scripts/store.py)
# A contact for polite-pool APIs comes from the environment (CONTACT_EMAIL),
# never from the code; without it the client names only the site.
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "").strip()
UA = {"User-Agent": "aifaultline-research/1.0 (+https://aifaultline.com%s)"
      % ("; mailto:" + CONTACT_EMAIL if CONTACT_EMAIL else "")}
# Optional: an OpenAlex API key lifts the keyless rate limit (keyless runs
# from shared cloud IPs often get HTTP 429). Read from the environment only;
# the project environment names it OPEN_ALEX_KEY.
OPENALEX_API_KEY = (os.environ.get("OPENALEX_API_KEY")
                    or os.environ.get("OPEN_ALEX_KEY") or "").strip()


def openalex_auth():
    """Query-string suffix for OpenAlex requests ('' when no key is set)."""
    if OPENALEX_API_KEY:
        return "&api_key=" + urllib.parse.quote(OPENALEX_API_KEY)
    if CONTACT_EMAIL:
        return "&mailto=" + urllib.parse.quote(CONTACT_EMAIL)
    return ""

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
# Labs and economic institutes whose researchers publish on AI's economic
# effects; works by their authors are searched on their own (newest first),
# so their working papers (IMF WPs, FEDS, BIS, OECD) are not crowded out of
# the relevance-sorted keyword queries above. OpenAlex institution ids;
# lineage matching also covers child units.
OPENALEX_INSTITUTIONS = {
    "I1290206253": "Microsoft",
    "I4210113369": "Microsoft Research Asia",
    "I4210164937": "Microsoft Research (UK)",
    "I4400600948": "Microsoft Research New England",
    "I4401726785": "Microsoft Research New York City",
    "I1291425158": "Google",
    "I4210090411": "Google DeepMind",
    "I4210156221": "Allen Institute for AI",
    "I4210161460": "OpenAI",
    "I4387930290": "Anthropic",
    "I1310145890": "International Monetary Fund",
    "I1288051870": "OECD",
    "I1334329717": "World Bank",
    "I55633929": "World Bank Group",
    "I1285985921": "International Labour Organization",
    "I52989892": "Bank for International Settlements",
    "I2802905149": "Federal Reserve Board",
    "I153515283": "European Central Bank",
    "I115283149": "Brookings Institution",
}
OPENALEX_INSTITUTION_QUERY = (
    '("artificial intelligence" OR "generative AI" OR "large language models" '
    'OR automation) AND (productivity OR "labor market" OR employment OR wages '
    'OR "economic growth" OR inequality)')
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
    seeds = datastore.read_json(SEEDS)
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

def openalex_work(w):
    """One OpenAlex work as a candidate paper record."""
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
        "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
        "url": (w.get("primary_location") or {}).get("landing_page_url") or w.get("doi") or w["id"],
        "cited_by": w.get("cited_by_count", 0),
        "open_access": (w.get("open_access") or {}).get("is_oa", False),
    }


def collect_top_venues(since, until, pages=1):
    """AI-and-economy papers in the top and leading journals
    (source_rank.OPENALEX_VENUES), newest first, so the guide's top research
    is not left to the relevance-sorted keyword queries (2026-11-03, Bob: "a
    guide to the top research"). They still need both scope screens."""
    import source_rank
    flt = (f"title_and_abstract.search:{OPENALEX_INSTITUTION_QUERY},"
           f"from_publication_date:{since},to_publication_date:{until},"
           "primary_location.source.id:" + "|".join(source_rank.OPENALEX_VENUES))
    out, cursor = [], "*"
    for _ in range(pages):
        url = ("https://api.openalex.org/works?filter=" + urllib.parse.quote(flt)
               + "&per-page=50&sort=publication_date:desc&cursor=" + urllib.parse.quote(cursor)
               + openalex_auth())
        data = fetch(url)
        if not data:
            break
        out += [openalex_work(w) for w in data.get("results", [])]
        cursor = (data.get("meta") or {}).get("next_cursor")
        if not cursor:
            break
        time.sleep(1)
    return out


def collect_openalex(since, until):
    out = []
    window = f"from_publication_date:{since},to_publication_date:{until}"
    searches = [(f"title_and_abstract.search:{q},{window}", "relevance_score:desc")
                for q in OPENALEX_QUERIES]
    searches.append((
        f"title_and_abstract.search:{OPENALEX_INSTITUTION_QUERY},{window},"
        "authorships.institutions.lineage:" + "|".join(OPENALEX_INSTITUTIONS),
        "publication_date:desc"))
    for flt, sort in searches:
        url = (
            "https://api.openalex.org/works?filter="
            + urllib.parse.quote(flt)
            + f"&per-page=50&sort={sort}"
            + openalex_auth()
        )
        data = fetch(url)
        if not data:
            continue
        out += [openalex_work(w) for w in data.get("results", [])]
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
    ("Microsoft AI Economy Institute",
     "https://www.microsoft.com/en-us/research/group/aiei/feed/", None),
    # policy blogs cover much besides AI: True = items must name AI too
    ("Microsoft", "https://blogs.microsoft.com/on-the-issues/feed/", None, True),
    ("Google", "https://blog.google/outreach-initiatives/public-policy/rss/", None, True),
    ("Google DeepMind AI Policy Perspectives",
     "https://www.aipolicyperspectives.com/feed", None),
]
# Economic and policy institutes publish on far more than AI, so their items
# must also name AI (INSTITUTE_AI_RE) besides an economic outcome. They file
# under the same "labs" category on /sources/ (labs and institutes, not peer
# reviewed) but are not marked as AI labs' own research.
INSTITUTE_FEEDS = [
    ("Indeed Hiring Lab", "https://www.hiringlab.org/feed/", None),
    ("CEPR VoxEU", "https://cepr.org/rss/vox-content", None),
    ("Washington Center for Equitable Growth",
     "https://equitablegrowth.org/issue/ai-tech-economy/feed/", None),
    ("Federal Reserve Board", "https://www.federalreserve.gov/feeds/feds.xml", None),
    ("Federal Reserve Board", "https://www.federalreserve.gov/feeds/feds_notes.xml", None),
    ("New York Fed Liberty Street Economics",
     "https://libertystreeteconomics.newyorkfed.org/feed/", None),
    ("European Central Bank", "https://www.ecb.europa.eu/rss/wppub.html", None),
    ("European Central Bank", "https://www.ecb.europa.eu/rss/blog.html", None),
    ("Bank for International Settlements", "https://www.bis.org/doclist/wppubls.rss", None),
    ("Georgetown CSET", "https://cset.georgetown.edu/feed/", None),
    ("Institute for Progress", "https://ifp.org/feed/", None),
    ("Ada Lovelace Institute",
     "https://www.adalovelaceinstitute.org/feed/?post_type=report", None),
    ("Pew Research Center", "https://www.pewresearch.org/feed/", None),
    ("Resolution Foundation", "https://www.resolutionfoundation.org/feed/", None),
    ("Congressional Budget Office", "https://www.cbo.gov/publications/all/rss.xml", None),
]
# Sites with no feed: walk the sitemap and open pages in the report/blog
# sections that are not yet stored and whose slug points at economics or
# that changed inside the window (lastmod), so economic posts with neutral
# slugs (e.g. /research/expectations-for-the-future) still reach the gate.
LAB_SITEMAPS = [
    # (lab, sitemap url, section re)
    ("Anthropic", "https://www.anthropic.com/sitemap.xml",
     re.compile(r"anthropic\.com/(research|news|institute)/")),
    ("Stanford HAI", "https://hai.stanford.edu/sitemap.xml",
     re.compile(r"hai\.stanford\.edu/(news|research|policy|ai-index)/")),
    # DeepMind Institute (launched Sept 2026): essays, no feed
    ("Google DeepMind Institute", "https://institute.deepmind.com/sitemap.xml",
     re.compile(r"institute\.deepmind\.com/essays/")),
]
# Institutes with no usable feed. Their sitemaps are large, so a page is
# opened only when its slug names AI (INSTITUTE_SLUG_RE) and the sitemap says
# it changed inside the window; a sitemap index is followed into the child
# sitemaps that match the section re and changed inside the window.
INSTITUTE_SITEMAPS = [
    ("Stanford Digital Economy Lab", "https://digitaleconomy.stanford.edu/sitemap_index.xml",
     re.compile(r"digitaleconomy\.stanford\.edu/(post-sitemap|publication-sitemap|"
                r"news|publication|research)")),
    ("Brookings", "https://www.brookings.edu/sitemap_index.xml",
     re.compile(r"brookings\.edu/articles?(-sitemap|/)")),
    ("MIT FutureTech", "https://futuretech.mit.edu/sitemap.xml",
     re.compile(r"futuretech\.mit\.edu/(news|research|publication)")),
    ("MIT Shaping the Future of Work", "https://shapingwork.mit.edu/sitemap.xml",
     re.compile(r"shapingwork\.mit\.edu/research")),
    ("Yale Budget Lab", "https://budgetlab.yale.edu/sitemap.xml",
     re.compile(r"budgetlab\.yale\.edu/research/")),
    ("Burning Glass Institute", "https://www.burningglassinstitute.org/sitemap.xml",
     re.compile(r"burningglassinstitute\.org/(article|research)")),
    ("Forecasting Research Institute", "https://forecastingresearch.org/sitemap.xml",
     re.compile(r"forecastingresearch\.org/research")),
]
INSTITUTE_SLUG_RE = re.compile(
    r"/[^/<]*(?<![a-z])(ai|artificial-intelligence|genai|generative|automation|"
    r"llms?|chatgpt|agents?)(?![a-z])[^/<]*/?$", re.I)
INSTITUTE_AI_RE = re.compile(
    r"\bAI\b|\b(?i:artificial intelligence|generative|machine learning|"
    r"large language models?|LLMs?|automation|chatbots?|chatgpt|AI agents?)\b")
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
    except (OSError, http.client.HTTPException) as e:  # incl. URLError, resets, short reads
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


def _lab_record(lab, title, url, text, pub, institute=False):
    rec = {
        "source": "lab",
        "source_id": url,
        "doi": None,
        "title": title,
        "authors": [],
        "abstract": text[:2000],
        "date": pub,
        "venue": f"{lab} ({'institute research' if institute else 'AI lab research'})",
        "url": url,
        "cited_by": 0,
        "open_access": True,
        "lab": lab,
    }
    if institute:
        rec["institute"] = True
    return rec


ORG_NAME_RE = re.compile(r"\b(lab|labs|research|team|institute|center|centre|economics|staff|"
                         r"anthropic|openai|deepmind|google|metr|brookings|indeed|glassdoor)\b", re.I)


def page_authors(page):
    """Named people on an article page, in byline order: the page's citation
    block (BibTeX author = {...}), citation_author meta tags, a Brookings-style
    byline, then JSON-LD / author meta. Organisations and user handles are
    dropped, so a page signed only by its institute gives []."""
    if not page:
        return []

    def flip(n):
        n = n.strip().strip("{}")
        if "," in n:
            last, first = n.split(",", 1)
            n = f"{first.strip()} {last.strip()}"
        return re.sub(r"[{}]", "", n).strip()

    def clean(names):
        out = []
        for n in names:
            n = re.sub(r"\s+", " ", html.unescape(n)).strip(" ,;")
            if (n and " " in n and len(n) < 60 and not ORG_NAME_RE.search(n)
                    and n not in out):
                out.append(n)
        return out

    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(
        r"<(script|style)[^>]*>.*?</\1>", " ", page, flags=re.S))))
    m = re.search(r"author\s*=\s*\{((?:[^{}]|\{[^{}]*\})+)\}", text)
    if m:
        a = m.group(1)
        parts = re.split(r"\s+and\s+", a)
        if len(parts) > 1 and all("," in x for x in parts):
            names = [flip(x) for x in parts]
        elif len(parts) == 1 and a.count(",") == 1 and len(a.split(",")[0].split()) == 1:
            names = [flip(a)]
        else:
            names = re.split(r",\s*and\s+|,\s*|\s+and\s+", a)
        if clean(names):
            return clean(names)
    cit = re.findall(r'<meta[^>]+name=["\']citation_author["\'][^>]+content=["\']([^"\']+)', page)
    if clean(flip(c) for c in cit):
        return clean(flip(c) for c in cit)
    byline = re.findall(r'aria-describedby="person-tooltip-\d+">([^<]+)', page)  # Brookings
    if clean(byline):
        return clean(byline)
    names = []
    for j in re.findall(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", page, re.S):
        for a in re.findall(r'"author"\s*:\s*(\[.*?\]|\{.*?\})', j, re.S):
            names += re.findall(r'"name"\s*:\s*"([^"]+)"', a)
    names += re.findall(r'<meta[^>]+(?:name|property)=["\'](?:author|parsely-author|article:author)'
                        r'["\'][^>]+content=["\']([^"\']+)', page)
    split = [x for n in names for x in re.split(r",\s*(?:and\s+)?|\s+and\s+|\s*&\s*", n)]
    return clean(split)


def _lab_keep(title, text, institute=False):
    blob = f"{title} {text[:600]}"
    return (bool(LAB_ECON_RE.search(blob)) and not CORPORATE_RE.search(title)
            and (not institute or bool(INSTITUTE_AI_RE.search(blob))))


def _page_date(page):
    m = PAGE_DATE_RE.search(page)
    if not m:
        return ""
    month = "JanFebMarAprMayJunJulAugSepOctNovDec".index(m.group(1)) // 3 + 1
    return f"{m.group(3)}-{month:02d}-{int(m.group(2)):02d}"


def _sitemap_urls(sitemap, section_re, since, depth=0):
    """[(url, lastmod)] in a sitemap, following a sitemap index into the
    child sitemaps that match section_re and changed inside the window."""
    raw = _fetch_text(sitemap) or ""
    children = re.findall(r"<sitemap>(.*?)</sitemap>", raw, re.S)
    entries = children or re.findall(r"<url>(.*?)</url>", raw, re.S)
    out = []
    for entry in entries:
        loc = re.search(r"<loc>([^<]+)</loc>", entry)
        url = html.unescape(loc.group(1).strip()) if loc else ""
        lastmod = (re.search(r"<lastmod>([^<]+)</lastmod>", entry) or [0, ""])[1][:10]
        if not children:
            out.append((url, lastmod))
        elif depth < 2 and section_re.search(url) and (not lastmod or lastmod >= since):
            out.extend(_sitemap_urls(url, section_re, since, depth + 1))
    return out


def _collect_sitemap(lab, sitemap, section_re, since, until, known_urls, institute=False):
    out = []
    for url, lastmod in _sitemap_urls(sitemap, section_re, since):
        if not section_re.search(url) or url in known_urls:
            continue
        if institute:
            if not (INSTITUTE_SLUG_RE.search(url) and lastmod >= since):
                continue
        elif not (LAB_SLUG_RE.search(url) or lastmod >= since):
            continue
        page = _fetch_text(url)
        if not page:
            continue
        # either attribute order, quoted or not (minified pages, e.g. DeepMind Institute)
        meta = lambda prop: (re.search(
            r'<meta[^>]+(?:property|name)="?%s"?[^>]+content="([^"]*)"' % prop, page)
            or re.search(r'<meta[^>]+content="?([^">]*?)"?\s+(?:property|name)="?%s"?[\s/>]'
                         % prop, page)
            or [None, ""])[1]
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        title = re.sub(r"\s*[|–-]\s*(%s|MIT Stone Center[^|]*)\s*$" % re.escape(lab), "",
                       _strip_html(meta("og:title") or (h1.group(1) if h1 else "")))
        text = (_page_text(page)
                or _strip_html(meta("og:description") or meta("description")))
        pub = _iso(meta("article:published_time")) or _page_date(page)
        if title and since <= pub <= until and _lab_keep(title, text, institute):
            out.append(_lab_record(lab, title, url, text, pub, institute))
        time.sleep(0.5)
    print(f"  {lab}: {len(out)} economic items in window")
    return out


def _collect_feed(lab, feed, cats, since, until, institute=False, need_ai=False):
    out = []
    atom, RSS1 = "{http://www.w3.org/2005/Atom}", "{http://purl.org/rss/1.0/}"
    raw = _fetch_text(feed)
    if not raw:
        return out
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        print(f"  ! {lab}: feed not parseable", file=sys.stderr)
        return out
    for it in root.iter():
        if it.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        # RSS 2.0, Atom and RSS 1.0 (RDF, e.g. BIS) name the same fields
        get = lambda name: (it.findtext(name) or it.findtext(atom + name)
                            or it.findtext(RSS1 + name) or "")
        title = _strip_html(get("title"))
        link = get("link").strip()
        if not link:
            el = it.find(atom + "link")
            link = el.get("href", "") if el is not None else ""
        pub = _iso(get("pubDate") or get("published") or get("updated")
                   or get("{http://purl.org/dc/elements/1.1/}date"))
        if not (title and link and since <= pub <= until):
            continue
        cat_terms = {(c.text or c.get("term") or "").strip().lower()
                     for c in it.findall("category") + it.findall(atom + "category")}
        if cats is not None and not (cat_terms & cats):
            continue
        body = (get("description") or get("summary")
                or get("{http://purl.org/rss/1.0/modules/content/}encoded"))
        text = _strip_html(body)
        if not _lab_keep(title, text, institute or need_ai):
            continue
        out.append(_lab_record(lab, title, link, text, pub, institute))
    print(f"  {lab}: {len(out)} economic items in window")
    time.sleep(1)
    return out


def collect_labs(since, until, known_urls=()):
    out = []
    for lab, feed, cats, *need_ai in LAB_FEEDS:
        out.extend(_collect_feed(lab, feed, cats, since, until, need_ai=bool(need_ai)))
    for lab, feed, cats in INSTITUTE_FEEDS:
        out.extend(_collect_feed(lab, feed, cats, since, until, institute=True))
    for lab, sitemap, section_re in LAB_SITEMAPS:
        out.extend(_collect_sitemap(lab, sitemap, section_re, since, until, known_urls))
    for lab, sitemap, section_re in INSTITUTE_SITEMAPS:
        out.extend(_collect_sitemap(lab, sitemap, section_re, since, until, known_urls,
                                    institute=True))
    return out


# ---------------- main ----------------

def title_key(title):
    return hashlib.sha1(norm_title(title).encode()).hexdigest()[:16]


def load_store():
    recs, titles = {}, set()
    for r in datastore.read_jsonl(STORE):
        recs[r["key"]] = r
        titles.add(title_key(r["title"]))
    return recs, titles


EXPLAINER_STORE = ROOT / "research" / "data" / "paper_explainers.jsonl"


def _jsonl_records(path):
    return datastore.read_jsonl(path)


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
    ap.add_argument("--sources", default="openalex,venues,arxiv,nber,labs",
                    help="comma-separated sources to collect (default: all)")
    ap.add_argument("--venue-pages", type=int, default=1,
                    help="pages of 50 from the top-journal watch (raise with --days to backfill)")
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
    failed = []
    for name, fn in [("openalex", collect_openalex),
                     ("venues", lambda a, b: collect_top_venues(a, b, args.venue_pages)),
                     ("arxiv", collect_arxiv),
                     ("nber", collect_nber),
                     ("labs", lambda a, b: collect_labs(a, b, known_urls))]:
        if name not in wanted:
            continue
        try:
            got = fn(since, today)
        except Exception as e:  # one failing source must not stop the others
            print(f"{name}: FAILED ({type(e).__name__}: {str(e)[:120]})")
            failed.append(name)
            continue
        print(f"{name}: {len(got)} candidates")
        candidates.extend(got)

    new = []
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
        if lab and not rec["authors"]:  # feeds and sitemaps rarely name people
            rec["authors"] = [{"name": n, "institutions": []}
                              for n in page_authors(_fetch_text(rec["url"]))]
        rec = score_and_enrich(rec, seed_authors, seed_insts, force=lab)
        if rec is None or (rec["score"] < 3 and not lab):
            continue
        rec["key"] = key
        rec["collected"] = today
        rec["summary"] = None
        store[key] = rec
        titles.add(tkey)
        new.append(rec)
    datastore.append_jsonl(STORE, new)
    added = len(new)

    print(f"Added {added} new papers (store total: {len(store)})")
    if failed:
        print(f"Failed sources: {', '.join(failed)}")


if __name__ == "__main__":
    main()
