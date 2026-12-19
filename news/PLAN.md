# Plan: AI economy & society news feed

> **Storage (2026-10-20):** every data path in this plan (`*.jsonl`, `*.csv`, `graph.json`, digests, reports) is now a store *name* in Convex, read and written through `scripts/store.py`; nothing is written to files in the repo. See `CLAUDE.md`, "Data stores".

> **Status (2026-07-17): implemented** — see "Implementation notes" at the
> bottom for deviations and hard-won details.

Goal: a daily-updated, reviewable database of **US and EU news coverage** of
AI's impact on jobs, the economy, and regulation — the current-events
complement to the academic [research database](../research/PLAN.md) — with an
AI-agent layer that summarizes the top new articles, a daily digest, and a
filterable `/news/` page on the site.

## Sources

| Source | Access | Role |
|---|---|---|
| Firecrawl v2 news search | `FIRECRAWL_API_KEY` (already used by `scripts/scrape.py`) | Primary aggregator: 8 fixed queries geo-targeted at the US (`country: US`) and EU (`BE`/`DE`/`FR`), `sources: ["news"]`, limit 10 each ≈ **16 credits/day** (2 credits per 10 results) |
| Google News search RSS | keyless | Aggregation workhorse: 3 US-edition (`hl=en-US&gl=US`) and 3 en-GB-edition EU query feeds, plus a `site:euractiv.com` feed |
| Outlet RSS feeds | keyless | MIT Tech Review AI, The Verge AI, TechCrunch AI, Guardian AI, Politico EU tech, EUobserver |
| Signatory Substack newsletters | keyless (per-publication `/feed`) | `NEWSLETTER_FEEDS`: 16 newsletters by featured signatories who write on AI × economy/work/policy (Kinder, Imas, Chandar, Fradkin, Gans, Krugman, Narayanan, Mahoney, Beane, Wolfers, Clark, Kokotajlo, Wu/Whitfill, Hoffman, Sun, Reich) |

Without `FIRECRAWL_API_KEY` the collector prints a notice and runs RSS-only —
the pipeline (and the freshness check) never depends on paid credits.

Firecrawl API facts the implementation depends on (verified 2026-07-17):

- News search requires **v2** (`POST https://api.firecrawl.dev/v2/search`);
  v1 search is web-only.
- `tbs` time filters **do not apply to news results** — freshness is enforced
  client-side from each item's `date`.
- News dates arrive as **relative strings** ("3 hours ago"), parsed by
  `parse_date()`; unparseable dates fall back to the collection date rather
  than dropping the item.
- Response: `{"success", "data": {"news": [{title, url, snippet, date,
  position}]}, "creditsUsed", "warning"}`. `creditsUsed` is logged per run.
- HTTP 401/402 (bad key / credits exhausted) hard-stops the remaining
  queries without retries; RSS still runs.

## Phase 1 — collection (`news/scripts/collect.py`)

Mirrors `research/scripts/collect.py`: stdlib-only, append-only store,
`--days` window (default 2, overlap-safe), `--pending`/`--limit` agent
handoff.

- **Store**: `news/data/articles.jsonl` — one JSON line per article:
  `source, source_id, title, url, outlet, description, date, topic, region,
  score, key, collected, summary`.
- **Dedupe**: `key = "url:" + sha1(normalize_url(url))[:16]` (lowercased
  host, `www.`/tracking-params/fragment stripped, params sorted) **plus** a
  normalized-title hash set — wire syndication publishes the same story
  under many URLs, so title dedup does most of the work.
- **Relevance gate**: title+description must hit ≥1 AI term AND ≥1 impact
  term, else dropped (kills product reviews and model-benchmark fluff).
- **Score**: `min(ai_hits,3) + min(impact_hits,5) + 3·tier1_outlet +
  recency (+2 today / +1 ≤2 days)`; drop below 3. No citation signal exists
  for news; outlet tier and recency stand in.
- **Region** (frozen enum `us | eu | global`): from the query/feed's default
  region, overridden by EU outlet domains/ccTLDs and EU vs US keyword hits.
- **Topic** (frozen taxonomy): most-hits keyword match, like research themes.

