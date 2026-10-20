# AI economy & society news database

Daily-updated collection of US and EU news coverage of AI's impact on
**jobs, the economy, and regulation**, complementing the academic
[research database](../research/README.md) around
[wemustactnow.ai](https://wemustactnow.ai).

**202 articles** · sources: podcast (10), rss (192) · regions: 109 US / 25 EU / 68 global

| Topic | Articles |
|---|---|
| Jobs & Labor | 36 |
| Policy & Regulation | 52 |
| Economy & Growth | 83 |
| Business & Industry | 22 |
| Inequality & Society | 7 |
| Other | 2 |

## Recent digests

- [2026-10-20](digests/2026-10-20.md)
- [2026-10-19](digests/2026-10-19.md)
- [2026-10-18](digests/2026-10-18.md)
- [2026-07-17](digests/2026-07-17.md)

## How it works

See [PLAN.md](PLAN.md). Pipeline: `scripts/collect.py` pulls from the
Firecrawl news search API (US + EU geo-targeted queries) and a set of
keyless RSS feeds daily; an AI agent summarizes the top new articles;
`scripts/digest.py` writes the daily digest and this index. The
database lives in [`data/articles.jsonl`](data/articles.jsonl)
(append-only, deduped by URL and title).
