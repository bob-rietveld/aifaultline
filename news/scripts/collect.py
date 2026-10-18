#!/usr/bin/env python3
"""Collect news articles on AI's economic and societal impact (US + EU) into
an append-only database (news/data/articles.jsonl).

Sources:
  - Firecrawl v2 news search (primary; requires FIRECRAWL_API_KEY, 8 fixed
    queries geo-targeted at the US and EU, ~16 credits/day)
  - RSS feeds (keyless fallback/complement; Google News search feeds in US
    and EU editions plus curated outlet feeds) — the pipeline still produces
    a full run without any API key
  - Substack newsletters by featured signatories (per-publication RSS,
    NEWSLETTER_FEEDS; 120-day lookback, labeled outlet, tier-1 boost)

Every candidate must mention both an AI term and an impact term
(title + description). Relevance score combines keyword hits, a tier-1
outlet boost, and recency. Each article is tagged with a topic and a
region (us/eu/global).

Usage:
  python3 news/scripts/collect.py            # default 2-day window (daily run)
  python3 news/scripts/collect.py --days 7   # backfill
  python3 news/scripts/collect.py --pending  # print articles with no summary (JSON)

Dedupe key: normalized URL, plus a normalized-title set (wire-story
syndication produces the same story under many URLs). Re-running never
duplicates or overwrites existing records (append-only; `summary`,
`topic`, and `region` enrichments are preserved).
"""
import argparse
import email.utils
import hashlib
import html
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "news" / "data" / "articles.jsonl"
UA = {"User-Agent": "wemustactnow-news/1.0 (mailto:bob.rietveld@gmail.com)"}

DROP_BELOW = 3

AI_TERMS = [
    "artificial intelligence", " ai ", " ai,", " ai.", "ai's", "generative ai",
    "genai", "chatgpt", "openai", "anthropic", "deepmind", "gemini",
    "large language model", " llm", "machine learning", "automation",
    "chatbot", "copilot", "ai-powered", "ai agents", "agentic",
]
IMPACT_TERMS = [
    "jobs", "layoff", "employment", "workforce", "wages", "hiring", "workers",
    "labor", "labour", "productivity", "economy", "economic", "gdp", "growth",
    "recession", "inflation", "investment", "regulation", "policy", "ai act",
    "lawmakers", "governance", "legislation", "congress", "inequality",
    "displacement", "unemployment", "union", "tax", "welfare", "society",
    "education", "skills", "antitrust", "competition",
]

# topic -> keywords; frozen taxonomy (merge_stances-style: extend, don't bypass)
TOPICS = {
    "Jobs & Labor": [
        "jobs", "layoff", "employment", "workforce", "hiring", "workers",
        "labor market", "labour market", "wages", "unemployment", "union",
        "skills", "displacement",
    ],
    "Policy & Regulation": [
        "regulation", "policy", "ai act", "lawmakers", "legislation",
        "congress", "european commission", "governance", "ban", "compliance",
        "executive order", "antitrust",
    ],
    "Economy & Growth": [
        "economy", "economic", "gdp", "productivity", "growth", "inflation",
        "recession", "investment", "trade", "competitiveness",
    ],
    "Business & Industry": [
        "earnings", "startup", "enterprise", "adoption", "chip", "data center",
        "datacenter", "market share", "revenue", "restructuring",
    ],
    "Inequality & Society": [
        "inequality", "bias", "education", "society", "divide", "welfare",
        "communities", "gender", "discrimination",
    ],
}
TOPIC_ORDER = list(TOPICS) + ["Other"]
REGIONS = ("us", "eu", "global")

TIER1_OUTLETS = {
    "reuters.com", "apnews.com", "ft.com", "bloomberg.com", "wsj.com",
    "nytimes.com", "washingtonpost.com", "economist.com", "politico.com",
    "politico.eu", "euractiv.com", "theguardian.com", "technologyreview.com",
}
EU_OUTLETS = {"euractiv.com", "politico.eu", "euobserver.com"}
EU_TLDS = (".eu", ".de", ".fr", ".be", ".nl", ".ie", ".es", ".it")