| Topic | Sample keywords |
|---|---|
| Jobs & Labor | jobs, layoff, wages, labour market, union, displacement |
| Policy & Regulation | regulation, ai act, congress, european commission, executive order |
| Economy & Growth | economy, gdp, productivity, inflation, competitiveness |
| Business & Industry | earnings, startup, adoption, chip, data center, revenue |
| Inequality & Society | inequality, bias, education, divide, discrimination |
| Other | (fallback) |

## Phase 2 — AI summaries (`news/scripts/merge_summaries.py`)

`collect.py --pending` prints the top unsummarized articles (JSON, sorted by
score, default 20). The scheduled Claude session writes 1–2 sentence
summaries and may correct `topic`/`region`; the merge script validates both
against the frozen enums (**invalid values reject the whole run**), applies
summaries only where empty, and rewrites the store. Corrections are
enrichments and may overwrite the collector's keyword guess — the collector
never touches existing records, so they persist.

Input: `[{"key", "summary", "topic"?, "region"?}]`.

## Phase 3 — outputs

- `news/scripts/digest.py` → `news/digests/YYYY-MM-DD.md` (grouped by topic,
  max 6 per topic, `[US]/[EU]/[Global]` visible per item, US·EU·global counts
  in the header) and regenerates `news/README.md`.
- `site/build.py build_news()` → `/news/` page (inline-JSON article list with
  topic/region/search filters, same pattern as `/research/`) and
  `/news/digests/<date>.html` pages. News digests stay under `/news/`,
  separate from the research digests at `/digests/`, so each subsystem's
  outputs remain self-contained.
- `site/check_freshness.py` fails if `articles.jsonl` is > 3 days stale.

## Architecture

```
news/
├── PLAN.md
├── README.md                # generated index (digest.py)
├── data/articles.jsonl      # append-only article store
├── digests/YYYY-MM-DD.md    # generated daily digests
└── scripts/
    ├── collect.py           # Firecrawl v2 search + RSS → articles.jsonl
    ├── merge_summaries.py   # validated merge of summaries + corrections
    └── digest.py            # daily digest + README.md
```

## Daily pipeline (scheduled Claude Routine)

```bash
python3 news/scripts/collect.py            # Firecrawl search + RSS → articles.jsonl
python3 news/scripts/collect.py --pending  # top unsummarized articles (JSON)
# → write 1-2 sentence summaries (may correct topic/region), then:
python3 news/scripts/merge_summaries.py <summaries.json>
python3 news/scripts/digest.py             # digest + news/README.md
```

## Review checklist

- Re-running `collect.py` immediately adds 0 (URL + title dedup both firing).
- `merge_summaries.py` with an invalid topic/region exits 1 and changes nothing.
- Digest shows a sane US/EU balance and no off-topic items in the top ranks.
- `_site/news/` has no external resource references (self-contained HTML).

## Risks & mitigations

| Risk | Mitigation |
|---|---|
| Firecrawl credit burn | Fixed 8-query budget (~16 credits/day), 401/402 hard-stop, `creditsUsed` logged, RSS keeps the store fresh at zero credits |
| Google News redirect URLs (`news.google.com/rss/articles/…`) aren't canonical | Title-hash dedup is the real duplicate killer; the real publisher comes from the item's `<source>` element |
| Wire-story syndication dupes | Normalized-title set + max 6 per topic in digests + score ranking |
| Paywalled articles / thin snippets | Snippet-only by design; gate, score, and summaries work from title + snippet |
| EU non-English content | English-only queries, `en-GB` Google News editions, English-language EU outlets; the English term gate drops strays |
| Feed rot | Per-feed failures logged, never fatal; the freshness check catches a fully dead run |

## Implementation notes (2026-07-17)

- **euractiv.com 403s direct fetches** (bot protection, even with a browser
  UA) — its coverage comes via a Google News `site:euractiv.com` search feed
  instead. If another outlet feed starts 403ing, the same trick applies.
- **The Guardian's feed defaults to `global`, not `eu`**: it is a
  UK/US/AU-edition outlet, and an `eu` default mislabeled its Australia
  coverage. Region defaults should only encode where a *feed's* coverage is
  actually anchored (politico.eu, euobserver → `eu`).
- US keyword list includes `trump`, `new york`, `california` — state-level AI
  policy news rarely mentions "congress"/"federal".
