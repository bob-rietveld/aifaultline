#!/usr/bin/env python3
"""Scrape signatures from wemustactnow.ai and merge them into data/signatures.jsonl.

Two sources are collected:
  1. "Featured" signatories rendered statically in the page HTML.
  2. The full public list, loaded by the page from a published Google Sheets CSV
     (the URL is extracted from the page so it keeps working if it is rotated).

The store is append-only keyed on normalized (name, affiliation): existing
records are never rewritten except for the `active` flag, so daily diffs stay
small. New records land with category/country = null, to be filled in by the
classification step (scripts/merge_classifications.py).

Usage:
  python3 scripts/scrape.py            # scrape + merge, prints a summary
  python3 scripts/scrape.py --pending  # print unclassified records as JSON
"""
import csv
import hashlib
import io
import json
import os
import re
import ssl
import sys
import urllib.request
from datetime import date, timezone, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, "data", "signatures.jsonl")
HISTORY = os.path.join(ROOT, "data", "history.csv")

PAGE_URL = "https://wemustactnow.ai"
# Fallback if the csvUrl can no longer be extracted from the page.
FALLBACK_CSV_URL = (
    "https://docs.google.com/spreadsheets/d/e/2PACX-1vSUqe8hy_ek_RtdQQin_M_iahP"
    "AnqziQE-Tucq5F6YlKC3NhaVm3T882RGCLuoSdhNhXRymvPL3TBTl/pub"
    "?gid=1403999668&single=true&output=csv"
)


def _ssl_context():
    ca = os.environ.get("REQUESTS_CA_BUNDLE") or "/root/.ccr/ca-bundle.crt"
    if os.path.exists(ca):
        return ssl.create_default_context(cafile=ca)
    return ssl.create_default_context()


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (signature-tracker)"})
    ctx = _ssl_context()
    # Follow redirects manually is not needed; urllib handles same-scheme redirects.
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_page():
    """Fetch the page HTML, falling back to Firecrawl if configured and direct fetch fails."""
    try:
        return fetch(PAGE_URL)
    except Exception as exc:
        key = os.environ.get("FIRECRAWL_API_KEY")
        if not key:
            raise
        print(f"direct fetch failed ({exc}); retrying via Firecrawl", file=sys.stderr)
        req = urllib.request.Request(
            "https://api.firecrawl.dev/v1/scrape",
            data=json.dumps({"url": PAGE_URL, "formats": ["rawHtml"]}).encode(),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=120, context=_ssl_context()) as resp:
            payload = json.load(resp)
        return payload["data"]["rawHtml"]


TAG_RE = re.compile(r"<[^>]+>")
FEATURED_RE = re.compile(
    r'<p class="sqsrte-large"[^>]*>\s*<strong>(.*?)</strong>\s*,?\s*(.*?)</p>', re.S
)
CSV_URL_RE = re.compile(r'csvUrl\s*=\s*"([^"]+)"')


def clean(text):
    text = TAG_RE.sub("", text)
    text = text.replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
    text = text.replace("*", "")  # asterisk marks Nobel laureates on the page
    return re.sub(r"\s+", " ", text).strip().strip(",").strip()


def parse_featured(html):
    out = []
    for name, affiliation in FEATURED_RE.findall(html):
        name, affiliation = clean(name), clean(affiliation)
        if name:
            out.append((name, affiliation))
    return out


def parse_public_csv(html):
    m = CSV_URL_RE.search(html)
    url = m.group(1) if m else FALLBACK_CSV_URL
    text = fetch(url)
    out = []
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 1:
            continue
        name = clean(row[0])
        affiliation = clean(row[1]) if len(row) > 1 else ""
        if not name or name.lower() in ("name", "full name"):
            continue
        out.append((name, affiliation))
    return out


def key_of(name, affiliation):
    norm = f"{name}|{affiliation}".lower()
    norm = re.sub(r"\s+", " ", norm).strip()
    return hashlib.sha1(norm.encode()).hexdigest()[:12]


def load_store():
    records = []
    if os.path.exists(STORE):
        with open(STORE) as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
    return records


def save_store(records):
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with open(STORE, "w") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def main():
    records = load_store()

    if "--pending" in sys.argv:
        pending = [
            {"id": r["id"], "name": r["name"], "affiliation": r["affiliation"]}
            for r in records
            if not r.get("category") or not r.get("country")
        ]
        print(json.dumps(pending, ensure_ascii=False, indent=1))
        return

    html = fetch_page()
    featured = parse_featured(html)
    public = parse_public_csv(html)
    if len(featured) + len(public) < 100:
        sys.exit(f"sanity check failed: only {len(featured)+len(public)} signatures scraped; aborting without writing")

    today = date.today().isoformat()
    by_key = {r["id"]: r for r in records}
    seen = set()
    new = 0
    for source, entries in (("featured", featured), ("public", public)):
        for name, affiliation in entries:
            k = key_of(name, affiliation)
            if k in seen:
                continue
            seen.add(k)
            if k in by_key:
                if not by_key[k].get("active", True):
                    by_key[k]["active"] = True
            else:
                rec = {
                    "id": k,
                    "name": name,
                    "affiliation": affiliation,
                    "source": source,
                    "first_seen": today,
                    "active": True,
                    "category": None,
                    "country": None,
                }
                records.append(rec)
                by_key[k] = rec
                new += 1

    deactivated = 0
    for rec in records:
        if rec["id"] not in seen and rec.get("active", True):
            rec["active"] = False
            deactivated += 1

    save_store(records)

    os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
    header_needed = not os.path.exists(HISTORY)
    with open(HISTORY, "a") as f:
        if header_needed:
            f.write("date,on_site,tracked,new,deactivated\n")
        f.write(f"{today},{len(seen)},{len(records)},{new},{deactivated}\n")

    pending = sum(1 for r in records if not r.get("category"))
    print(
        f"{today}: on_site={len(seen)} tracked={len(records)} "
        f"new={new} deactivated={deactivated} pending_classification={pending}"
    )


if __name__ == "__main__":
    main()