EU_TERMS = [
    "european commission", "european parliament", "european union", "eu ai act",
    "ai act", "brussels", "europe", "germany", "france", "spain", "italy",
    "netherlands", "poland", "sweden", "denmark", "ireland", "belgium",
]
US_TERMS = [
    "congress", "white house", "senate", "federal", "washington",
    "united states", "america", " ftc", " fcc", "silicon valley",
    "new york", "california", "texas", "trump", "u.s.",
]

# id, query, location, ISO country, default region — 8 x limit 10 ≈ 16 credits/day
FIRECRAWL_QUERIES = [
    ("fc:us:jobs", "AI layoffs jobs employment impact",
     "United States", "US", "us"),
    ("fc:us:econ", "artificial intelligence economy productivity",
     "United States", "US", "us"),
    ("fc:us:policy", "AI regulation Congress White House policy",
     "United States", "US", "us"),
    ("fc:us:ineq", "AI workers inequality automation",
     "United States", "US", "us"),
    ("fc:eu:act", '"EU AI Act" implementation enforcement',
     "Belgium", "BE", "eu"),
    ("fc:eu:comm", "European Commission artificial intelligence policy",
     "Belgium", "BE", "eu"),
    ("fc:eu:jobs", "AI jobs labour market Europe",
     "Germany", "DE", "eu"),
    ("fc:eu:econ", "artificial intelligence European economy competitiveness",
     "France", "FR", "eu"),
]

# id, feed url, default region
RSS_FEEDS = [
    ("rss:gnews-us-jobs",
     "https://news.google.com/rss/search?q=%22artificial+intelligence%22+"
     "(jobs+OR+layoffs+OR+employment)&hl=en-US&gl=US&ceid=US:en", "us"),
    ("rss:gnews-us-econ",
     "https://news.google.com/rss/search?q=AI+(economy+OR+productivity+OR+GDP)"
     "&hl=en-US&gl=US&ceid=US:en", "us"),
    ("rss:gnews-us-policy",
     "https://news.google.com/rss/search?q=AI+(regulation+OR+policy)+"
     "(Congress+OR+%22White+House%22+OR+federal)&hl=en-US&gl=US&ceid=US:en", "us"),
    ("rss:gnews-eu-act",
     "https://news.google.com/rss/search?q=%22EU+AI+Act%22"
     "&hl=en-GB&gl=GB&ceid=GB:en", "eu"),
    ("rss:gnews-eu-policy",
     "https://news.google.com/rss/search?q=(%22European+Commission%22+OR+"
     "%22European+Parliament%22)+AI&hl=en-GB&gl=GB&ceid=GB:en", "eu"),
    ("rss:gnews-eu-jobs",
     "https://news.google.com/rss/search?q=AI+(jobs+OR+%22labour+market%22)+Europe"
     "&hl=en-GB&gl=GB&ceid=GB:en", "eu"),
    ("rss:mittr",
     "https://www.technologyreview.com/topic/artificial-intelligence/feed",
     "global"),
    ("rss:verge-ai",
     "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml", "us"),
    ("rss:techcrunch-ai",
     "https://techcrunch.com/category/artificial-intelligence/feed/", "us"),
    # Guardian is a global outlet (UK/US/AU editions) — region from content
    ("rss:guardian-ai",
     "https://www.theguardian.com/technology/artificialintelligenceai/rss",
     "global"),
    # euractiv.com 403s direct fetches (bot protection); go via Google News
    ("rss:euractiv-tech",
     "https://news.google.com/rss/search?q=site:euractiv.com+AI"
     "&hl=en-GB&gl=GB&ceid=GB:en", "eu"),
    ("rss:politico-eu",
     "https://www.politico.eu/section/technology/feed/", "eu"),
    ("rss:euobserver", "https://euobserver.com/rss", "eu"),
]

