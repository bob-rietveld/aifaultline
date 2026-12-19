#!/usr/bin/env python3
"""X (Twitter) accounts as a source (Bob, 2026-11-28).

Researchers and labs often share a new paper or article on X before it
reaches the indexes. This script reads the recent posts of a fixed list of
accounts (X_ACCOUNTS below) and keeps the links they post, so the daily run
can judge them like the links in the newsletters (research/scripts/inbox.py).
Posts themselves are never shown on the site, and never count as anyone's
position: only the linked paper or article can publish, after both scope
screens.

How it reads X: FxTwitter's public API (api.fxtwitter.com, the route
github.com/SamuelZ12/research-sources uses), which needs no login and no key.
X's own API is paid and its search needs a signed-in session, so neither is
used. FxTwitter is unofficial and can fail or answer empty for a while; then
that account is skipped and the run goes on (the failures are listed at the
end). Keep the volume low: one timeline request per account per day.

  python3 research/scripts/x_source.py [--days 3] [--only HANDLE ...]
      reads every account's recent posts (its own posts, reposts, quotes and
      replies to itself) and appends one row per new post that links outside
      X to the store `research/data/x_posts.jsonl` (append-only, keyed by
      post id; never rewritten).

  python3 research/scripts/x_source.py --pending [--limit 60]
      links nobody has judged yet, newest post first, with the account and the
      post text for context; links already in the paper or news store or on a
      reference list are left out (recorded as `known`).

  # → for each link decide {url, verdict, reason} exactly as for newsletter
  #   links (inbox.py): paper (+ ref: {title, ...}), news (+ news: {title, ...})
  #   or skip. Keep a link only when it is a paper, report or article on one of
  #   the five debate questions; the post's own wording is context, not evidence.

  python3 research/scripts/x_source.py --merge <triage.json>   # scratch input
      validates and appends every verdict to `research/data/x_triage.jsonl`
      (append-only, latest per link wins), adds papers to the `x_accounts`
      reference list and news items to the news store. Then:
  python3 research/scripts/fetch_references.py x_accounts

Nothing here publishes: papers carry `found_via: "x_accounts"` (a screened list,
fetch_references.py: SCREENED_LISTS), news items the same tag, and both carry
the account in `found_in`, so both scope screens (Claude and Jev) decide.

  python3 research/scripts/x_source.py --ls       # posts kept per account, verdicts
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inbox  # noqa: E402  (shares the newsletter triage: validation, news shape)
from inbox import datastore, lookup, references  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
POSTS = ROOT / "research" / "data" / "x_posts.jsonl"
TRIAGE = ROOT / "research" / "data" / "x_triage.jsonl"
LIST = "x_accounts"
FX_API = "https://api.fxtwitter.com/2"
UA = "Mozilla/5.0 (compatible; research-source-reader)"

# Accounts the guide follows on X. Each handle was checked against FxTwitter
# on 2026-11-28 (display name matches the person or organisation). Profiled
# researchers first, then writers, researchers and labs who often share work
# on the five debate questions. Add a handle only after checking it is the
# right account; an account's posts never publish, only links it shares.
X_ACCOUNTS = [
    # researchers with a profile on the guide
    "DAcemogluMIT", "erikbryn", "akorinek", "random_walker", "joshgans", "ATabarrok",
    "tylercowen", "davidautor", "DianeCoyle1859", "jasonfurman", "I_Am_NickBloom",
    "Yoshua_Bengio", "sinanaral", "mattbeane", "JosephEStiglitz", "ioanamarinescu",
    "bharatchandar",
    # other researchers and writers on AI and the economy
    "emollick", "sayashk", "tamaybes", "ernietedeschi", "binarybits", "Miles_Brundage",
    "hlntnr", "deanwball", "dwarkesh_sp",
    # labs and institutes
    "EpochAIResearch", "METR_Evals", "AnthropicAI", "StanfordHAI", "DigEconLab",
]

# links that are never a paper or article: X itself, other social sites,
# video, and our own site
SKIP_HOSTS = (
    "x.com", "twitter.com", "t.co", "pic.x.com", "pic.twitter.com", "linkedin.com", "lnkd.in",
    "facebook.com", "instagram.com", "threads.net", "bsky.app", "tiktok.com", "youtube.com",
    "youtu.be", "aifaultline.com", "wemustactnow.ai", "open.spotify.com", "podcasts.apple.com",
)


def fetch_timeline(handle, count=40, tries=3):
    """The account's recent posts from FxTwitter. FxTwitter sometimes answers
    404 or an empty list for a real account, so retry a few times."""
    url = f"{FX_API}/profile/{urllib.parse.quote(handle, safe='')}/statuses?count={count}"
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode("utf-8"))
            results = data.get("results") or []
            if results:
                return results
            last = "empty timeline"
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            last = str(e)[:80]
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(last or "no answer")


def post_time(s):
    try:
        if s.get("created_timestamp"):
            return datetime.fromtimestamp(int(s["created_timestamp"]), tz=timezone.utc)
        return parsedate_to_datetime(s["created_at"])
    except (KeyError, TypeError, ValueError):
        return None


def skip_host(url):
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return any(host == h or host.endswith("." + h) for h in SKIP_HOSTS)


def post_links(s):
    """Outside links in a post (X's t.co addresses replaced by their targets),
    and in the post it quotes."""
    out = []
    for part, via in ((s, None), (s.get("quote") or {}, "quoted")):
        facets = ((part.get("raw_text") or {}).get("facets") or []) if isinstance(part, dict) else []
        for f in facets:
            if f.get("type") != "url":
                continue
            url = f.get("replacement") or f.get("original") or ""
            if not url.startswith(("http://", "https://")) or skip_host(url):
                continue
            if url not in [l["url"] for l in out]:
                out.append({"url": url, "via": via,
                            "by": ((part.get("author") or {}).get("screen_name") if via else None)})
    return out


def post_row(handle, s, today):
    links = post_links(s)
    if not links:
        return None
    t = post_time(s)
    author = (s.get("author") or {}).get("screen_name") or handle
    reposted = s.get("reposted_by")
    quote = s.get("quote") or {}
    return {
        "post_id": str(s.get("id")),
        "account": handle,
        "author": author,
        "kind": "repost" if reposted else ("quote" if quote else "post"),
        "url": s.get("url") or f"https://x.com/{author}/status/{s.get('id')}",
        "posted": t.isoformat() if t else None,
        "text": (s.get("text") or "")[:1200],
        "quoted_text": (quote.get("text") or "")[:600] or None,
        "links": links,
        "collected": today,
    }


def stored_posts():
    out = {}
    for r in datastore.read_jsonl(POSTS):
        out[r["post_id"]] = r
    return out


def collect(days, only=None):
    have = stored_posts()
    since = datetime.now(timezone.utc) - timedelta(days=days)
    today = date.today().isoformat()
    rows, failed, counts = [], [], {}
    for handle in (only or X_ACCOUNTS):
        try:
            posts = fetch_timeline(handle)
        except RuntimeError as e:
            failed.append(f"@{handle}: {e}")
            continue
        n = 0
        for s in posts:
            pid = str(s.get("id") or "")
            if not pid or pid in have:
                continue
            t = post_time(s)
            if t is None or t < since:
                continue
            row = post_row(handle, s, today)
            if row:
                rows.append(row)
                have[pid] = row
                n += 1
        counts[handle] = n
        time.sleep(1)
    if rows:
        datastore.append_jsonl(POSTS, rows)
    links = sum(len(r["links"]) for r in rows)
    print(f"{len(rows)} new posts with links ({links} links) from {len(counts)} accounts "
          f"in the last {days} days")
    for h, n in sorted(counts.items(), key=lambda x: -x[1]):
        if n:
            print(f"  @{h}: {n}")
    if failed:
        print(f"{len(failed)} accounts not read this run:")
        for f in failed:
            print("  " + f)


def triaged():
    out = {}
    for r in datastore.read_jsonl(TRIAGE):
        out[r["link"]] = r
    return out


def pending(limit):
    done = triaged()
    known = inbox.known_links()
    posts = sorted(stored_posts().values(), key=lambda r: r.get("posted") or "", reverse=True)
    out, auto, seen = [], [], set()
    today = date.today().isoformat()
    for p in posts:
        for l in p["links"]:
            n = lookup.norm_link(l["url"])
            if not n or n in done or n in seen:
                continue
            seen.add(n)
            if n in known:
                auto.append({"link": n, "url": l["url"], "verdict": "known",
                             "reason": "already in the paper or news store or on a reference list",
                             "account": p["account"], "post_id": p["post_id"], "triaged": today})
                continue
            out.append({"url": l["url"], "account": "@" + p["account"], "kind": p["kind"],
                        "posted": p.get("posted"), "post_url": p["url"], "post_text": p["text"],
                        "quoted_text": p.get("quoted_text"),
                        "link_in": f"quoted post by @{l['by']}" if l.get("via") else "post"})
    if auto:
        datastore.append_jsonl(TRIAGE, auto)
    return {"links": out[:limit], "remaining": max(0, len(out) - limit), "already_known": len(auto)}


def merge(items):
    errs = [e for t in items for e in inbox.validate(t)]
    if errs:
        raise SystemExit("rejected:\n  " + "\n  ".join(errs))
    by_link = {}
    for p in stored_posts().values():
        for l in p["links"]:
            by_link.setdefault(lookup.norm_link(l["url"]), p)
    today = date.today().isoformat()
    rows, refs, news = [], [], []
    for t in items:
        link = lookup.norm_link(t["url"])
        p = by_link.get(link)
        if p is None:
            raise SystemExit(f"rejected: {t['url'][:70]} is not a link from a stored X post")
        account = "@" + p["account"]
        rows.append({"link": link, "url": t["url"], "verdict": t["verdict"], "reason": t["reason"].strip(),
                     "account": p["account"], "post_id": p["post_id"], "triaged": today})
        if t["verdict"] == "paper":
            refs.append({**t["ref"], "url": t["ref"].get("url") or t["url"], "found_in": account})
        elif t["verdict"] == "news":
            news.append((t, account, {"received": p.get("posted") or ""}))
    n_refs = references.add(LIST, refs) if refs else 0
    n_news = inbox.add_news(news, today, source="x", found_via=LIST) if news else 0
    datastore.append_jsonl(TRIAGE, rows)
    print(f"{len(rows)} verdicts recorded; {n_refs} reference rows added to {LIST!r}; {n_news} news items added")
    if n_refs:
        print(f"next: python3 research/scripts/fetch_references.py {LIST}")


def ls():
    posts = stored_posts().values()
    done = triaged()
    per = {}
    for p in posts:
        a = per.setdefault(p["account"], [0, 0, 0])
        a[0] += 1
        a[1] += len(p["links"])
        a[2] += sum(1 for l in p["links"] if lookup.norm_link(l["url"]) in done)
    for h in X_ACCOUNTS:
        n = per.get(h, [0, 0, 0])
        print(f"@{h:18} {n[0]:4} posts  {n[1]:4} links  {n[2]:4} judged")
    counts = {}
    for r in done.values():
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    print("verdicts:", ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none yet")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=3, help="keep posts from the last N days (default 3)")
    ap.add_argument("--only", nargs="+", metavar="HANDLE", help="read only these accounts")
    ap.add_argument("--pending", action="store_true")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--merge", metavar="TRIAGE_JSON")
    ap.add_argument("--ls", action="store_true")
    a = ap.parse_args()
    if a.pending:
        print(json.dumps(pending(a.limit), ensure_ascii=False, indent=1))
    elif a.merge:
        spec = json.loads(Path(a.merge).read_text(encoding="utf-8"))
        merge(spec if isinstance(spec, list) else spec["links"])
    elif a.ls:
        ls()
    else:
        collect(a.days, a.only)


if __name__ == "__main__":
    main()
