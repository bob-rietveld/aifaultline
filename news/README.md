# AI economy & society news database

Daily-updated collection of US and EU news coverage of AI's impact on
**jobs, the economy, and regulation**, complementing the academic
[research database](../research/README.md) around
[wemustactnow.ai](https://wemustactnow.ai).

**58 articles** · sources: rss (58) · regions: 39 US / 11 EU / 8 global

| Topic | Articles |
|---|---|
| Jobs & Labor | 13 |
| Policy & Regulation | 18 |
| Economy & Growth | 23 |
| Business & Industry | 4 |

## Recent digests

- [2026-07-17](digests/2026-07-17.md)

## How it works

See [PLAN.md](PLAN.md). Pipeline: `scripts/collect.py` pulls from the
Firecrawl news search API (US + EU geo-targeted queries) and a set of
keyless RSS feeds daily; an AI agent summarizes the top new articles;
`scripts/digest.py` writes the daily digest and this index. The
database lives in [`data/articles.jsonl`](data/articles.jsonl)
(append-only, deduped by URL and title).