# Substack newsletters written by featured signatories of the letter who post
# on AI x economy/work/policy. id, feed url, default region, outlet label.
# Substack has no official API; the per-publication RSS feed is the public,
# stable access path (full text in content:encoded). Off-topic posts are
# dropped by the same AI x impact gate as any other feed.
NEWSLETTER_FEEDS = [
    ("rss:substack-kinder", "https://mollykinder2.substack.com/feed", "us",
     "Kinder Futures (Molly Kinder)"),
    ("rss:substack-imas", "https://aleximas.substack.com/feed", "global",
     "Ghosts of Electricity (Alex Imas)"),
    ("rss:substack-chandar", "https://bharatchandar.substack.com/feed",
     "global", "What's Next (Bharat Chandar)"),
    ("rss:substack-fradkin", "https://empiricrafting.substack.com/feed",
     "global", "Justified Posteriors (Andrey Fradkin)"),
    ("rss:substack-gans", "https://joshuagans.substack.com/feed", "global",
     "Joshua Gans' Newsletter"),
    ("rss:substack-krugman", "https://paulkrugman.substack.com/feed", "us",
     "Paul Krugman"),
    ("rss:substack-normaltech", "https://www.normaltech.ai/feed", "global",
     "AI as Normal Technology (Arvind Narayanan)"),
    ("rss:substack-mahoney", "https://nealemahoney.substack.com/feed", "us",
     "Neale Mahoney"),
    ("rss:substack-beane", "https://www.wildworldofwork.org/feed", "global",
     "Wild World of Work (Matt Beane)"),
    ("rss:substack-wolfers", "https://newsletter.platypuseconomics.com/feed",
     "us", "Platypus Economics (Justin Wolfers)"),
    ("rss:substack-importai", "https://importai.substack.com/feed", "global",
     "Import AI (Jack Clark)"),
    ("rss:substack-aifutures", "https://blog.aifutures.org/feed", "global",
     "AI Futures Project (Daniel Kokotajlo)"),
    ("rss:substack-greatdivergence", "https://www.greatdivergence.com/feed",
     "global", "Great Divergence (Cheryl Wu, Parker Whitfill)"),
    ("rss:substack-hoffman", "https://reidhoffman.substack.com/feed", "us",
     "Theory of the Game (Reid Hoffman)"),
    ("rss:substack-jasmine", "https://jasmi.news/feed", "us",
     "jasmi.news (Jasmine Sun)"),
    ("rss:substack-aigovlab", "https://aigovlab.substack.com/feed", "global",
     "AI Governance Lab (Rob Reich)"),
]
# Newsletters post weekly at most, so they get a longer lookback than news
# feeds; dedup keeps re-scans idempotent (and backfills the first run).
NEWSLETTER_DAYS = 120
NEWSLETTER_OUTLETS = {label for _, _, _, label in NEWSLETTER_FEEDS}


def _ssl_context():
    ca = os.environ.get("REQUESTS_CA_BUNDLE") or "/root/.ccr/ca-bundle.crt"
    if os.path.exists(ca):
        return ssl.create_default_context(cafile=ca)
    return ssl.create_default_context()


def fetch(url, tries=3, timeout=60):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout,
                                        context=_ssl_context()) as r:
                return r.read().decode("utf-8", "replace")
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            code = getattr(e, "code", None)
            if i < tries - 1 and code in (429, 500, 502, 503, None):
                time.sleep(3 * (i + 1))
                continue
            print(f"  ! fetch failed ({e}): {url[:120]}", file=sys.stderr)
            return None


TAG_RE = re.compile(r"<[^>]+>")
TRACKING_PARAMS = re.compile(r"^(utm_|fbclid|gclid|mc_cid|mc_eid|cmpid|smid|ref)")


