# Convex backend

Search, the agent API, the MCP server and the newsletter for the field guide.
Plan and decisions: `/mnt/project-files/convex/backend-plan.md` in the project
(phases 0, 2, 5a and 5b are what this folder implements).

## How it fits

```
daily routine (Python pipelines) ──scripts/store.py (deploy key)──▶ Convex store tables
        └─ store.py rebuild ──▶ Render deploy hook ──▶ site/render_build.sh
                                  ├─ npx convex deploy          (functions + schema)
                                  ├─ scripts/convex_sync.py     (published content → public tables)
                                  ├─ site/build.py              (reads the stores → _site/)
                                  └─ convex_sync.py --pages     (every page's markdown copy → pageDocs)
Convex
  tables     storeRows, storeDocs, storeMeta            (every pipeline store: the source of truth, private)
             papers, articles, people, claims, pages,  (mirror of everything the site publishes;
             indicators, pageDocs                        Ask and the MCP server read only these)
             decisions, decisionLog                     (every curation in/out call, private)
             subscribers, issues, deliveries            (newsletter, private)
             exports                                    (CSV/JSON downloads in file storage)
  store.ts   internal functions behind scripts/store.py (no public route)
  http.ts    /api/*  /export/*  /rss  /mcp  /newsletter/*  /sync/*  /resend-webhook
  crons.ts   daily 06:00 UTC: rebuild the downloads
```

