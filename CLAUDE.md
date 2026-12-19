# CLAUDE.md

Guidance for Claude Code sessions working in this repository.

## What this project is

A set of daily data pipelines around [wemustactnow.ai](https://wemustactnow.ai)
(an open letter on AI's economic impact), published as a static site named
**AI Fault Line** at https://aifaultline.com (renamed 2026-11-01 when Bob bought
the domain; `site/build.py: SITE_NAME`, `SITE_TAGLINE`, `SITE_DESCRIPTION`, the
fault-line mark `FAULT_PATH`; "We Must Act Now" stays only as the letter's name
and the design system's). The site is positioned as a
**field guide**: a neutral, evidence-cited learning resource about the debate
on AI's economic impact (learn the topic, follow the debate claims, know the
key researchers, stay current, find where to go next) — neutral on the debate
itself, opinionated only about curation. Six subsystems:

1. **Signature tracker** (`scripts/`, `data/`, `report/`) — scrapes the
   letter's signatories daily, classifies each one's sector and country with
   an AI agent, and regenerates an aggregate report/dashboard.
2. **Research database** (`research/`) — collects academic papers on AI ×
   economy/productivity/policy from OpenAlex, arXiv, NBER, and the AI labs'
   own economic research (OpenAI, Anthropic, Google, METR, Epoch AI…) and
   adjacent institutes (Ai2, Stanford HAI), labeled "not peer reviewed" on
   the site, plus economic and policy institutes (added 2026-10-25 at Bob's
   request: Microsoft AI Economy Institute, Indeed Hiring Lab, CEPR VoxEU,
   Fed, ECB, BIS, Brookings, Stanford Digital Economy Lab, MIT FutureTech…,
   `collect.py: INSTITUTE_FEEDS`, `INSTITUTE_SITEMAPS`, whose items must
   name AI too, and an OpenAlex watch on `OPENALEX_INSTITUTIONS` such as
   the IMF, OECD, World Bank and ILO), scores them
   against seed authors/institutions derived from the signatories, and
   produces a daily digest. See `research/PLAN.md`.
3. **Author network** (`network/`) — a co-authorship graph of the signatory
   researchers with an agreement/disagreement overlay on fixed debate claims
   (productivity, jobs, inequality, regulation, pace), rendered as an
   interactive map for laypeople on `/authors/network/`, with network
   statistics (PageRank, betweenness, steps from the most central
   researcher, Leiden clusters) computed by `network/scripts/graph_stats.py`
   during `export_graph.py`. See `network/PLAN.md`
   (including its implementation notes).
4. **News feed** (`news/`) — collects US and EU news coverage of AI's impact
   on jobs, the economy, and regulation via the Firecrawl news search API
   (optional key) and keyless RSS feeds, plus podcast episodes (curated show
   feeds and an Apple iTunes guest search for the profiled researchers,
   stored with `kind: "podcast"`), tags each item with a topic and region,
   and produces a daily digest and the `/news/` page. See `news/PLAN.md`.
5. **Editorial layer** (`content/`) — the field-guide content: glossary,
   explainers, persona learning paths, per-claim debate notes, and an external
   resource directory, all AI-written via the pending/merge pattern,
   evidence-cited, and labeled on the site. Also `content/letter.md` (the
   letter's verbatim text + labeled summary). Claim notes feed `/debate/`; the letter
   feeds `/about/`. See `content/PLAN.md`.
   Researcher profiles live in `network/data/people.jsonl`
   (`pending_bios.py` / `merge_bios.py`, documented-facts-only) and feed
   `/authors/<id>/`.
6. **Weekly briefing** (`briefing/`) — assembles each ISO week's new papers,
   news, signature delta, and stance updates into one briefing whose
   narrative lede is written by the session and merged with validation.
   Feeds `/briefing/`. See `briefing/PLAN.md`.

7. **Convex backend** (`convex/`) — search, a read-only JSON API, an MCP
   server for agents, and the weekly newsletter (Resend component, double
   opt-in, sent only after explicit approval). Phase 1 of the move to Convex
   (2026-10-19, Bob's request; plan in the project's `convex/backend-plan.md`).
   **Since 2026-10-20 Convex is the only data store** (Bob: "make sure nothing
   is written to files, everything is in convex"): every store the pipelines
   read and write lives in the private `storeRows` / `storeDocs` / `storeMeta`
   tables, reached only through `scripts/store.py` (see "Data stores" below).
   `scripts/convex_sync.py` mirrors the *published* records (never scores)
   into the public tables on every deploy of `main`, plus every paper's and
   news item's publish in/out decision into the private `decisions` /
   `decisionLog` tables. CSV/JSON downloads of the annotated papers and
   researchers are built in Convex (`exports.ts`, daily cron in `crons.ts`,
   served at `/export/*`) and linked from `/data/`. New stores and records
   go to Convex too. See `convex/README.md`.

8. **Ask the guide** (`convex/ask.ts`, added 2026-10-21 at Bob's request;
   plan in the project's `ask-agent/plan.md`) — visitors ask a question on
   `/search/` or a question page; `POST /api/ask` runs the Convex Agent
   component with Claude Opus 5.5 through the Convex AI Gateway (Bob's choice),
   grounded in the published papers and news (vector index in the private
   `askEmbeddings` table, refreshed after every sync, plus the full-text
   index), and streams back an answer whose citations the server checks
   against the records retrieved and still published. Only the five debate
   questions are answered; everything else is declined. Off unless the Convex
   env `ASK_ENABLED=1` (the UI stays hidden otherwise); limits: 5 questions per
   10 minutes and 30 a day per visitor, 300 answers and `ASK_DAILY_BUDGET_USD`
   (default 15) a day overall. Every question and answer is kept indefinitely
   in the private `asks` table (Bob, 2026-10-21), without any caller id.
   Answers can carry tables and charts (Bob, 2026-10-22), built server-side
   only from published papers' checked data points (`data.points`, synced by
   `convex_sync.py: point_fields`), never from numbers the model writes.
   Since 2026-11-09 (Bob: "all data to live in Convex") Ask and the MCP server
   reach everything the site publishes: the sync also mirrors the indicators
   (`indicators` table), each paper's coded findings, assumptions and source
   standing, researchers' network facts, and after the build the text of every
   page (`convex_sync.py --pages _site` → `pageDocs`: why they disagree,
   Essentials, profiles, sources, dashboards). Ask's tools: `search_guide`
   (papers, news, page sections), `get_debate`, `get_researcher`,
   `get_indicators`, `get_numbers`, `add_figure`; MCP adds `get_page`,
   `list_indicators`, `get_indicator`. A new page needs no code; a new dataset
   that Ask must compute or chart gets a table in `convex_sync.py: collect()`.
   Evaluation set: `convex/askEval.ts`.
   **One box** (2026-10-31, Bob): the home box and `/search/` take anything;
   `GET /api/route?q=` (`convex/route.ts`) has Jev (TypeSafe through the
   Convex AI Gateway, called directly, ~0.2-0.4 s) decide keyword search,
   with filters `/api/search` accepts (type, region, podcast, debate question
   via the `q<Question>` flags on papers and news, set by `sync.ts`), or a question
   for Ask. One- and two-word inputs skip Jev; when Jev is slow (2.5 s),
   errors or is unsure, fixed rules decide. The page says how it read the
   query and switches with one click. Nothing is stored.

9. **AI economic indicators** (`indicators/`, `site/indicators.py`; added
   2026-11-09 at Bob's request: "build it with the full scope of EU, Dutch and
   US in mind and place it under its own page. Try to stay close to the
   Stanford way of visualization and structure"; plan in the project's
   `dutch-indicators/plan.md`). A European replication of the Stanford Digital
   Economy Lab's AI Economic Indicators at `/indicators/`, its own top-level
   menu item (Overview, Canaries in the Coal Mine, Transformation Evidence,
   Adoption Monitor, Consumer Surplus), Netherlands, EU and US side by side.
   `indicators/scripts/fetch.py` reads the open sources (CBS StatLine,
   Eurostat, ECB, AMECO, FRED, BEA, EIA, Indeed Hiring Lab, Stanford's
   published downloads, ILO 2025 exposure index; stdlib, no keys);
   `collect.py` stores observations in `indicators/data/series.jsonl`
   (append-only: a row only when a period is new or revised, latest wins) and
   the ILO occupations in `indicators/data/exposure.jsonl`; `evidence.py`
   runs Stanford's transformation test (linear trend + AR(p) on 1995-2019,
   bootstrapped, trend held at its 2010 level; contradictory <= 20th
   percentile, mild 80-95th, strong >= 95th; frozen `INDICATORS`, 10 of 12,
   the two NAPCS price indicators "not yet") into
   `indicators/data/evidence.jsonl` (derived, rewritten each run). Canaries
   for NL/EU use Eurostat `lfsq_eegais` (9 ISCO groups by age, ranked by ILO
   exposure into thirds) plus CBS 83451NED (monthly payroll jobs by age and
   industry) and 86320NED (spotlight occupations, all ages); the US lines are
   Stanford's own downloads. Consumer surplus is US-only (quoted, cited);
   nothing European measures it. The data are downloadable on `/data/#indicators`
   (Bob, 2026-11-09): `indicators_series.csv/.json`, `indicators_evidence.csv`,
   `indicators_exposure.csv`, written into `_site/data/indicators/` by every build
   (`indicators.write_downloads`, needs the backend like the rest of `/data/`);
   Stanford's US canary series are left out (their licence; the page links
   Stanford's downloads). No text on these pages is AI-written: every
   number sentence is a template over the data, worded as differences
   between economies, never as AI's effect.

Everything is rebuilt into `_site/` by `site/build.py` from the Convex stores
and hosted on Render (`render.yaml`, https://aifaultline.com, also
https://wemustactnow.onrender.com, whose pages send visitors to the new domain
when the Render env `REDIRECT_FROM_HOSTS` names it) on
every deploy of `main` and after every daily run (`store.py rebuild`). The
GitHub Pages workflow only builds when the `CONVEX_DEPLOY_KEY` secret is set. With
`CONVEX_SITE_URL` set at build time the site also gets the header search box,
`/search/`, the newsletter signup (home, `/about/`) and `/llms.txt`; without
it the build is unchanged.
Every build also writes `/robots.txt` (all crawlers, AI agents included,
allowed, named one by one, with Content-Signal `search=yes, ai-input=yes,
ai-train=no`; Bob, 2026-11-01) and `/sitemap.xml` listing every page it wrote
except redirects and held-paper stubs (`build.py: build_robots_and_sitemap`), plus an
`index.md` beside each of those pages (`site/agent_md.py`, stdlib HTML to
markdown of `<main>`, linked as `rel="alternate" type="text/markdown"`).
Requests with `Accept: text/markdown` get it through the Cloudflare Worker
`cloudflare/markdown-worker.js` (route `aifaultline.com/*`, Bob's account).

**Every visit runs through a question** (2026-10-31 site review, Bob: "a lot of
features but it feels disjointed"; plan in the project's `site-review/plan.md`).
The menu groups by what a visitor wants: Questions (the five question pages) ·
Essentials · Researchers (People, Network) · Library (Research, News, Sources) · Indicators ·
About (About, Data downloads, API & MCP); every URL is unchanged
(`site/build.py: NAV_ITEMS`, `NAV_SUB`, `NAV_PARENT`). A question page tells one
story in this order: short answer, why they disagree (crux rows, then the claim
note's case for the claim and what is still open), the headline chart, who says
what (names by side plus the economists vs computer scientists table), what to
read (Essentials block, papers by finding, links to the filtered library), Ask.
The full chart set lives at `/debate/<q>/numbers/` and every position with its
evidence at `/debate/<q>/people/`. Paper pages say where the paper sits in the
debate (its questions and coded finding, linking to the crux section);
profiles link each position to the question's crux and people page. Research
defaults to "Key papers first" (`build.py: key_first_order`: Essentials picks,
then core, then supporting, each newest first; only the order is used, nothing
is shown) and the home page's latest research uses the same order among the 30
newest. Researchers are listed with documented positions first.

**Everything links to everything published** (2026-11-04, Bob: "link everything
together so it's easy to find and discover new things"; plan in the doc linked from
the project thread "Link papers, authors and news for discovery"). Citations of
published papers open our paper page (`build.py: paper_link`); publishers link their
`/sources/<slug>/` page (`source_link`); every author of a published paper has a page:
the full profile, else a light page at `/authors/<slug>/` with only what the guide holds
(`plan_author_pages`, `build_light_author_pages`; no bio, no positions), each with a
`feed.xml` (their new papers here + news naming them). Paper pages show "Reaches a
different conclusion" (Jev-coded opposite findings on the same question), "More by
these authors", "Related papers" (shared questions, key papers first) and news naming
the paper; news items list the researchers and papers they name (`news_mentions`,
pattern matching only). Clicks on these blocks log `clicked_related_link` with the
block name (`data-related`). Suggestions only ever come from published items.

**Share a page** (2026-11-08, Bob: "share a link from an article through a copy of the
link or send by email"): paper pages and the five question pages end with a share row
(`build.py: share_html`): Copy link, and Send by email, which posts {to, optional first
name, path} to `POST /api/share` (`convex/share.ts`). The email is built from our own
published record through the Resend component (no free text or links from the visitor);
limits 5 an hour per client, 3 a day per recipient (hashed key), 200 a day overall, plus a
honeypot; bounced/complained addresses are skipped; nothing is stored. Logged as
`shared_link` {method: copy | email, page_kind, ok} (browser) and `sent_share_email` (Convex).

**Today, the daily edition** (2026-11-14, Bob: "the best of the day, you visit, view this
and be done"): `/today/` shows one short edition per day, at most five items: the lead
paper (journals, leading working-paper series and labs before preprints; then summary,
curation tier, a clear coded side, internal score), a new paper whose Jev-coded
finding on the lead's question points the other way, and three news items (news score, one
per outlet, one per story, spread over the questions), plus a Newsletters group
in the left column below Research (Bob, 2026-11-25; moved there 2026-11-28): up to three new published posts from the newsletters the guide
follows (`build.is_newsletter_item`: the `rss:substack-` feeds in `NEWSLETTER_FEEDS`), one per
newsletter, never in the news picks; an edition stored before this gets its newsletters from a
later `supplement` row, which may only add missing fields. Only new items (Bob, 2026-11-17:
"only new papers and news from the last 24 hours"): news dated today or yesterday, papers
dated within 7 days (`today.py: PAPER_DAYS`; papers reach the indexes days after release),
added in the last two days (Jev may publish an item a day late), never featured before; a
day with fewer new items gets a shorter edition, never older ones. Labels only, nothing written for the edition, no score shown. The
picks are frozen in the append-only `content/data/daily_editions.jsonl` store by
`content/scripts/today.py --write`, which the Render build runs before `build.py` and which
writes once per UTC day, only after that day's `decisions.csv` write (so the daily routine
needs no extra step); `--ls` lists editions, no flag previews today's picks. Past editions
stay at `/today/<date>/`, listed newest first at `/today/archive/` (Bob, 2026-11-17), with `/today/feed.xml`; home opens with a "Today" block. No menu
item. Each edition with a stored summary gets two tabs, Picks and "Summary of the day" (Bob,
2026-11-27): an AI-written overview of all the day's new published items grouped by topic, each
sentence citing numbered references, read in one go with one Sources list at the bottom
(Bob, 2026-11-28) (`content/scripts/daily_summary.py`, store
`content/data/daily_summaries.jsonl`, append-only, latest per date wins; written by the daily run,
see "Daily pipelines"). The tabs are two pages, not hidden panels. With no edition stored (local or PR preview) the build shows an unsaved preview.

**Posts for X** (2026-11-28, Bob: "add my twitter account so i can start posting on twitter
most interesting research"; he chose a daily email over the X API): after `today.py --write`, the
Render build runs `scripts/x_posts.py`, which drafts up to two posts from the day's edition (the
lead paper and the different-answer paper: the debate question, whole summary sentences that fit,
the paper's page link; 280 characters, links counted as 23) and sends them to `POST /x/drafts`
(`convex/xPosts.ts`, private `xDrafts` table). The first arrival each day mails them to
`NEWSLETTER_OWNER_EMAIL`, each with a "Post on X" button (an `x.com/intent/post` link that opens X
with the text filled in); later deploys that day change nothing. No X API, no X keys: nothing is
posted unless Bob presses Post on X. `x_posts.py --dry-run [--day D]` previews; Convex env
`X_DRAFTS=0` turns the email off.

**The public site is deliberately small** (simplified 2026-10-18): home,
`/essentials/` (added 2026-10-29 at the owner's request: the key papers,
figures, people and sources per debate question, sized to the reader's time;
first in the menu, `/start/` redirects there), `/debate/` (five claims), `/research/` (+ paper pages and the living paper
at `/paper/`), `/authors/` (added 2026-10-18 at the owner's request: a
searchable directory of every researcher on the co-authorship map, a
Network sub-tab at `/authors/network/` with the map and network statistics,
and profiles at `/authors/<id>/`, linked from the debate pages), `/news/`, `/sources/` (added 2026-10-19 at the owner's request: every published paper and news item grouped by publisher, names normalised in `site/build.py: SOURCE_ALIASES`; since 2026-10-21 sources sit in fixed categories, `SOURCE_CATEGORIES`: AI labs, journals and working papers, news outlets, newsletters, podcasts, with item counts, a page per source at `/sources/<slug>/`, and an RSS feed builder at `/sources/rss/` for feeds served by Convex at `/rss`, `convex/feeds.ts`, filterable by debate question, type, category, source, region and topic), `/about/` (which carries the letter), and `/data/` (added to the menu
2026-10-20 at the owner's request: Data > Download, the CSV/JSON exports served
from Convex, and Data > API & MCP at `/data/api/`, formerly `/agents/`, which
redirects), plus `/search/` (added 2026-10-19 at the owner's request, served by
the Convex backend) and `/indicators/` (added 2026-11-09 at the owner's request,
see subsystem 9). Glossary, explainers, learning paths, resources, briefings,
daily digests, and the signature dashboard are no longer rendered; their
pipelines and stores still exist, and the old URLs redirect
(`site/build.py: REDIRECTS`). Don't add a new top-level section without the
owner asking for it.

## Data stores (Convex, not files)

No pipeline writes data to files in the repo. Every store keeps the repo path
it used to have as its *name* (`research/data/papers.jsonl`,
`network/graph.json`, `research/digests/2026-10-20.md`, …), so the scripts and
this document still use those paths, but the data lives in Convex and is read
and written through `scripts/store.py` (`read_jsonl`, `write_jsonl`,
`append_jsonl`, `read_text`, `write_text`, `listdir`). JSONL stores are
ordered rows (rewrites are sent as diffs); everything else is a text
document. Access is with the Convex deploy key (`CONVEX_DEPLOY_KEY`, or
`CONVEX_PROD_DEPLOYMENT`, which the project environment and Render already
have) through internal functions in `convex/store.ts`, never a public route:
the stores carry scores.

```bash
python3 scripts/store.py ls [prefix]      # every store, size, last write
python3 scripts/store.py cat <name>       # print one
python3 scripts/store.py export <dir>     # copy everything to files (backup, offline work)
STORE_DIR=<dir> python3 ...               # run any script against such an export
python3 scripts/lookup.py <url|doi|arXiv id|title>   # is it in? not seen / on a list /
                                          #   held and why / published with its page
```

"Is this in the database?" (Bob, 2026-11-01): `scripts/lookup.py` answers
privately (decision and screen reasons included). To add a missing item,
write a reference row and ingest it as a screened pick (`owner_picks`, in
`fetch_references.py: SCREENED_LISTS`, so both scope screens still decide):
`references.py add owner_picks <refs.json>` then
`fetch_references.py owner_picks`. The public counterpart, published items
only, is `GET /api/lookup?q=` and the MCP tool `lookup` (`convex/lookup.ts`,
links matched through the `itemLinks` table the sync writes; its `normLink`
must match `lookup.py: norm_link`, checked by `site/tests/test_lookup.cjs`).

Never re-add data files to git, and never write a pipeline output to a file:
add a store name and use `scripts/store.py`. Code and hand-maintained config
stay in git (`research/seeds_extra.json`, `content/letter.md`, and the living paper's manuscript under
`research/paper/`). The curated reference lists, including the core
growth-forecast benchmark set, are rows in the `research/data/references.jsonl`
store (Bob, 2026-10-21: "no json"; `research/scripts/references.py ls|add`,
ingested with `fetch_references.py <list>`). Inputs a session writes for a merge script (e.g.
`summaries.json`) go to the scratchpad, not the repo.

## Hard conventions (do not break)

- **Stdlib-only Python.** No pip installs anywhere — scrapers, builders, and
  reports all run on bare `python3`. Vendored data (e.g.
  `scripts/assets/world_paths.json`) is fine; dependencies are not. The one
  exception to "no dependencies" is the Convex backend: TypeScript in
  `convex/` with its npm packages in `package.json` (amended 2026-10-19 with
  the Convex move). Nothing in Python may depend on Node.
- **Append-only stores.** `data/signatures.jsonl`,
  `research/data/papers.jsonl`, `research/data/paper_explainers.jsonl`,
  `research/data/paper_appraisals.jsonl`, `research/data/paper_datapoints.jsonl`,
  `research/data/clairic_runs.jsonl`, `research/data/clairic_datapoints.jsonl`,
  `research/data/paper_screens.jsonl`, `research/data/jev_screens.jsonl`,
  `research/data/paper_assumptions.jsonl`,
  `news/data/screens.jsonl`, `news/data/jev_screens.jsonl`,
  `news/data/articles.jsonl`,
  `network/data/works.jsonl`, `network/data/stances.jsonl`,
  `network/data/people.jsonl`, `network/data/cluster_labels.jsonl`, and everything under
  `content/data/` are never rewritten or re-collected: records
  are keyed and deduped on ingest, entries that vanish upstream are flagged
  (`active: false`), never deleted, and enrichments (classifications,
  summaries, stances) are never overwritten by collectors. Stance revisions
  append a new dated record; the latest wins at export.
  (`network/data/authors.jsonl` and `coauthorships.jsonl` are *derived* —
  regenerated by `build_network.py`, like `report/`. The one documented
  exception to append-only is `briefing/briefings/*.md`: generated artifacts
  whose pending lede marker `merge_briefing.py` fills in place, like
  `report/`.)
- **Fixed taxonomies.** Sector categories, research themes, news topics and
  regions (`news/scripts/collect.py: TOPICS`, `REGIONS`), and the stance
  claims/values (`build_network.py: CLAIMS`, `STANCE_VALUES`) are frozen so
  daily increments stay comparable. Merge scripts
  (`merge_classifications.py`, both `merge_summaries.py`, `merge_stances.py`)
  validate enums on the way in — extend them, don't bypass them. The
  editorial enums (`content/scripts/merge_content.py`: personas, levels,
  step/resource kinds) and the paper-explainer method types
  (`research/scripts/merge_explainers.py`: METHOD_TYPES, plus a
  characterization/hype deny-list and plain-text-only fields) are frozen the
  same way, as are the paper decision models
  (`research/scripts/assess.py`: DESIGNS, criterion weights, tier cuts,
  decision matrix, plus the always-core benchmark set in
  the `research/data/references.jsonl` store marked `"benchmark": "core"`) and the appraisal enums
  (`research/scripts/merge_appraisals.py`: ratings, RED_FLAGS) and the
  scope-screen verdicts (`assess.py: SCREEN_VERDICTS`, in/out) and the five
  debate questions (`scripts/debate.py: QUESTIONS`). Stances
  additionally require cited evidence (paper keys or quote+URL) — a
  documented-positions-only rule, never sentiment about persons. That rule
  extends to all editorial content: explainer/claim-note/bio records without
  sources are rejected by their merge scripts (`merge_content.py`,
  `merge_bios.py`, `merge_briefing.py`), bios are documented-facts-only
  (characterization language rejected), stance/profile displays always print
  their denominator, and every editorial artifact is labeled AI-written on
  the site (linking `/about/`).
- **Self-contained HTML.** `report/index.html` and every site page embed all
  CSS/JS/data inline — no CDNs, no external fonts. The only runtime calls are
  the search box and newsletter form to our own Convex backend, and (when
  `POSTHOG_KEY` is set at build time) anonymous activity events to PostHog's
  capture API; every page still renders fully without either.
- **Activity tracking follows the Activity Schema** (added 2026-10-19 at the
  owner's request). Browser events come from the inline `ANALYTICS_JS` in
  `site/build.py` (no posthog-js); API, MCP and newsletter events from
  `convex/analytics.ts`. The MCP server also sends PostHog MCP Analytics
  (`$mcp_tool_call` etc., `@posthog/mcp` in `convex/mcp.ts`, Convex env
  `POSTHOG_MCP_TOKEN`, the same project 311635 as `POSTHOG_KEY`; Bob, 2026-12-17), outside the Activity Schema. Every event carries `entity`, `activity`, `ts`,
  `feature_json`, `link`, `anonymous_customer_id` (+ `activity_occurrence` in
  the browser); the event name is the activity in past-tense snake_case
  (`searched`, `clicked_outbound_link`, `called_mcp_tool`), except page views
  and leaves, which use PostHog's `$pageview`/`$pageleave`. Log new
  interactions with `window.__track(activity, features)`. Never send emails,
  form contents other than search words, scores, or person profiles
  (`$process_person_profile: false`); honor Do Not Track / GPC.
- **Scores and subscribers stay private.** The Convex mirror receives only
  published records without scores (`sync.ts` rejects any that carry one), and
  no public query, export or MCP tool reads the `subscribers` table or the
  pipeline stores (`storeRows`/`storeDocs`, which hold full records with
  scores and are reachable only through `convex/store.ts`'s internal
  functions with the deploy key; `/api/status` shows only store names and
  write times). A
  newsletter issue is never sent without an explicit approve call. Follow the existing CSS
  custom-property palette (incl. dark-mode variables) for new pages.
- **AI-in-the-loop via `--pending` / merge.** Scripts never call LLM APIs.
  Instead a script emits pending items as JSON, the scheduled Claude session
  does the classification/summarization itself, and a merge script validates
  and writes the results. Preserve this pattern for new enrichment tasks.

## Daily pipelines (run by scheduled Claude Routines)

Signatures:

```bash
python3 scripts/scrape.py                 # fetch + dedupe → data/signatures.jsonl
python3 scripts/scrape.py --pending       # unclassified entries (JSON)
# → classify {id, category, country}, then:
python3 scripts/merge_classifications.py <classifications.json ...>
```

(`scripts/report.py` still regenerates `report/`, but the dashboard is no
longer on the site, so the routine skips it.)

Research:

```bash
python3 research/scripts/collect.py            # sources → papers.jsonl
python3 research/scripts/collect.py --pending  # top unsummarized papers (JSON)
# → write 2-3 sentence summaries, then:
python3 research/scripts/merge_summaries.py <summaries.json>
python3 research/scripts/collect.py --pending-explainers  # papers lacking a structured explainer (JSON)
# → write {key, question, approach, findings, limitations, method_type},
#   grounded ONLY in the emitted abstract (no outside claims), then:
python3 research/scripts/merge_explainers.py <explainers.json>
python3 research/scripts/assess.py --pending-appraisals  # papers lacking an appraisal (JSON)
# → rate {key, design, identification, sample, transparency, generalizability,
#   relevance, decision_relevance (high|medium|low|unclear), red_flags, rationale},
#   grounded ONLY in the emitted abstract, then:
python3 research/scripts/merge_appraisals.py <appraisals.json>
python3 research/scripts/assess.py --pending-screens  # papers lacking a debate-scope screen (JSON)
# → judge {key, questions, verdict, reason} from title + abstract: which of
#   the five debate questions (scripts/debate.py: productivity, jobs,
#   inequality, regulation, pace) the paper bears on; verdict "in" exactly
#   when that list is non-empty. "out" for papers that only use AI as a tool,
#   CS/AI method papers, AI governance with no bearing on the questions,
#   non-AI papers and non-papers. Then:
python3 research/scripts/merge_screens.py <screens.json>
python3 research/scripts/assess.py             # evaluate → research/ASSESSMENT.md
                                               #   + research/data/decisions.csv
python3 research/scripts/digest.py             # digest (published papers only) + README
python3 network/scripts/fields.py              # new published papers' OpenAlex authors →
                                               #   economist / computer scientist / other
python3 research/scripts/datapoints.py --pending  # published papers lacking chart data points (JSON)
# → extract {key, points:[{claim, measure, unit, value, low?, high?, horizon?,
#   region?, label, quote}]} or {key, none: true}: only numbers the abstract (or
#   the evidence-table row) states, each with its verbatim quote, then:
python3 research/scripts/merge_datapoints.py <datapoints.json>
python3 research/scripts/arguments.py --pending   # ~30 papers lacking main-argument coding (JSON)
# → {key, question, arguments: [{argument, quote}]} or {key, question, none: true}, quotes
#   verbatim from the emitted texts (see "The main arguments" below), then:
python3 research/scripts/merge_arguments.py <arguments.json>
python3 research/scripts/paper_map.py --pending-labels   # research-map areas without a name (JSON)
# → [{question, group, label, evidence}] (see "The research map" below), then:
python3 research/scripts/paper_map.py --merge <labels.json>
```

The last four steps (main arguments and map names) are part of every daily
run since 2026-11-22 (Bob: "Yes run it daily"); both emitters print an empty
list when nothing is due.

Summary of the day (daily since 2026-11-27, Bob: "a tab in the daily summary
... a small summary of the articles and news found for that day, include
references, and try to group topics"): after the news steps below, write the
Summary tab of `/today/` (`/today/summary/`, `/today/<date>/summary/`):

```bash
python3 content/scripts/daily_summary.py --pending   # the new published papers + news (JSON, max 40)
# → {date, groups: [{label (1-5 plain words, a topic), text (1-4 plain sentences
#   citing the group's items as [1], [2] … by position), items: [key, ...]}]}:
#   1-6 groups covering every item once, every item cited, grounded only in the
#   emitted title + text (every number must be stated by an item its sentence
#   cites), written for readers new to the subject, then:
python3 content/scripts/daily_summary.py --merge <summary.json>
```

The pool is published items added in the last 3 days and never summarised
before (papers dated within 7 days, news within 2), so it is mostly yesterday's
finds that Jev has screened since; today's finds come tomorrow. `--pending`
prints an empty list when the day is done or nothing is new.

Source standing (added 2026-11-03 at Bob's request: "rank the research papers
by source, the site needs to provide a guide to the top research";
`research/scripts/source_rank.py`): every paper gets one label for where it
appeared, from the frozen `TIERS` (top journal, leading field journal, leading
working-paper series, ranked journal, AI lab or institute, book/report/
commentary, preprint, unranked journal, venue not recorded), taken from public
rankings economics departments use: the "top five" plus Science and Nature,
the Tinbergen Institute A list (as printed in DNB's journal list), the
RePEc/IDEAS aggregate rankings of journals (top 60 leading, top 300 ranked)
and working-paper series (top 150), and CORE A* CS venues. It describes the
venue, not the paper, and is shown on the site (paper pages, the research
library's Source filter and "Top sources first" sort, `/about/#source-ranking`);
"Key papers first" orders by it within each curation tier. It never enters
`assess.py`'s decision models. The RePEc snapshot lives in the
`research/data/source_ranks.jsonl` store (derived, rewritten by
`source_rank.py --refresh`, about once a year); `--ls` counts published papers
per tier, `--why "<venue>"` explains one. `collect.py`'s "venues" source
watches the top and leading journals (`source_rank.OPENALEX_VENUES`) for AI
papers on the economy, newest first; backfill with
`collect.py --sources venues --days N --venue-pages K` (done 2026-11-03 for
2023 onward: 118 papers, 79 screened in).

Reader picks (added 2026-10-23 at Bob's request): links Bob saves in his
Refader bookmark manager (the REFADER MCP connector) are a source. Each daily
run lists the bookmarks saved since the newest `refader` row in the
references store (`list_bookmarks`, newest first), keeps the papers, reports
and articles that bear on one of the five debate questions, and ingests them:

```bash
python3 research/scripts/references.py ls refader        # what is already in
python3 research/scripts/references.py add refader <refs.json>   # scratch input
python3 research/scripts/fetch_references.py refader     # → papers.jsonl
```

Unlike the other reference lists these are not `curated`: they are tagged
`found_via: "refader"` and need both scope screens like any collector find
(`fetch_references.py: SCREENED_LISTS`). Off-topic bookmarks (products,
funding calls, CS methods) are skipped and never stored.

Newsletters (added 2026-11-01 at Bob's request): the project subscribes to
newsletters at `sources@aifaultline.com`, a Resend inbox of its own (replies
to our own issue stay at `briefing@`). `convex/sources.ts` reads every email
there (`/resend-webhook` routes by recipient), drops the newsletter's own
links (unsubscribe, share, social, view in browser; `convex/sourceLinks.ts`)
before opening anything, follows click trackers to their targets, and appends
one row per email to the `research/data/inbox_mails.jsonl` store. Each daily
run judges the new links:

```bash
python3 research/scripts/inbox.py --pending   # unjudged links + email text; known links skipped
# → {url, verdict: paper|news|skip, reason, ref: {title, ...} | news: {title, ...}}, then:
python3 research/scripts/inbox.py --merge <triage.json>   # verdicts → inbox_triage.jsonl,
                                              #   papers → `newsletters` list, news → articles.jsonl
python3 research/scripts/fetch_references.py newsletters
python3 research/scripts/inbox.py --ls        # emails, link counts, verdicts
```

Keep a link only when it is a paper, report or article on one of the five
debate questions. Both kinds are tagged `found_via: "newsletters"` (+
`found_in`: the newsletter) and need both scope screens to publish. A
subscription confirmation is never clicked blindly: Convex emails Bob the
confirm link, unless the sender's domain is in the Convex env
`SOURCES_AUTOCONFIRM`; `--pending` also lists confirmations still waiting.
To subscribe to a new newsletter, sign up `sources@aifaultline.com` on its page.

X accounts (added 2026-11-28 at Bob's request, after checking
github.com/SamuelZ12/research-sources): researchers and labs often share a new
paper on X first. `research/scripts/x_source.py` reads the recent posts of the
accounts in `X_ACCOUNTS` (profiled researchers, writers, labs; each handle
checked by hand) through FxTwitter's public API (no login, no key; X's own API
is paid and its search needs a signed-in session, so neither is used) and keeps
the posts that link outside X in the `research/data/x_posts.jsonl` store. Each
daily run judges the new links exactly like newsletter links:

```bash
python3 research/scripts/x_source.py              # last 3 days' posts → x_posts.jsonl
python3 research/scripts/x_source.py --pending    # unjudged links + post text; known links skipped
# → {url, verdict: paper|news|skip, reason, ref: {title, ...} | news: {title, ...}}, then:
python3 research/scripts/x_source.py --merge <triage.json>   # verdicts → x_triage.jsonl,
                                              #   papers → `x_accounts` list, news → articles.jsonl
python3 research/scripts/fetch_references.py x_accounts
python3 research/scripts/x_source.py --ls        # posts and links per account, verdicts
```

Keep a link only when it is a paper, report or article on one of the five
debate questions; the post's wording is context, never evidence or anyone's
position. Posts are never shown on the site. Both kinds are tagged
`found_via: "x_accounts"` (+ `found_in`: the account) and need both scope
screens to publish. FxTwitter is unofficial: an account it fails to answer is
skipped and listed at the end of the run. To follow another account, check
the handle (FxTwitter `/2/profile/<handle>/statuses` names the right person)
and add it to `X_ACCOUNTS`.

Summary quota: ~10/day until the backlog clears, prioritizing papers cited in
the living paper's evidence table or referenced by paths/claim pages, then
top-scored.

Search → evaluate → publish: `assess.py` is the publish gate. Scope is the
five debate questions on `/debate/` (Bob, 2026-10-20: a paper or news item
unrelated to all of them is out). Only papers whose decision is core,
supporting, caution or background *and* whose Claude screen says "in" *and*
whose Jev verdict says "in" (both must say in; plus benchmarks, curated
backfills and papers the guide cites) reach the site and the digest; low
priority, off-topic ("out" by either), not-yet-screened and no-abstract
papers are held in the store and re-evaluated every run. News items need the
news model's publish plus both screens' "in" the same way. Only the latest
debate-scoped screen per key counts (`scripts/debate.py: latest_scoped`), so
a newer evaluation always replaces an older one.
Jev (`convex/jev.ts`, Jevex component, Convex AI Gateway) scores every paper
and news item the sync sends (`screenPapers`, `screenNews`) on each debate
question and writes its verdict (in = any question >= 0.5) into the
`research/data/jev_screens.jsonl` / `news/data/jev_screens.jsonl` stores in
Convex; the session never writes them. Jev alone is not enough: on the first
full pass (2026-10-20) it agreed with the Claude screen on 71% of papers and
82% of news, letting in AI-as-a-tool, CS-method and general AI-governance
papers.
Every paper's in/out call is stored in `research/data/decisions.csv`.

Screen quota: every new paper each day (default limit 40); an unscreened
paper waits instead of publishing; the first pass (2026-10-20) screened all 313
then-live papers. The scores and decisions themselves are never shown on the site.

Appraisal quota: ~5/day (the emitter's default limit), guide-cited papers
first, then papers whose rule-based validity sits nearest a tier boundary
(where an appraisal moves the decision most). Every paper is scored by the
rule layer regardless, so the backlog is permanent by design. The decision
models are a curation aid (how much weight a design can bear, how useful a
paper is to this guide), never a verdict on authors; see `research/PLAN.md`.

Explainer quota: ~5/day (the emitter's default limit), prioritized by
likelihood of being read: papers cited elsewhere in the guide first, then
already-summarized papers, then top-scored. These records power the
question/approach/findings storyboard on `/research/p/<slug>/` overview
pages; papers without one still get a full metadata-driven overview, so the
permanent backlog is by design.

Data-point quota: ~30/day (the emitter's default limit; raised from 10 on
2026-11-03, Bob: "ramp up the coding"): the core benchmark
forecasts first, then evidence-table papers, then papers Jev codes as
addressing a claim. The points (`research/data/paper_datapoints.jsonl`) feed
per-question charts such as forecasts of AI's effect on growth by publication
date; `datapoints.py --claim <claim>` prints them, and `--gaps` lists
published productivity evidence missing from the living paper's table.

Clairic first pass (`convex/clairic.ts`, added 2026-10-20 at Bob's request):
on every sync each paper with a new or changed abstract (plus, for a curated
forecast, the verbatim full-text excerpts on its reference row) gets one call to
Cloudflare Workers AI's Clairic model (`@cf/cloudflare/clairic`, Convex env
`CF_ACCOUNT_ID` / `CF_TOKEN`), which returns typed numbers with a confidence
each. Every call is traced in `research/data/clairic_runs.jsonl` (exact
request, abstract sha256, model, fieldset version, full response) and every
number is one normalised row in `research/data/clairic_datapoints.jsonl`
(`point_id` = `run_id:field`, claim/measure/unit from merge_datapoints.py's
enums, quote + character span, confidence, accepted or why not). A point is
accepted at confidence >= 0.6 with its number stated in an abstract sentence,
not zero and not given for several fields at once
(10/10 correct in the 2026-10-20 test, 15/33 below that). `datapoints.py`
counts accepted points from a paper's latest run after re-running
`merge_datapoints.validate()` on them; a session record for the same paper
always wins, and `--pending` lists Clairic-covered papers last (with Clairic's
points attached). Only Convex writes the clairic stores. Bump `FIELDSET` in
`clairic.ts` when a field or an acceptance rule changes; every paper is then re-extracted.

Jev as second reader (`convex/jevCoding.ts`, added 2026-10-20 at Bob's
request): on every sync Jev codes every paper's finding on each of the five
claims (supports / mixed / contradicts / not_addressed →
`research/data/paper_stances.jsonl`), checks whether each coded researcher
stance's cited evidence documents the position
(`network/data/jev_stance_checks.jsonl`), and re-reads the evidence table's
strand (`research/data/jev_evidence_checks.jsonl`). Only Convex writes these
stores; the session never does. Jev never overwrites Claude's coding.

News:

```bash
python3 news/scripts/collect.py            # Firecrawl search + RSS + podcasts → articles.jsonl
python3 news/scripts/collect.py --pending  # top unsummarized articles (JSON)
# → write 1-2 sentence summaries (may correct topic/region), then:
python3 news/scripts/merge_summaries.py <summaries.json>
python3 news/scripts/assess.py --pending-screens   # items lacking a debate-scope screen (JSON)
# → same {key, questions, verdict, reason} judgment as for papers, then:
python3 research/scripts/merge_screens.py --news <screens.json>
python3 news/scripts/assess.py             # evaluate: publish or hold → news/ASSESSMENT.md
python3 news/scripts/digest.py             # digest (published articles only) + README
```

AI economic indicators (daily; cheap, ~30 s; sources publish monthly to yearly):

```bash
python3 indicators/scripts/collect.py        # fetch → series.jsonl, exposure.jsonl, rescore evidence.jsonl
python3 indicators/scripts/collect.py --ls   # every series, its last period and value
python3 indicators/scripts/evidence.py       # latest test result per indicator and region
```

One failing source does not stop the others (the run lists it at the end).

Network (weekly, after the research run):

```bash
python3 network/scripts/backfill_openalex.py        # seed authors' works → works.jsonl
python3 network/scripts/build_network.py            # → authors.jsonl + coauthorships.jsonl
python3 network/scripts/build_network.py --pending-stances  # authors needing stances (JSON)
# → classify stances (claim/stance/confidence/rationale/evidence), then:
python3 network/scripts/merge_stances.py <stances.json>
python3 network/scripts/export_graph.py             # → network/graph.json (+ network stats,
                                                    #   + a row in netstats_history.csv)
python3 network/scripts/graph_stats.py --check      # must print "ok"
python3 network/scripts/graph_stats.py --pending-labels  # clusters without a topic label (JSON)
# → name each by the topic of its members' joint papers {cluster, label (1-5 words),
#   evidence: [>= 2 joint-paper titles]}, never by person or rank, then:
python3 network/scripts/merge_cluster_labels.py <labels.json>
```

Research fields (added 2026-10-28 at Bob's request): `network/scripts/fields.py`
classifies every map researcher and every author of a published paper as
`economics` / `computer_science` / `other` / `unknown` (frozen,
`fields.py: FIELDS`) by a fixed rule on their OpenAlex topic counts (economics +
business/management vs computer science, larger share >= 0.25), no LLM. Rows go
to `network/data/fields.jsonl` (keyed by OpenAlex author id, latest wins) and
each published paper's OpenAlex authorships to `network/data/paper_authors.jsonl`
(both append-only). `/authors/network/` colours by field, filters to
economist–computer scientist pairs (`#cross`), and shows the share of published
papers with both among their authors (`fields.blended`, recomputed every build).

Clusters are the Leiden groups of more than 3 people (Bob, 2026-10-21:
smaller ones are not shown). Their labels on `/authors/network/` are
AI-written and stored with the members they were written for, so a label
follows its group when the weekly rebuild renumbers clusters (matched by
member overlap >= 0.5, `graph_stats.match_labels`); an unlabelled cluster
shows as "Cluster N" until the next run names it.

The network statistics (PageRank, betweenness, steps from the centre, Leiden
clusters) are recomputed by `export_graph.py` every week and again by
`site/build.py` on every build, so the site always matches the current
graph; `data-freshness.yml` runs the `--check` daily.

Stance quota: 50/day, every day (`--pending-stances`, default limit 50;
Bob, 2026-11-03; was ~15/week), prioritizing profile targets, top-degree nodes, and
authors of macro-projection papers (documented disagreement is likeliest
there). Authors with no topical paper to cite are skipped until one
arrives (`pending_stances`). `--pending-stances` also lists `recheck`: coded stances whose cited
evidence Jev scored below 0.5 on "documents the position"; append a revision
with evidence that does document it, or `unknown` when none can be cited. An `unknown` record is only an internal
"reviewed, nothing documented" marker: the site never shows it, and the
claim stays open on the profile and the map (Bob, 2026-11-03: "leave open
if there is nothing to report").

Claim notes (roughly biweekly; see `content/PLAN.md`):

```bash
python3 content/scripts/pending.py --type claim_note  # claims due a refresh (JSON)
# → write the records (evidence-cited, markdown subset only), then:
python3 content/scripts/merge_content.py --type claim_note <records.json>
```

Essentials (every two weeks, with the claim notes; added 2026-10-29 at Bob's
request: "limited time, not limited understanding"): one set for the whole
debate and one per debate question, each with up to five key papers, figures
(checked data points only), people and sources (collected researcher
newsletters by outlet name, or outside aggregators by `resources.jsonl` id),
shown on `/essentials/` and `/essentials/<question>/` with a time filter
(10 minutes / 1 hour / an afternoon) and as a block on each question page.

```bash
python3 content/scripts/pending.py --type essentials   # sets missing or > 14 days old, with ranked candidates (JSON)
# → pick 3-5 per list and write one plain "why" line each (no ranking words,
#   no markup), then:
python3 content/scripts/merge_content.py --type essentials <records.json>
```

`content/scripts/essentials.py: validate` rejects unpublished or out-of-scope
picks, a second paper by the same lead author, paper or people lists that do
not span the question's sides (when the published pool has both), no paper
from the last year, figures from fewer than two papers, silent newsletters
(no in-scope post in 60 days), fewer than two outside aggregators in the
"all" set, and superlatives ("best", "leading", "landmark"…). The candidate
signals (citations, cited by the guide, benchmark, centrality) are internal
and never shown. Bob can ask for a pick to be pinned or dropped; the next
refresh honours it.

Why they disagree (added 2026-10-31 at Bob's request: the site's key purpose
is to show why experts who see the same developments reach different
conclusions; plan in the project's `why-they-disagree/plan.md`). Each
published paper's assumptions on fixed drivers (`research/scripts/assumptions.py:
DRIVERS`: task exposure, adoption speed, substitution, capability path,
reallocation, bottlenecks, method, time horizon, distribution; frozen) are
coded with a verbatim quote and read again by Jev, and one crux note per
question names the 3-5 drivers that separate the papers. They render as the
"Why they disagree" section on `/debate/<q>/` (`site/disagree.py`), replacing
the claim note's "Where views differ", with every count against its
denominator and an economist / computer scientist table.

```bash
python3 research/scripts/assumptions.py --pending   # ~30 papers/day (any published paper with text;
                                                     #   curated, benchmark and charted first)
                                                     #   lacking coded assumptions,
                                                     #   plus `recheck`: quotes Jev scored < 0.5
# → {key, assumptions: [{driver, value, quote}]} (quote verbatim from the emitted
#   texts) or {key, none: true}, then:
python3 research/scripts/merge_assumptions.py <assumptions.json>
python3 research/scripts/assumptions.py --agreement # Jev vs session per driver
# every two weeks, with the claim notes:
python3 content/scripts/pending.py --type crux_note
python3 content/scripts/merge_content.py --type crux_note <records.json>
```

Jev (`convex/jevCoding.ts`) codes every paper's drivers into
`research/data/jev_assumptions.jsonl` and checks each session quote into
`research/data/jev_assumption_checks.jsonl` on every sync; the session never
writes them. A Jev value counts on the site only where the session has none
and Jev agrees with the session on that driver >= 75% of >= 10 overlapping
papers at confidence >= 0.7 (`assumptions.coded()`).

The main arguments (added 2026-11-22 at Bob's request: "a broad overview to
orient the user in the main arguments for and against", "a guide for people not
very familiar with the topic"; assessment in the project thread "Group arguments
for and against productivity gains"). An argument is the reason a paper gives for
its answer (bottlenecks, gains come late, measured task speed-ups…), unlike a
driver, which is what it assumes. `research/scripts/arguments.py: ARGUMENTS`
holds a frozen, plain-language list per question with a side each (all five
questions since 2026-11-22; ids unique across questions; `--ts` regenerates
`convex/argumentList.ts` from it, a test checks they match). Each paper is coded with a
verbatim quote per argument into `research/data/paper_arguments.jsonl`
(append-only, latest per paper and question wins). They render as "The main
arguments" on `/debate/<q>/`, before "Why they disagree" (`site/main_arguments.py`:
two columns by side, counts against the papers read, choosing an argument shows
its papers with the quoted sentence), as "Arguments it makes" on paper pages, and
as the research library's Argument filter (`?argument=<id>`). Embedding clusters
(UMAP + k-means) found topics, not arguments, so the groups are coded, not
clustered. Daily, after the screens (~30 papers):

```bash
python3 research/scripts/arguments.py --pending [--question productivity]
# → {key, question, arguments: [{argument, quote}]} or {key, question, none: true}, then:
python3 research/scripts/merge_arguments.py <arguments.json>
python3 research/scripts/arguments.py --ls      # papers per argument
```

Jev reads the same arguments as a second reader (`convex/jevCoding.ts`, one
Jevex table per question, `argumentPapers_<q>`, fed by `convex_sync.py:
argument_paper_records`) into `research/data/jev_arguments.jsonl` (written by
Convex only; yes at >= 0.5); `arguments.py --agreement` prints agreement and
Cohen's kappa per argument. Jev never overwrites the session's coding.

The research map (added 2026-11-22, Bob: "publish the umap charts to help
navigation"): `convex/paperMap.ts` lays out each question's published papers
with UMAP (umap-js, seeded) on their Ask embeddings and groups them with
k-means (3-6 areas, about one per 35 papers) into the derived doc
`research/data/paper_map.json`, updated after every embedding run: new papers
join the area of their 5 nearest neighbours, and a full refit runs weekly or
when more than 15% of the papers changed (`paperMap.ts: update`), so areas and
their names stay put between refits. Area names
are AI-written through pending/merge and stored with their members in
`research/data/paper_map_labels.jsonl` (append-only; a name follows its area
when a rebuild renumbers it, member overlap >= 0.5). `site/research_map.py`
draws "Map of the research" on `/debate/<q>/` after the main arguments: every
dot links its paper, areas can be highlighted, and choosing an argument shows
where its papers sit. It shows topics, not sides, and says so. Daily (only
unnamed areas are listed):

```bash
python3 research/scripts/paper_map.py --pending-labels
# → [{question, group, label (1-5 plain words, a topic, never a side or ranking),
#    evidence: [>= 2 titles from the area]}], then:
python3 research/scripts/paper_map.py --merge <labels.json>
python3 research/scripts/paper_map.py --ls
```

Glossary terms, explainers, learning paths, and the weekly briefing are no
longer written: the site doesn't show them (see "The public site is
deliberately small" above). Their scripts and stores stay, so they can be
restarted if a section comes back.

Profiles (weekly, after the network run; see `network/PLAN.md`):

```bash
python3 network/scripts/pending_bios.py --limit 8   # top unprofiled authors (JSON)
# → write documented-facts-only bios with sources, then:
python3 network/scripts/merge_bios.py <bios.json>   # → network/data/people.jsonl
```

Site (Render does this on every deploy; locally for preview, with the deploy key):

```bash
python3 site/build.py     # reads the Convex stores → _site/ ; open _site/index.html
```

End of every daily run — the data is already in Convex, so there is nothing
to commit; redeploy the site so it picks up the new data:

```bash
python3 scripts/store.py rebuild   # Render deploy hook (Convex env RENDER_DEPLOY_HOOK_URL)
```

Each Render deploy of `main` (and each `rebuild`) deploys `convex/`, runs
`python3 scripts/convex_sync.py` (`site/render_build.sh`), and builds the
site from the stores. Each Render deploy also refreshes the
week's newsletter draft (`scripts/newsletter_issue.py`: five papers, five news
items, five sources from the week's published items, picked by the curation
models, scores never shown). On Sundays 17:00 UTC Convex mails the owner a
review link (`/newsletter/review`), whose Send button is the only way an issue
goes out besides `POST /newsletter/issues/send` (see `convex/README.md`).
Replies land in a Resend inbox and, via the webhook, in the private `replies`
table (`GET /newsletter/replies`); the daily run can report new ones to Bob.

Daily stats email (added 2026-11-01 at Bob's request, `convex/stats.ts`, cron
07:00 UTC): yesterday's papers and news published/collected, signatures,
subscribers, replies, Ask questions and cost, pipeline freshness (from Convex),
plus visitors, top pages, referrers, API requests, MCP clients and tool calls,
data downloads and RSS fetches (PostHog query API; Convex env `POSTHOG_API_KEY`
must be a personal `phx_` key with read-only query access and
`POSTHOG_PROJECT_ID` the numeric id, 311635). Sent to `NEWSLETTER_OWNER_EMAIL`
only, counts only; `DAILY_STATS=0` turns it off; `npx convex run stats:send
'{"dry": true}'` previews it.

Only code changes are committed and pushed; data never is.

## Monitoring

`.github/workflows/data-freshness.yml` runs `site/check_freshness.py` daily
(and `--convex`, which fails if the Convex mirror, or any one of its public tables, hasn't synced in 2 days).
It reads each store's last write time from the backend's public
`/api/status` (names and times only) and fails (red badge + owner
notification) if `data/history.csv` or `research/data/decisions.csv` (written
by every paper run) is > 2 days stale, `news/ASSESSMENT.md` is > 3 days
stale, or `network/graph.json` is > 9 days stale (weekly rebuild). Claim notes (> 16 days) are also checked.
Essentials and crux notes (> 30 days) are checked too, without failing when missing,
as is `indicators/data/evidence.jsonl` (> 9 days).
If you add a new pipeline with a data artifact, add its freshness check
there. (Deliberate exception: `research/data/paper_explainers.jsonl` has no
freshness check — it is optional enrichment with a permanent backlog by
design, so a staleness alarm would only be noise. The same holds for
`research/data/paper_datapoints.jsonl`, the Jev and Clairic stores, the
newsletter inbox stores (mail arrives only when a newsletter publishes), the X
source stores (`x_posts`, `x_triage`; posts arrive only when the accounts post), the
RePEc snapshot `research/data/source_ranks.jsonl` (rankings move yearly), `research/data/paper_arguments.jsonl`, the research map and its labels, and for
`research/data/paper_appraisals.jsonl`.)

## File map

Paths below that hold data are store names in Convex (see "Data stores").

| Path | What |
|---|---|
| `data/signatures.jsonl` | signature store (id, name, affiliation, source, first_seen, active, category, country) |
| `data/history.csv` | one row per scrape run; feeds the trend chart |
| `report/` | generated aggregate report (`README.md` tables, `index.html` dashboard) |
| `research/seeds.json` | seed institutions + authors distilled from signatures (`build_seeds.py`) |
| `research/data/papers.jsonl` | paper store (key, source, title, authors+institutions, abstract, theme, score, summary, …) |
| `research/data/paper_explainers.jsonl` | per-paper structured explainers: question/approach/findings/limitations/method_type (append-only, feeds `/research/p/<slug>/`) |
| `research/data/paper_appraisals.jsonl` | per-paper AI appraisals: design, criterion ratings, red flags, rationale (append-only, refine the decision models) |
| `scripts/debate.py` | the five debate questions that define scope, and the latest-debate-screen-wins reader |
| `research/data/paper_screens.jsonl` | per-paper Claude scope screen: debate questions + in/out + reason (append-only; "out" holds a paper) |
| `news/data/screens.jsonl`, `news/data/jev_screens.jsonl` | the same two scope screens (Claude, Jev) for news items |
| `research/data/paper_stances.jsonl` | Jev's coding of each paper's finding on the five claims, written by `convex/jevCoding.ts` only (append-only, latest wins) |
| `research/data/inbox_mails.jsonl`, `research/data/inbox_triage.jsonl` | newsletter emails received at sources@ with their links (written by `convex/sources.ts` only), and the session's verdict per link (`research/scripts/inbox.py --merge`; append-only, latest per link wins) |
| `research/scripts/x_source.py`, `research/data/x_posts.jsonl`, `research/data/x_triage.jsonl` | X accounts the guide follows (`X_ACCOUNTS`), their recent posts that link outside X (read through FxTwitter, no key), and the session's verdict per link (append-only, latest per link wins) |
| `research/data/references.jsonl` | curated reference lists (one per debate question since 2026-10-21: `ai_jobs_forecasts`, `ai_pace_forecasts`, `ai_inequality_evidence`, `ai_regulation_views`, each quote checked at the source and grouped by `forecaster`: economist / ai_insider / ai_researcher / public; plus `ai_growth_forecasts`, the core benchmark set from Tom Cunningham's "Forecasts of AI & Economic Growth", with forecaster group economist/ai_insider, chart name and verbatim full-text excerpts; `ai_productivity_review`), via `research/scripts/references.py` (append-only, latest row per ref_id wins) |
| `research/scripts/arguments.py`, `research/data/paper_arguments.jsonl` | the frozen main-argument list per debate question and each paper's arguments with verbatim quotes (`merge_arguments.py`; append-only, latest per paper and question wins); feed "The main arguments" (`site/main_arguments.py`) |
| `convex/paperMap.ts`, `research/data/paper_map.json`, `research/scripts/paper_map.py`, `research/data/paper_map_labels.jsonl` | the research map per question (UMAP + k-means on Ask embeddings, derived, rebuilt by Convex) and its AI-written area names (append-only, matched by members); drawn by `site/research_map.py` |
| `research/data/jev_arguments.jsonl` | Jev's reading of each paper's main arguments per question, written by `convex/jevCoding.ts` only |
| `research/data/paper_assumptions.jsonl`, `content/data/crux_notes.jsonl` | per-paper coded assumptions with verbatim quotes (`merge_assumptions.py`), and one crux note per debate question (`content/scripts/cruxes.py`), both append-only, latest wins; feed "Why they disagree" (`site/disagree.py`) |
| `research/data/jev_assumptions.jsonl`, `research/data/jev_assumption_checks.jsonl` | Jev's reading of each paper's assumptions and its check of each session quote, written by `convex/jevCoding.ts` only |
| `research/data/paper_datapoints.jsonl` | per-paper numbers for the debate charts (claim, measure, unit, value/range, horizon, region, verbatim quote), via `merge_datapoints.py` (append-only) |
| `research/data/clairic_runs.jsonl` | one row per Clairic call: exact request, input sha256, model, fieldset, full response, so each run replays (written by `convex/clairic.ts` only) |
| `research/data/clairic_datapoints.jsonl` | one row per number Clairic extracted, traced to its run (`run_id`), with quote span, confidence and accepted/reason (written by `convex/clairic.ts` only) |
| `research/data/jev_evidence_checks.jsonl` | Jev's second read of the evidence table's strand, direction and is-it-evidence (append-only, review aid) |
| `network/data/jev_stance_checks.jsonl` | Jev's check of each coded stance's cited evidence (documented 0-1), written by `convex/jevCoding.ts` only |
| `research/data/jev_screens.jsonl` | Jev's debate questions + in/out per paper, written by `convex/jev.ts` only (append-only; "out" holds a paper) |
| `research/scripts/source_rank.py`, `research/data/source_ranks.jsonl` | source standing: frozen tiers, curated top/leading journal lists, OpenAlex ids of the watched journals, and the RePEc journal + working-paper series rankings snapshot (derived, `--refresh`) |
| `research/data/decisions.csv` | every paper's publish in/out, decision and screen (derived each `assess.py` run, no scores) |
| `research/scripts/assess.py` | paper decision models: validity + usefulness scores and curation decision (rules + appraisals); renders `research/ASSESSMENT.md` (internal curation aid — deliberately not published on the site) |
| `news/scripts/assess.py` | news publish gate: relevance, source class, evidence, tone → publish/hold; renders `news/ASSESSMENT.md` (not shown on the site) |
| `research/digests/` | one markdown digest per day |
| `news/PLAN.md` | news feed plan + implementation notes (sources, Firecrawl API facts) |
| `news/data/articles.jsonl` | news article store (key, source, title, url, outlet, topic, region, score, summary, …) |
| `news/digests/` | one markdown news digest per day |
| `network/PLAN.md` | author-network graph & visualization plan + implementation notes |
| `network/data/works.jsonl` | seed authors' OpenAlex back-catalog (edge evidence, append-only) |
| `network/data/stances.jsonl` | (author, claim) stances with evidence, dated (append-only) |
| `network/data/cluster_labels.jsonl` | AI-written topic label per co-authorship cluster, with its members and >= 2 joint papers as evidence, via `merge_cluster_labels.py` (append-only; matched to today's clusters by member overlap) |
| `network/data/fields.jsonl`, `network/data/paper_authors.jsonl` | each researcher's field (economics / computer_science / other / unknown) from OpenAlex topics, and each published paper's OpenAlex authors, via `network/scripts/fields.py` (append-only, latest wins) |
| `network/data/people.jsonl` | researcher profiles: role, bio, links, sources (append-only, feeds `/authors/<id>/`) |
| `network/data/netstats_history.csv` | one row per network export: size, main web, average steps, centre, clusters, modularity (derived, tracks change over time) |
| `network/graph.json` | exported graph consumed by `/authors/network/`, incl. per-node network stats + `netstats` (generated) |
| `content/PLAN.md` | editorial layer plan (schemas, enums, editorial rules, quotas) |
| `content/letter.md` | the letter's verbatim text + labeled AI summary (feeds `/about/`) |
| `content/scripts/essentials.py`, `content/data/essentials.jsonl` | Essentials: candidate ranking, merge validation, and the picks per set (append-only, latest per set id wins; feeds `/essentials/`) |
| `content/scripts/daily_summary.py`, `content/data/daily_summaries.jsonl` | the Summary tab of `/today/`: the day's new published items, AI-written topic groups with numbered references (pending/merge, append-only, latest per date wins) |
| `scripts/x_posts.py`, `convex/xPosts.ts` | the day's drafted X posts from the edition, mailed to the owner with "Post on X" intent links (private `xDrafts` table; never posts by itself) |
| `content/scripts/today.py`, `content/data/daily_editions.jsonl` | the daily edition: picker and the frozen keys picked per day (append-only, written by the Render build; feeds `/today/`) |
| `content/data/` | editorial stores: glossary, explainers, paths, claim_notes, resources (append-only) |
| `briefing/PLAN.md` | weekly briefing plan (assembly, lede merge, caps) |
| `briefing/briefings/` | one markdown briefing per ISO week (generated + merged lede) |
| `indicators/data/series.jsonl`, `indicators/data/exposure.jsonl`, `indicators/data/evidence.jsonl` | AI economic indicators: observations per series and period (append-only, latest wins), ILO 2025 exposure per ISCO-08 occupation, and the transformation test per indicator, region and period (derived); `indicators/scripts/`, rendered by `site/indicators.py` at `/indicators/` |
| `site/build.py` | static site generator → `_site/` |
| `site/viewpoints.py` | the question pages' data section: one Cunningham-style timeline per question (`TIMELINES`: growth, jobs at risk, the year AI could match humans, support for rules; 2026-10-21) and, for inequality, lower- vs higher-skilled effects side by side (`pairs()`, points with `subgroup`); also growth-forecast timeline, dot plots, from `datapoints.all_records`, marks green `--gain` / red `--loss` by whether the number shows a productivity gain (time saved counts; Bob, 2026-10-20, the one colour exception besides stance colours), papers by Jev-coded side; the growth timeline groups forecasts as economists (circles) or AI insiders (diamonds) with each group's middle half shaded, dates/groups/names from the references store (Cunningham's grouping, 2026-10-21) |
| `convex/` | Convex backend: schema, mirror ingest, search/API (`content.ts`), MCP server (`mcp.ts`), newsletter (`newsletter.ts`), routes (`http.ts`); see `convex/README.md` |
| `convex/ask.ts`, `convex/askEval.ts` | Ask the guide: agent, retrieval, citation check, limits; the fixed 50-question evaluation set |
| `scripts/lookup.py`, `convex/lookup.ts` | is a URL, DOI, arXiv id or title in? Private CLI (held + why) and public `/api/lookup` + MCP `lookup` (published only) |
| `scripts/store.py`, `convex/store.ts` | the data stores in Convex: Python client (read/write/diff, CLI) and its internal functions |
| `scripts/convex_sync.py` | mirrors the published content into Convex (stdlib; `--dry-run` to inspect); each record carries its source, source category and debate questions for the feeds |
| `convex/feeds.ts` | tailored RSS feeds at `/rss` (question, type, category, source, region, topic), built on the site at `/sources/rss/` |
| `scripts/newsletter_issue.py` | assembles the week's newsletter issue and stores it as a Convex draft |
| `render.yaml`, `site/render_build.sh` | Render static-site hosting (build.py + Quarto) |
| `.agents/skills/hallmark/` | vendored `hallmark` design skill (installed via `npx skills add nutlope/hallmark`; symlinked from `.claude/skills/hallmark`) |
| `.claude/hooks/session-start.sh` | SessionStart hook (web sessions): reinstalls the hallmark skill if the vendored copy is missing |
| `.github/workflows/` | `pages.yml` (deploy), `data-freshness.yml` (dead-man's switch) |

## Practical notes

- The signature CSV URL rotates; `scrape.py` re-extracts it from the page
  each run with a hardcoded fallback. `FIRECRAWL_API_KEY` (optional) enables
  a fetch fallback there and the primary news search in
  `news/scripts/collect.py` (without it the news collector runs RSS-only).
- OpenAlex works without a key, but keyless calls from cloud sessions often
  get HTTP 429; set `OPENALEX_API_KEY` in the environment and
  `research/scripts/collect.py` / `backfill_openalex.py` send it as
  `api_key` (redacted in error output). Its author-entity endpoint is mid-migration
  (returns empty records); match seed authors by name against work
  authorships instead (see `research/PLAN.md`).
- Classification/stance outputs must pass the merge scripts' validation —
  invalid enum values are rejected by design.
- Reports and digests are generated files; edit the generators, not the
  output.
- The site follows the "We Must Act Now design system" (Claude Design,
  applied 2026-10-19 at the owner's request): Stripe palette (white canvas,
  Midnight Ink `#061b31`, Frost hairlines, one Indigo accent `#533afd`), 4px
  radius, light-weight headings, underlined links, no shadows, ruled rows for
  lists and boxes only for destinations, stance colours only in
  `stance_bar()`/`.stance-badge` (leaning = outlined, unknown = dashed). All
  tokens live at the top of `BASE_CSS` in `site/build.py`; keep new text
  colours WCAG AA. Tightened 2026-10-19 at the owner's request ("no fold in
  and outs", fewer font sizes and colours): two text colours (ink and one
  muted grey), type sizes 12/14/16/22/32 (+48 hero), no `<details>`
  fold-outs anywhere (a test enforces it), long lists paged with the shared
  `LIST_JS` pager (`?page=`), list tags as plain text in a kicker line,
  dates as `fmt_date()` ("16 Oct 2026"), and the five claims shown with
  `claim_rows()` on both home and `/debate/`.
  The shared search/reading-panel/chart layer (`site/ux.py`, `ux.js`,
  `ux.css`, PR #19; see `site/UX.md`) uses the same tokens: the 48px hero
  heading is the one display size, labels are 12px uppercase Slate, charts
  are ruled sections, secondary actions are ghost buttons.
- The `hallmark` design skill (anti-AI-slop guidance for building, auditing,
  and redesigning pages) is vendored at `.agents/skills/hallmark/` and loads
  automatically as a project skill. Use it when designing or reworking site
  pages. A SessionStart hook (`.claude/hooks/session-start.sh`, registered in
  `.claude/settings.json`) reinstalls it on web sessions if the vendored copy
  is ever removed; refresh it manually with `npx skills add nutlope/hallmark`.
  The stdlib-only rule applies to the Python pipelines — the skill is
  markdown-only and installs nothing.