def clean_text(text, limit=500):
    text = html.unescape(TAG_RE.sub(" ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] or None


def normalize_url(url):
    p = urllib.parse.urlsplit(url.strip())
    host = (p.hostname or "").lower().removeprefix("www.")
    params = [
        (k, v) for k, v in urllib.parse.parse_qsl(p.query)
        if not TRACKING_PARAMS.match(k.lower())
    ]
    query = urllib.parse.urlencode(sorted(params))
    return urllib.parse.urlunsplit(("https", host, p.path.rstrip("/"), query, ""))


def url_key(url):
    return "url:" + hashlib.sha1(normalize_url(url).encode()).hexdigest()[:16]


def norm_title(title):
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def title_key(title):
    return hashlib.sha1(norm_title(title).encode()).hexdigest()[:16]


def outlet_from_url(url):
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host.removeprefix("www.")


REL_DATE_RE = re.compile(r"(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago")
DAYS_PER = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}


def parse_date(raw, fallback):
    """Normalize a date to YYYY-MM-DD. Handles ISO strings, RFC 2822 (RSS
    pubDate), and Firecrawl's relative forms ("3 hours ago"). Unparseable
    dates fall back to the collection date — never drop an item over a date."""
    if not raw:
        return fallback
    raw = raw.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", raw):
        return raw[:10]
    m = REL_DATE_RE.search(raw.lower())
    if m:
        days = int(m.group(1)) * DAYS_PER[m.group(2)]
        return (date.today() - timedelta(days=days)).isoformat()
    try:
        return email.utils.parsedate_to_datetime(raw).date().isoformat()
    except (TypeError, ValueError):
        return fallback


# ---------------- classification & scoring ----------------

def keyword_hits(text, terms):
    return sum(1 for t in terms if t in text)


def classify_topic(text):
    best, best_hits = "Other", 0
    for topic, kws in TOPICS.items():
        hits = sum(1 for k in kws if k in text)
        if hits > best_hits:
            best, best_hits = topic, hits
    return best


def classify_region(text, outlet, default):
    if outlet in EU_OUTLETS or outlet.endswith(EU_TLDS):
        return "eu"
    eu = keyword_hits(text, EU_TERMS)
    us = keyword_hits(text, US_TERMS)
    if eu > us:
        return "eu"
    if us > eu:
        return "us"
    return default


def score_and_enrich(rec, default_region, today):
    """Return None if the article fails the AI x impact relevance gate."""
    text = " %s %s " % (rec["title"].lower(), (rec.get("description") or "").lower())
    ai = keyword_hits(text, AI_TERMS)
    impact = keyword_hits(text, IMPACT_TERMS)
    if ai == 0 or impact == 0:
        return None
    age = (date.fromisoformat(today) - date.fromisoformat(rec["date"])).days
    rec["topic"] = classify_topic(text)
    rec["region"] = classify_region(text, rec["outlet"], default_region)
    rec["score"] = round(
        min(ai, 3) + min(impact, 5)
        + (3 if rec["outlet"] in TIER1_OUTLETS | NEWSLETTER_OUTLETS else 0)
        + (2 if age <= 0 else 1 if age <= 2 else 0),
        2,
    )
    return rec


# ---------------- sources ----------------

def collect_firecrawl(since, today):
    """Firecrawl v2 news search. `tbs` does not filter news results, so
    freshness is enforced client-side via the parsed date and `since`."""
    key = os.environ.get("FIRECRAWL_API_KEY")
    if not key:
        print("FIRECRAWL_API_KEY not set — RSS-only run", file=sys.stderr)
        return []
    out, credits = [], 0
    for qid, query, location, country, region in FIRECRAWL_QUERIES:
        body = {
            "query": query,
            "sources": ["news"],
            "limit": 10,
            "location": location,
            "country": country,
            "timeout": 30000,
        }
        req = urllib.request.Request(
            "https://api.firecrawl.dev/v2/search",
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {key}",
                     "Content-Type": "application/json", **UA},
        )
        try:
            with urllib.request.urlopen(req, timeout=60,
                                        context=_ssl_context()) as resp:
                payload = json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code in (401, 402):
                reason = "invalid key" if e.code == 401 else "credits exhausted"
                print(f"  ! Firecrawl {reason} ({e.code}) — skipping "
                      "remaining queries", file=sys.stderr)
                break
            print(f"  ! firecrawl {qid} failed ({e})", file=sys.stderr)
            continue
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"  ! firecrawl {qid} failed ({e})", file=sys.stderr)
            continue
        credits += payload.get("creditsUsed") or 0
        if payload.get("warning"):
            print(f"  ! firecrawl {qid}: {payload['warning']}", file=sys.stderr)
        data = payload.get("data") or {}
        items = data.get("news", []) if isinstance(data, dict) else data
        for item in items:
            url = item.get("url")
            title = clean_text(item.get("title"), 300)
            if not url or not title:
                continue
            pub = parse_date(item.get("date"), today)
            if pub < since:
                continue
            out.append({
                "source": "firecrawl",
                "source_id": qid,
                "title": title,
                "url": url,
                "outlet": outlet_from_url(url),
                "description": clean_text(item.get("snippet")),
                "date": pub,
                "_region": region,
            })
        time.sleep(1)
    if credits:
        print(f"firecrawl: {credits} credits used", file=sys.stderr)
    return out


ATOM = "{http://www.w3.org/2005/Atom}"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"