**Convex is the only data store (since 2026-10-20).** Nothing the pipelines
produce is written to files in git. Each store keeps its old repo path as its
name: JSONL stores are ordered rows in `storeRows` (one JSON record per row;
rewrites are sent as diffs against row hashes), everything else (graph.json,
CSVs, digests, briefings) is a chunked text document in `storeDocs`, and
`storeMeta` has each store's size and last write (public in `/api/status` as
names and times only, for the freshness check). These tables carry the full
records, scores included, so only the internal functions in `store.ts` touch
them, called by `scripts/store.py` over the Convex HTTP API with the deploy
key (`npx convex run` uses the same mechanism). The Python pipelines still
collect, enrich and run the publish gates. The public tables hold a mirror of
the *published* records only: `convex_sync.py` drops scores and `sync.ts`
refuses any record that carries one. Records that leave the publish set are unpublished, never deleted.
Every curation decision is recorded too (added 2026-10-20 at Bob's request:
everything should live in Convex): `decisions` holds the latest publish in/out
call for every collected paper and news item (decision, the model's own
decision, the relevance screen and its reason; no scores), and `decisionLog`
gets one row each time a call changes. Both are private, like the newsletter
tables: no public query, API route or MCP tool reads them; read them in the
Convex dashboard or with `npx convex data decisions`.
Jev (`jev.ts`, the Jevex component on the Convex AI Gateway) scores every row
of the private `screenPapers` and `screenNews` tables on the five debate
questions, writes `jevScores`/`jevQuestions`/`jevVerdict` onto the record's
`decisions` row (next to the Claude screen's `screenQuestions`), and appends
new or changed verdicts to the `research/data/jev_screens.jsonl` /
`news/data/jev_screens.jsonl` stores, which the assess scripts read: a paper
or news item publishes only when the Claude screen and Jev both say "in".
`npx convex run jev:verdicts` lists every current Jev answer (papers and news).

Clairic (`clairic.ts`, Cloudflare Workers AI `@cf/cloudflare/clairic`) reads
every paper abstract the sync sends to `POST /sync/clairic-papers` and extracts
the numbers behind the debate charts. Each call is traced in the
`research/data/clairic_runs.jsonl` store and each number is one row in
`research/data/clairic_datapoints.jsonl`. Needs `CF_ACCOUNT_ID` and `CF_TOKEN`
on the deployment; `npx convex run clairic:status` shows the backfill.
Cited `paper_key`s in profiles, stances and claims carry the `title` and `url`
the site prints, plus `published` (whether `/api/papers/<key>` has the record).

One box (`route.ts`, added 2026-10-31): `GET /api/route?q=` returns
`{route: "search"|"ask", query, keywords, filters: {type?, region?, kind?, question?}, by: "jev"|"rules", confidence?, ms}`. `/api/search?question=` filters papers and news by the flags `qProductivity`…`qPace` (schema.ts: QUESTION_FLAGS), which `sync.ts` sets from each record's `data.questions`, and the debates to that one.
Jev answers four questions about the query (mode, item type, region, podcast)
through the Convex AI Gateway with a 2.5 s timeout and no retries; one- and
two-word queries, errors and low confidence fall back to the rules in the same
file. The home box and `/search/` call it on Enter (site/build.py: ASK_JS).

Ask the guide (`ask.ts`, added 2026-10-21) answers visitors' questions on
`/search/` and the question pages. `POST /api/ask {question, thread?, page?}`
streams newline-delimited JSON events (`start`, `status`, `text`, `done` with
the checked answer and its numbered sources). The agent (`@convex-dev/agent`,
`anthropic/claude-opus-5.5` via the Convex AI Gateway, ZDR routing) has seven
tools: `search_guide` (vector search over the private `askEmbeddings` table
fused with the full-text index, published records only: papers with their
coded findings, assumptions and source standing, news, and sections of every
site page from `pageDocs`), `get_debate` (claim note and stance counts with
their denominator), `get_researcher` (a profile with documented positions and
network facts), `get_indicators` (the AI economic indicators: series, canary
lines and transformation tests, with number ids for figures), `get_numbers`
(every published number on one debate question), `add_figure` and `decline`.
Refs: P- paper, N- news, D- debate question, S- page section, I- indicator,
R- researcher.

**Everything the site publishes is in the public tables (2026-11-09, Bob:
"all data to live in Convex").** Besides papers, news, profiles, claims and the
letter, `convex_sync.py` sends the indicators (`indicators`: every published
series, the NL/EU canary lines the dashboards draw, the latest transformation
test per indicator and region; Stanford's own US series stay out, as in the
downloads) and, after the build, the text of every page (`--pages _site`:
`pageDocs`, one row per section of each page's markdown copy, paper pages
left out since the paper records carry the same). So why they disagree,
Essentials, source pages, light author pages and the dashboards' text reach
Ask and the MCP server with no code per section, and a new page is covered
on the next deploy. Unchanged rows are only re-stamped, not rewritten.
`/api/status` lists each public table's last sync (`mirror`), and
`check_freshness.py --convex` fails when one stops being filled. Tables and charts (added 2026-10-22 at Bob's request): each
published paper carries its checked data points in `data.points`
(`convex_sync.py: point_fields`, the numbers the question pages chart, each
with its verbatim quote); the model picks numbers by id (`V-…`) and the server
builds the figure from the stored numbers, so a chart or table can only show
what a cited source states. Figures arrive in `done.figures` and sit where the
answer's `[F1]` marker is; the model may also write one small Markdown table
for non-numeric comparisons, its refs checked like any others. After the answer every cited ref must be a record retrieved in that
conversation and still published; unknown refs are dropped, and an answer with
none left becomes "no evidence". Switches and limits: `ASK_ENABLED=1` (off by
default; `GET /api/ask/status` tells the site), `ASK_DAILY_BUDGET_USD` (default
15, counted from the gateway's reported cost in `askBudget`), `ASK_MODEL`, rate
limits per visitor (daily-rotating anonymous hash, never stored) and overall.
Questions and answers are kept in the private `asks` table indefinitely;
`npx convex run ask:recent` lists them (with any tool `errors`), `ask:usage` the daily spend.
Embeddings refresh after every `/sync/finish` and daily at 06:15 UTC; the
gateway can't be called with a CLI deploy key, so start a run with
`npx convex run ask:kickEmbeds` (it schedules the action). The evaluation set:
`npx convex run askEval:start '{"set":"eval-<date>"}'` (or pass `items` to run your own questions).

The downloads on the site's `/data/` page (added 2026-10-20 at Bob's request) are
built in Convex by `exports.ts` from the published mirror only (the API's own
record shapes, so no scores or private tables) and kept in Convex file storage,
one file per export; nothing is committed to the repo. They are rebuilt after
every `/sync/finish` and by the daily cron in `crons.ts`. A request for a file
that does not exist yet (fresh deployment) schedules a build and answers 503.

The site's search box, reading panels and debate workspace (`site/ux.js`) read
this API at runtime; the pages themselves carry no content payload.

Later phases (collectors as Convex crons, decision models in Convex) are in
the plan and not built yet.

## Routes

| Route | Who | What |
|---|---|---|
| `GET /api/search?q=&type=&limit=` | public | full-text search over papers, news/podcasts, authors, claims |
| `GET /api/papers`, `/api/papers/<key-or-slug>` | public | recent papers, one paper with explainer |
| `GET /api/news?kind=&topic=&region=` | public | recent news and podcast episodes |
| `GET /api/authors`, `/api/authors/<id>` | public | profiles with documented positions |
| `GET /api/claims`, `/api/claims/<id>` | public | the five claims, claim notes, stance counts with denominator |
| `GET /api/lookup?q=` | public | is this URL, DOI, arXiv id or exact title published? Matches with page links, else `on_site: false` plus similar items (`lookup.ts`; held items read as not on the site; the private answer is `scripts/lookup.py`) |
| `GET /api/indicators?region=&kind=`, `/api/indicators/<id>` | public | the AI economic indicators (series, canary lines, transformation tests), one with every observation |
| `GET /api/page?path=/debate/jobs/` | public | the full text (markdown) of any published page |
| `GET /api/letter`, `/api/status`, `/api/openapi.json` | public | letter, last sync and per-table sync (`mirror`), API description |
| `GET /export/`, `/export/{papers,authors}.{csv,json}` | public | downloads of the annotated papers and researcher profiles (manifest, files) |
| `GET /rss?question=&type=&category=&source=&region=&topic=&limit=` | public | RSS 2.0 feed of the newest matching published items (`feeds.ts`; comma lists match any value; built on the site at `/sources/rss/`) |
| `POST /mcp` | public | MCP server (streamable HTTP, stateless, read-only tools) |
| `POST /newsletter/subscribe` | public | signup form (JSON or form post; rate limited, honeypot) |
| `POST /api/share` | public | email a published paper or question page to one address (JSON `{to, path, name?}`; built from our record, rate limited per client/recipient/day, honeypot; `share.ts`) |
| `GET /newsletter/confirm?token=` | public | double opt-in confirmation |
| `GET`/`POST /newsletter/unsubscribe?token=` | public | button page / one-click unsubscribe (RFC 8058) |
| `POST /resend-webhook` | Resend (svix signature) | delivery, open, click, bounce and complaint events (to the component) and replies (`inbox.email.received`, `email.received`) |
| `GET`/`POST /newsletter/review?week=&token=` | week token | owner's review page: draft preview, subscriber count, latest replies; the POST button approves and sends |
| `POST /sync/start`, `/sync/upsert`, `/sync/finish` | `SYNC_SECRET` | the mirror |
| `POST /sync/decisions` | `SYNC_SECRET` | record every paper/news in/out decision (private tables) |
| `POST /newsletter/issues` | `SYNC_SECRET` | store/overwrite a draft issue |
| `POST /newsletter/issues/send` | `SYNC_SECRET` | **approve and send** an issue |
| `POST /newsletter/issues/notify` | `SYNC_SECRET` | mail the owner the review email now (`{"week", "force"}`) |
| `GET /newsletter/overview` | `SYNC_SECRET` | subscriber counts, recent issues, reply counts (no addresses) |
| `GET /newsletter/replies?limit=` | `SYNC_SECRET` | the latest replies (sender, subject, new text, issue) |

Add the MCP server to Claude (or any MCP client) by URL:
`https://api.aifaultline.com/mcp` (production; the Convex custom domain for
HTTP actions, added 2026-11-01, set as the deployment's default so
`process.env.CONVEX_SITE_URL` returns it). The original
`https://scintillating-mole-733.eu-west-1.convex.site/mcp` keeps working.

Deployments (team ramp-up, project ai-economy, region eu-west-1): production
`scintillating-mole-733`, dev `sleek-ladybug-409`. The site URLs include the
region (`<name>.eu-west-1.convex.site`); without it every route returns 404.

## Environment variables (Convex deployment)

| Variable | Needed for |
|---|---|
| `SYNC_SECRET` | the `/sync/*` and newsletter admin routes (long random string) |
| `SITE_URL` | absolute links in API results and emails (default: the GitHub Pages URL) |
| `RENDER_DEPLOY_HOOK_URL` | `store:rebuildSite` (`python3 scripts/store.py rebuild`): redeploys the site after each daily run |
| `RESEND_API_KEY` | sending email |
| `NEWSLETTER_FROM` | `AI Fault Line <briefing@aifaultline.com>`; the domain must be verified in Resend, and this address should be the Resend inbox that collects replies |
| `NEWSLETTER_REPLY_TO` | optional: a different reply address (also a Resend inbox) |
| `NEWSLETTER_OWNER_EMAIL` | where the Sunday review-and-send email goes (unset = no review email) |
| `RESEND_WEBHOOK_SECRET` | the signing secret of the Resend webhook pointing at `/resend-webhook` |
| `RESEND_TEST_MODE` | set to `false` to mail real addresses (default: Resend test addresses only) |
| `POSTHOG_KEY` | PostHog project API key (`phc_…`): logs API, MCP and newsletter activity (`analytics.ts`); unset = no tracking |
| `POSTHOG_HOST` | PostHog ingestion host (default `https://eu.i.posthog.com`; US projects: `https://us.i.posthog.com`) |
| `POSTHOG_MCP_TOKEN` | Project token of the PostHog project for MCP Analytics (`mcp.ts`, `@posthog/mcp`): `$mcp_tool_call`, `$mcp_initialize`, `$mcp_tools_list` per `/mcp` request, anonymous, flushed before each response; unset = off. Adds the SDK's `context`, `llm_model` and `conversation_id` arguments to every tool |
| `POSTHOG_MCP_HOST` | Its ingestion host (default `https://eu.i.posthog.com`) |

Server-side events use the same Activity Schema shape as the site's browser
events: `requested_api` (endpoint, params, status, result count for search),
`connected_mcp_client` (client name/version), `called_mcp_tool` (tool,
arguments), `sent_mcp_request`, `requested_newsletter_signup`,
`confirmed_newsletter`, `unsubscribed_newsletter`, and from the newsletter
itself (`newsletter.ts`, keyed by a hash of the subscriber or issue id):
`approved_newsletter_issue`, `sent_newsletter_issue` (week, recipients),
`delivered_newsletter`, `opened_newsletter` and `clicked_newsletter_link` (only
when open/click tracking is on for the domain in Resend; an unsubscribe click is
logged as `unsubscribe`, never its token), `bounced_newsletter`,
`complained_newsletter`, `sent_newsletter_email`, `delayed_newsletter_email`,
`failed_newsletter_email`, `replied_newsletter`, `read_newsletter_reply` (length
only), `forwarded_newsletter_reply`, `drafted_newsletter_issue`,
`sent_newsletter_review`, `viewed_newsletter_review` (entity `owner`). Reply text
and addresses stay in Convex. API calls from the site's own
search page carry `src=site` and are logged with `entity: visitor`; all other
API calls are `api_client`. Callers are identified only
by a daily-rotating hash of IP and user agent; email addresses are never sent.

GitHub (for `.github/workflows/convex.yml`): secrets `CONVEX_DEPLOY_KEY` and
`SYNC_SECRET`, repository variable `CONVEX_SITE_URL`. Render: `CONVEX_SITE_URL`
and `SITE_URL` on the static site (`render.yaml`), plus `POSTHOG_KEY` to turn on
browser activity tracking. Browser events go to `POSTHOG_HOST` =
`https://t.aifaultline.com`, PostHog's managed reverse proxy on our own
subdomain (since 2026-11-01), so tracker blockers don't drop them. The older
`/rel/` rewrite in `render.yaml` (`POSTHOG_PROXY_PATH`) still works and is used
only when `POSTHOG_HOST` is unset. Backend events (`analytics.ts`) go straight
to `eu.i.posthog.com`; no blocker sits between Convex and PostHog.
Render also deploys the backend: with `CONVEX_PROD_DEPLOYMENT` (the **prod**
deploy key) set on the static site, every Render deploy of `main`
runs `npx convex deploy` and `scripts/convex_sync.py` before building the site
(`site/render_build.sh`); PR previews skip it.

## The weekly issue

Every Render deploy of `main` (so every daily run) refreshes the current ISO
week's draft with `scripts/newsletter_issue.py`: of the papers and news items
published that week, the five best papers (decision tier, then the decision
models' validity + usefulness, at most two per source, data deposits last), the
five best news items (the news model's score, one per outlet, one headline per
story) and five sources (the busiest of each category, then the busiest
overall). Scores choose; they never appear in the email.

On Sunday at 17:00 UTC the `newsletter review` cron mails `NEWSLETTER_OWNER_EMAIL`
the draft and a link to `/newsletter/review`, which shows the issue, how many
confirmed subscribers will get it and the latest replies, and has the only Send
button. Nothing is sent until it is pressed (or the API is called):

```bash
curl -X POST "$CONVEX_SITE_URL/newsletter/issues/send" \
  -H "Authorization: Bearer $SYNC_SECRET" -H 'Content-Type: application/json' \
  -d '{"week":"2026-W44"}'
```

Preview a draft locally with
`python3 scripts/newsletter_issue.py --week 2026-W44 --out /tmp/issue`.
Sending is per subscriber and idempotent; re-approving a sent issue does nothing.

## Replies

Issues go out from `NEWSLETTER_FROM`, which is a Resend **inbox**
(`briefing@aifaultline.com`; the domain's receiving MX record must be verified).
One Resend webhook at `https://api.aifaultline.com/resend-webhook` carries the
`email.*` delivery events and `inbox.email.received` (plus `email.received`,
filtered to our addresses because the Resend account also receives for other
domains). Each reply is stored in the private `replies` table with the sender,
subject, the matched subscriber and the last issue they were sent, and its body
is fetched from the Resend API (`fetchReplyBody`, quoted issue stripped). The
replies show on the review page and at `GET /newsletter/replies`; the inbox in
the Resend dashboard keeps the full threads and is where to answer them.

## Newsletters as a source

The project also subscribes to newsletters, at `sources@aifaultline.com`
(a second Resend inbox, `SOURCES_ADDRESS` to change it). The same webhook hands
mail to that address to `sources.ts` instead of the replies: it is deduped in
the private `sourceMails` table, its body fetched from the Resend API, its links
read by `sourceLinks.ts` (furniture dropped before anything is opened, trackers
followed to their targets, tracking parameters removed) and appended as one row
to the pipeline store `research/data/inbox_mails.jsonl`. The daily run judges
the links (`research/scripts/inbox.py`); both scope screens decide what
publishes. Subscription confirmations email `NEWSLETTER_OWNER_EMAIL` the
confirm link; `SOURCES_AUTOCONFIRM` (comma-separated sender domains, empty by
default) lets those senders be confirmed with one GET instead.

## Develop and test locally

```bash
npm ci
CONVEX_AGENT_MODE=anonymous npx convex dev          # local backend on 127.0.0.1:3210/3211
npx convex env set SYNC_SECRET localtest
CONVEX_SITE_URL=http://127.0.0.1:3211 SYNC_SECRET=localtest python3 scripts/convex_sync.py
CONVEX_SITE_URL=http://127.0.0.1:3211 python3 site/build.py   # site with search + signup
```

`npx convex dev --once` also typechecks; run it before pushing changes here.