- First live run (RSS-only, 7-day window): 237 candidates → 58 stored;
  the gate drops roughly three quarters of the raw feed volume.
- Google News item titles carry an `" - Outlet"` suffix (stripped; outlet
  taken from the `<source>` element) and descriptions duplicate the title —
  summaries matter for the digest to read well.

## Substack newsletters (2026-10-18)

- **Substack has no official public API.** The per-publication RSS feed
  (`<pub>.substack.com/feed`, or `<custom-domain>/feed`) is the stable,
  intended access path and carries the full post body in `content:encoded`.
  Unofficial JSON endpoints exist (`<pub>/api/v1/archive`,
  `substack.com/api/v1/top/search?query=…`) but are undocumented and
  discouraged for automation; they were used once, by hand, to build the
  shortlist (featured signatories → Substack profiles → publications with
  recent AI × economy posts) and are not called by the collector.
- Newsletter descriptions are only a subtitle, so the gate also sees the
  start of the post body (`parse_feed(..., with_body=True)`).
- 120-day lookback (`NEWSLETTER_DAYS`): newsletters post weekly at most, and
  URL/title dedup keeps the re-scan idempotent. The first run backfills.
- Outlet is the newsletter's label ("Kinder Futures (Molly Kinder)"), and
  newsletters get the tier-1 score boost (`NEWSLETTER_OUTLETS`). `source`
  stays `rss`; `source_id` is `rss:substack-<slug>`.
- Dropped from the shortlist: broad commentary feeds whose posts mention AI
  only in passing and slipped the gate (Niall Ferguson's Time Machine), and
  signatory publications with no posts. To add one, append to
  `NEWSLETTER_FEEDS` after checking its archive is on topic.

## Publish gate (search → evaluate → publish)

`news/scripts/assess.py` scores every article 0–100 from what the store holds
(title, description, outlet, AI summary): relevance to economic outcomes (35),
source class — institutional, established news, business/trade press,
unclassified, viral/promotional (30), reference to data or a study (20), and
tone (15). Articles scoring ≥ 50 publish; sensational framing or a product
press release holds an article whatever its score. A negated alarm
("No AI jobs apocalypse (yet)", "the case against AI doom") and the
technical term p(doom) don't count as sensational framing. Only published articles
reach `/news/` and the daily digest; held ones stay in the append-only store
and are re-evaluated every run. `news/ASSESSMENT.md` lists what was held and
why. Outlet lists, weights and the cut are frozen — change them deliberately.

## Podcasts (2026-10-18)

Podcast episodes live in the same store as articles (`kind: "podcast"`, plus
`show` and `people`), go through the same relevance gate, summary step and
publish gate, and appear on `/news/` with a Podcast label and filter. No API key is needed.

- **Curated shows** (`collect.py: PODCAST_FEEDS`): VoxTalks Economics,
  EconTalk, Odd Lots, Planet Money, Capitalisn't, Exponential View, Hard Fork,
  Dwarkesh Podcast. Feeds were found through Apple's directory. Every episode
  still has to pass the AI × impact gate, so off-topic episodes are dropped.
  Some shows give every episode the show homepage as `<link>`; the collector
  then keys the episode on its audio enclosure URL instead.
- **Guest search**: Apple's keyless iTunes Search API
  (`entity=podcastEpisode`) is queried by the full name of each profiled
  researcher (`network/data/people.jsonl`), `--guests` names per run
  (default 8, rotating by date so all profiles are covered within a week),
  with a 30-day lookback and a 4 s pause per call (Apple's informal limit is
  ~20 calls/minute). A hit counts only when the full name appears in the
  episode title or description — surname search alone returned unrelated
  shows ("Korinek" matched a food-photography podcast).
- **`people`**: profiled researchers named in full in an episode's text, for
  curated and guest episodes alike. It feeds the "Heard on" list on
  `/people/<id>/` pages (newest 5, with the denominator).
- **Publish gate**: podcast source class is curated show (0.85), episode
  naming a profiled researcher (0.75), or other show (0.45). The curated
  show list in `assess.py` must match `PODCAST_FEEDS`.
- Not used: Podcast Index (free but needs a key + secret; a possible upgrade
  for person search), Listen Notes (paid beyond a small free tier), Spotify
  (OAuth, nothing RSS doesn't give).