def parse_feed(raw, with_body=False):
    """Yield (title, url, date_raw, description, source_name) from RSS 2.0
    or Atom. `with_body` appends the post body (content:encoded) to the
    description — used for newsletters, whose description is only a
    subtitle too short for the relevance gate."""
    root = ET.fromstring(raw)
    for item in root.iter("item"):  # RSS 2.0
        desc = item.findtext("description") or ""
        if with_body:
            desc += " " + TAG_RE.sub(" ", item.findtext(CONTENT) or "")
        yield (
            item.findtext("title") or "",
            item.findtext("link") or "",
            item.findtext("pubDate"),
            desc,
            item.findtext("source"),
        )
    for entry in root.iter(f"{ATOM}entry"):  # Atom
        link = ""
        for el in entry.findall(f"{ATOM}link"):
            if el.get("rel") in (None, "alternate"):
                link = el.get("href") or ""
                break
        yield (
            entry.findtext(f"{ATOM}title") or "",
            link,
            entry.findtext(f"{ATOM}published") or entry.findtext(f"{ATOM}updated"),
            entry.findtext(f"{ATOM}summary") or "",
            None,
        )


def collect_rss(since, today):
    newsletter_since = min(
        since,
        (date.fromisoformat(today) - timedelta(days=NEWSLETTER_DAYS)).isoformat())
    feeds = [(fid, url, region, None, since) for fid, url, region in RSS_FEEDS]
    feeds += [(fid, url, region, label, newsletter_since)
              for fid, url, region, label in NEWSLETTER_FEEDS]
    out = []
    for fid, feed_url, region, label, since in feeds:
        raw = fetch(feed_url)
        if not raw:
            continue
        try:
            entries = list(parse_feed(raw, with_body=label is not None))
        except ET.ParseError as e:
            print(f"  ! {fid}: parse error ({e})", file=sys.stderr)
            continue
        n = 0
        for title, url, date_raw, desc, source_name in entries:
            title = clean_text(title, 300)
            if not url or not title:
                continue
            outlet = (source_name or "").strip() or outlet_from_url(url)
            # Google News titles carry an " - Outlet" suffix
            if "news.google.com" in url and " - " in title:
                title, suffix = title.rsplit(" - ", 1)
                outlet = (source_name or "").strip() or suffix
            pub = parse_date(date_raw, today)
            if pub < since:
                continue
            out.append({
                "source": "rss",
                "source_id": fid,
                "title": title,
                "url": url,
                "outlet": label or outlet.lower(),
                "description": clean_text(desc),
                "date": pub,
                "_region": region,
            })
            n += 1
        print(f"  {fid}: {n} in window", file=sys.stderr)
        time.sleep(1)
    return out


# ---------------- main ----------------

def load_store():
    recs, titles = {}, set()
    if STORE.exists():
        with open(STORE) as f:
            for line in f:
                r = json.loads(line)
                recs[r["key"]] = r
                titles.add(title_key(r["title"]))
    return recs, titles


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=2, help="lookback window in days")
    ap.add_argument("--pending", action="store_true",
                    help="print top unsummarized articles as JSON and exit")
    ap.add_argument("--limit", type=int, default=20,
                    help="max articles listed by --pending")
    args = ap.parse_args()

    store, titles = load_store()

    if args.pending:
        pending = [r for r in store.values() if not r.get("summary")]
        pending.sort(key=lambda r: -r["score"])
        print(json.dumps(pending[: args.limit], ensure_ascii=False, indent=1))
        return

    today = date.today().isoformat()
    since = (date.today() - timedelta(days=args.days)).isoformat()

    candidates = []
    for name, fn in [("firecrawl", collect_firecrawl), ("rss", collect_rss)]:
        got = fn(since, today)
        print(f"{name}: {len(got)} candidates")
        candidates.extend(got)

    added = 0
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(STORE, "a") as f:
        for rec in candidates:
            key = url_key(rec["url"])
            tkey = title_key(rec["title"])
            if key in store or tkey in titles:
                continue
            rec = score_and_enrich(rec, rec.pop("_region"), today)
            if rec is None or rec["score"] < DROP_BELOW:
                continue
            rec["key"] = key
            rec["collected"] = today
            rec["summary"] = None
            store[key] = rec
            titles.add(tkey)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            added += 1

    print(f"Added {added} new articles (store total: {len(store)})")


if __name__ == "__main__":
    main()
