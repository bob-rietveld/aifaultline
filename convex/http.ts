// HTTP surface of the backend.
//
//   public, read-only    GET  /api/search, /api/papers/<id>, /api/papers,
//                              /api/news, /api/authors[/<id>], /api/claims[/<id>],
//                              /api/indicators[/<id>], /api/page?path=,
//                              /api/letter, /api/status, /api/openapi.json
//                        GET  /export/, /export/<papers|authors>.<csv|json>  (downloads)
//                        GET  /rss?question=&type=&category=&source=&region=&topic=  (feeds.ts)
//                        POST /mcp                      (MCP server)
//   ask the guide        POST /api/ask {question, thread?, page?}  (ask.ts; streams NDJSON events)
//                        GET  /api/lookup?q=  is this URL, DOI or title published? (lookup.ts)
//   one box              GET  /api/route?q=   search (+ filters) or ask, decided by Jev (route.ts)
//                        POST /api/ask/rate {ask, helpful}, GET /api/ask/status
//   newsletter           POST /newsletter/subscribe     (site signup form)
//                        GET  /newsletter/confirm, GET+POST /newsletter/unsubscribe
//                        POST /resend-webhook           (Resend delivery events, replies, newsletters at sources@)
//                        GET+POST /newsletter/review?week=&token=  (owner: preview, replies, approve)
//   secret (SYNC_SECRET) POST /sync/start, /sync/upsert, /sync/finish, /sync/decisions,
//                              /sync/screen-papers, /sync/screen-news, GET /sync/jev (Jev answers),
//                              /sync/paper-stances, /sync/stance-checks, /sync/evidence-studies,
//                              /sync/assumption-papers, /sync/assumption-checks (convex/jevCoding.ts),
//                              /sync/clairic-papers (convex/clairic.ts)
//                        POST /newsletter/issues, /newsletter/issues/send
//                        POST /newsletter/issues/notify
//                        POST /x/drafts                 (the day's X post drafts, mailed to the owner)
//                        GET  /newsletter/overview, /newsletter/replies
import { httpRouter } from "convex/server";
import { api, internal } from "./_generated/api";
import { httpAction } from "./_generated/server";
import { apiActivity, callerId, mcpActivities, track } from "./analytics";
import { checkLimits, enabled as askEnabled, LIMITS, MODEL, runAsk, type AskEvent } from "./ask";
import { EXPORT_FILES } from "./exports";
import { invalidFilters, renderRss } from "./feeds";
import { handleMcp, mcpToolNames } from "./mcp";
import { Webhook } from "svix";
import { resend, reviewToken } from "./newsletter";
import { isSourceMail } from "./sources";
import { routeQuery } from "./route";

const http = httpRouter();

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Accept, Authorization, Mcp-Session-Id, Mcp-Protocol-Version",
  "Access-Control-Expose-Headers": "Mcp-Session-Id",
};

const json = (body: unknown, status = 200, extra: Record<string, string> = {}) =>
  Response.json(body, {
    status,
    headers: { ...CORS, "Cache-Control": "public, max-age=300", ...extra },
  });
const notFound = (what: string) => json({ error: `no published ${what} with that id` }, 404);

function authorized(req: Request) {
  const secret = process.env.SYNC_SECRET;
  const got = req.headers.get("Authorization") || "";
  return Boolean(secret) && got === `Bearer ${secret}`;
}

const params = (req: Request) => new URL(req.url).searchParams;
const tail = (req: Request, prefix: string) =>
  decodeURIComponent(new URL(req.url).pathname.slice(prefix.length)).replace(/\/$/, "");
const num = (s: string | null) => (s && /^\d+$/.test(s) ? Number(s) : undefined);
const opt = (s: string | null) => (s ? s : undefined);

for (const path of ["/api/", "/export/", "/rss", "/mcp", "/newsletter/subscribe"]) {
  const route = path.endsWith("/") ? { pathPrefix: path } : { path };
  http.route({
    ...route,
    method: "OPTIONS",
    handler: httpAction(async () => new Response(null, { status: 204, headers: CORS })),
  } as any);
}

// ----------------------------------------------------------- ask the guide

// The answer streams back as newline-delimited JSON events (ask.ts: AskEvent),
// read with fetch() by the site's inline script: no client library needed.
http.route({
  path: "/api/ask/status",
  method: "GET",
  handler: httpAction(async () => json({ enabled: askEnabled(), maxChars: LIMITS.maxChars }, 200,
    { "Cache-Control": "no-store" })),
});
http.route({
  path: "/api/ask",
  method: "POST",
  handler: httpAction(async (ctx, req) => {
    const headers = { ...CORS, "Cache-Control": "no-store" };
    const body: any = await req.json().catch(() => null);
    const question = typeof body?.question === "string" ? body.question.trim() : "";
    const thread = typeof body?.thread === "string" && body.thread ? body.thread.slice(0, 64) : undefined;
    const page = typeof body?.page === "string" ? body.page.slice(0, 40) : undefined;
    const refuse = async (reason: string, status: number, extra: Record<string, unknown> = {}) => {
      await track(ctx, req, "visitor", [{ activity: "refused_question", features: { reason, page: page ?? "" } }]);
      return Response.json({ error: reason, ...extra }, { status, headers });
    };
    if (!askEnabled()) return refuse("disabled", 503);
    if (question.length < 3 || question.length > LIMITS.maxChars) return refuse("bad_question", 400);
    const limited = await checkLimits(ctx, await callerId(req));
    if (limited) return refuse(limited.reason, 429, { retryAfter: limited.retryAfter });

    await track(ctx, req, "visitor", [{ activity: "asked_question", features: {
      question: question.slice(0, 200), page: page ?? "", follow_up: Boolean(thread) } }]);
    const { readable, writable } = new TransformStream();
    const writer = writable.getWriter();
    const enc = new TextEncoder();
    const emit = async (e: AskEvent) => { await writer.write(enc.encode(JSON.stringify(e) + "\n")); };
    void (async () => {
      try {
        const r = await runAsk(ctx, { question, thread, page }, emit);
        const answered = r.outcome === "answered";
        await track(ctx, req, "visitor", [{
          activity: answered ? "answered_question" : "refused_question",
          features: answered
            ? { debate_questions: r.debateQuestions.join(","), n_citations: r.cited, n_papers: r.papers,
                n_news: r.news, n_figures: r.figures, cached: r.cached, model: MODEL, input_tokens: r.inputTokens,
                output_tokens: r.outputTokens, cost_usd: Math.round(r.costUsd * 10000) / 10000,
                latency_ms: r.latencyMs, first_text_ms: r.firstTextMs, follow_up: Boolean(thread), page: page ?? "" }
            : { reason: r.outcome, debate_questions: r.debateQuestions.join(","), page: page ?? "" },
        }]);
      } catch (e) {
        console.error("ask failed", e);
        await emit({ type: "done", outcome: "error", answer: "Something went wrong while answering. Please try again.",
          sources: [], ask: null, thread: null, turnsLeft: 0 }).catch(() => {});
      } finally {
        await writer.close().catch(() => {});
      }
    })();
    return new Response(readable, { status: 200, headers: { ...headers, "Content-Type": "application/x-ndjson; charset=utf-8" } });
  }),
});
http.route({
  path: "/api/ask/rate",
  method: "POST",
  handler: httpAction(async (ctx, req) => {
    const body: any = await req.json().catch(() => null);
    if (typeof body?.ask !== "string" || typeof body?.helpful !== "boolean") {
      return json({ error: "need ask and helpful" }, 400);
    }
    const ok = await ctx.runMutation(internal.ask.rate, { askId: body.ask.slice(0, 64), helpful: body.helpful });
    return json({ ok }, ok ? 200 : 404, { "Cache-Control": "no-store" });
  }),
});

// ---------------------------------------------------------------- read API

// every public API call is logged as a requested_api activity (analytics.ts);
// the site's own search page marks its calls src=site, so they count as visitors
const apiAction = (fn: (ctx: any, req: Request) => Promise<Response>) =>
  httpAction(async (ctx, req) => {
    const res = await fn(ctx, req);
    const entity = params(req).get("src") === "site" ? "visitor" : "api_client";
    await track(ctx, req, entity, [await apiActivity(req, res)]);
    return res;
  });

http.route({
  path: "/api/search",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const p = params(req);
    const q = p.get("q") || "";
    if (!q.trim()) return json({ error: "q is required" }, 400);
    const types = p.get("type")?.split(",").filter(Boolean);
    return json(await ctx.runQuery(api.content.search, {
      q, types, limit: num(p.get("limit")), cursor: opt(p.get("cursor")),
      theme: opt(p.get("theme")), topic: opt(p.get("topic")),
      region: opt(p.get("region")), kind: opt(p.get("kind")), question: opt(p.get("question")),
    }), 200, { "Cache-Control": "public, max-age=60" });
  }),
});

// Is this URL, DOI, arXiv id or title on the site? Published items only.
http.route({
  path: "/api/lookup",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const q = (params(req).get("q") || params(req).get("url") || "").trim();
    if (!q) return json({ error: "q is required (a URL, DOI, arXiv id or title)" }, 400);
    return json(await ctx.runQuery(api.lookup.lookup, { q }), 200, { "Cache-Control": "public, max-age=60" });
  }),
});

// One box, two functions: Jev reads the query and says whether it is a
// keyword search (with filters) or a question for Ask the guide (route.ts).
http.route({
  path: "/api/route",
  method: "GET",
  handler: apiAction(async (_ctx, req) => {
    const q = (params(req).get("q") || "").trim();
    if (!q) return json({ error: "q is required" }, 400);
    return json(await routeQuery(q, askEnabled()), 200, { "Cache-Control": "no-store" });
  }),
});

http.route({
  path: "/api/papers",
  method: "GET",
  handler: apiAction(async (ctx, req) =>
    json(await ctx.runQuery(api.content.recentPapers, { limit: num(params(req).get("limit")) }))),
});

http.route({
  pathPrefix: "/api/papers/",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const r = await ctx.runQuery(api.content.getPaper, { id: tail(req, "/api/papers/") });
    return r ? json(r) : notFound("paper");
  }),
});

http.route({
  path: "/api/news",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const p = params(req);
    return json(await ctx.runQuery(api.content.recentNews, {
      limit: num(p.get("limit")), kind: opt(p.get("kind")),
      topic: opt(p.get("topic")), region: opt(p.get("region")),
    }));
  }),
});

http.route({
  path: "/api/authors",
  method: "GET",
  handler: apiAction(async (ctx) => json(await ctx.runQuery(api.content.listAuthors, {}))),
});

http.route({
  pathPrefix: "/api/authors/",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const r = await ctx.runQuery(api.content.getAuthor, { id: tail(req, "/api/authors/") });
    return r ? json(r) : notFound("author");
  }),
});

http.route({
  path: "/api/claims",
  method: "GET",
  handler: apiAction(async (ctx) => json(await ctx.runQuery(api.content.listClaims, {}))),
});

http.route({
  pathPrefix: "/api/claims/",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const r = await ctx.runQuery(api.content.getClaim, { id: tail(req, "/api/claims/") });
    return r ? json(r) : notFound("claim");
  }),
});

http.route({
  path: "/api/indicators",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const p = params(req);
    return json(await ctx.runQuery(api.content.listIndicators, {
      region: opt(p.get("region")), kind: opt(p.get("kind")),
    }), 200, { "Cache-Control": "public, max-age=300" });
  }),
});

http.route({
  pathPrefix: "/api/indicators/",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const r = await ctx.runQuery(api.content.getIndicator, { id: tail(req, "/api/indicators/") });
    return r ? json(r) : notFound("indicator");
  }),
});

http.route({
  path: "/api/page",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const path = params(req).get("path") || "";
    if (!path.trim()) return json({ error: "path is required, e.g. /debate/jobs/" }, 400);
    const r = await ctx.runQuery(api.content.getSitePage, { path });
    return r ? json(r) : notFound("page");
  }),
});

http.route({
  path: "/api/letter",
  method: "GET",
  handler: apiAction(async (ctx) => {
    const r = await ctx.runQuery(api.content.getPage, { name: "letter" });
    return r ? json(r) : notFound("letter");
  }),
});

http.route({
  path: "/api/status",
  method: "GET",
  handler: apiAction(async (ctx) =>
    json(await ctx.runQuery(api.content.status, {}), 200, { "Cache-Control": "no-store" })),
});

http.route({
  path: "/api/openapi.json",
  method: "GET",
  handler: apiAction(async () => {
    const base = (process.env.CONVEX_SITE_URL || "").replace(/\/$/, "");
    const get = (summary: string, parameters: any[] = []) => ({
      get: { summary, parameters, responses: { "200": { description: "JSON" } } },
    });
    const q = (name: string, description: string, required = false) =>
      ({ name, in: "query", required, description, schema: { type: "string" } });
    const pth = (name: string) => ({ name, in: "path", required: true, schema: { type: "string" } });
    return json({
      openapi: "3.1.0",
      info: {
        title: "AI Fault Line field guide API",
        version: "1.0.0",
        description:
          "Read-only access to the field guide's published content. Summaries, explainers, " +
          "claim notes and bios are AI-written and labeled; keep source links when quoting. " +
          `An MCP server with the same content is at ${base}/mcp (tools: ${mcpToolNames.join(", ")}).`,
      },
      servers: [{ url: base }],
      paths: {
        "/api/search": get("Full-text search over papers, news, authors and claims", [
          q("q", "search words", true), q("type", "comma list of paper,news,author,claim"),
          q("limit", "max results (1-50)"), q("cursor", "nextCursor from a prior single-type search; keep the same query and filters"), q("theme", "paper theme"), q("topic", "news topic"),
          q("region", "news region"), q("kind", "article or podcast"),
          q("question", "debate question: productivity, jobs, inequality, regulation or pace"),
        ]),
        "/api/lookup": get("Is this URL, DOI, arXiv id or title published here? Matches with their " +
          "page links; anything not published reads as not on the site", [
          q("q", "a link, DOI, arXiv id or exact title", true)]),
        "/api/papers": get("Most recent published papers", [q("limit", "max results")]),
        "/api/papers/{id}": get("One paper by key or slug", [pth("id")]),
        "/api/news": get("Most recent news and podcast episodes", [
          q("limit", "max results"), q("kind", "article or podcast"),
          q("topic", "topic"), q("region", "region"),
        ]),
        "/api/authors": get("All profiled researchers"),
        "/api/authors/{id}": get("One researcher profile with documented positions", [pth("id")]),
        "/api/claims": get("The five debate claims with stance counts"),
        "/api/claims/{id}": get("One claim with its claim note and coded positions", [pth("id")]),
        "/api/indicators": get("The AI economic indicators for NL, the EU and the US: series, canary lines " +
          "and transformation tests", [q("region", "NL, EU, US or another country code"),
          q("kind", "series, canary or evidence")]),
        "/api/indicators/{id}": get("One indicator with every observation", [pth("id")]),
        "/api/page": get("The full text (markdown) of any published page", [q("path", "e.g. /debate/jobs/")]),
        "/api/letter": get("The open letter text and labeled summary"),
        "/api/status": get("When the content was last synced"),
        "/rss": {
          get: {
            summary: "RSS 2.0 feed of the newest published items, filtered (comma lists match any value)",
            parameters: [
              q("question", "productivity, jobs, inequality, regulation or pace"),
              q("type", "paper, news or podcast"),
              q("category", "labs, research, news, newsletters or podcasts"),
              q("source", "source slug, as in /sources/<slug>/ on the site"),
              q("region", "us, eu or global (news only)"), q("topic", "news topic"),
              q("limit", "max items (1-100, default 50)"),
            ],
            responses: { "200": { description: "application/rss+xml" } },
          },
        },
        "/export/": get("The downloadable exports: file names, URLs, record counts, sizes, dates"),
        "/export/{file}": get("One export file: papers.csv, papers.json, authors.csv or authors.json",
          [pth("file")]),
      },
    });
  }),
});

// ---------------------------------------------------------------- RSS feeds

// tailored feeds built on the site at /sources/rss/ (convex/feeds.ts)
http.route({
  path: "/rss",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const p = params(req);
    const f = {
      question: opt(p.get("question")), type: opt(p.get("type")),
      category: opt(p.get("category")), source: opt(p.get("source")),
      region: opt(p.get("region")), topic: opt(p.get("topic")), limit: num(p.get("limit")),
    };
    const bad = invalidFilters(f);
    if (bad.length) {
      return new Response(`Unknown feed filter: ${bad.join("; ")}\n`, {
        status: 400, headers: { ...CORS, "Content-Type": "text/plain; charset=utf-8" },
      });
    }
    const items = await ctx.runQuery(api.feeds.feedItems, f);
    return new Response(renderRss(items, f, req.url), {
      headers: {
        ...CORS, "Content-Type": "application/rss+xml; charset=utf-8",
        "Cache-Control": "public, max-age=900",
      },
    });
  }),
});

// ---------------------------------------------------------------- downloads

http.route({
  pathPrefix: "/export/",
  method: "GET",
  handler: apiAction(async (ctx, req) => {
    const name = tail(req, "/export/");
    if (!name) {
      return json({ files: await ctx.runQuery(api.exports.list, {}) }, 200,
        { "Cache-Control": "public, max-age=300" });
    }
    if (!(EXPORT_FILES as readonly string[]).includes(name)) return notFound("export");
    const row = await ctx.runQuery(internal.exports.get, { name });
    const blob = row && await ctx.storage.get(row.storageId);
    if (!row || !blob) {
      // first request after a fresh deploy: build it and ask the caller to retry
      await ctx.scheduler.runAfter(0, internal.exports.refresh, {});
      return json({ error: "export is being generated; try again in a minute" }, 503,
        { "Retry-After": "60", "Cache-Control": "no-store" });
    }
    const day = new Date(row.generatedAt).toISOString().slice(0, 10);
    const [stem, ext] = name.split(".");
    return new Response(blob, {
      headers: {
        ...CORS,
        "Content-Type": row.contentType,
        "Content-Disposition": `attachment; filename="aifaultline-${stem}-${day}.${ext}"`,
        "Cache-Control": "public, max-age=3600",
        "Last-Modified": new Date(row.generatedAt).toUTCString(),
      },
    });
  }),
});

// ---------------------------------------------------------------- MCP

http.route({
  path: "/mcp",
  method: "POST",
  handler: httpAction(async (ctx, req) => {
    const body = await req.clone().json().catch(() => null);
    const res = await handleMcp(ctx, req, CORS);
    await track(ctx, req, "agent", mcpActivities(body));
    return res;
  }),
});

http.route({
  path: "/mcp",
  method: "GET",
  // stateless server: no server-initiated stream
  handler: httpAction(async () =>
    new Response("This MCP server speaks streamable HTTP; send JSON-RPC with POST.", {
      status: 405, headers: { ...CORS, Allow: "POST" },
    })),
});

// ---------------------------------------------------------------- newsletter

const PAGE_CSS =
  `:root{--page:#fff;--ink:#061b31;--muted:#50617a;--rule:#e5edf5;--band:#f8fafd;--accent:#533afd;--on-accent:#fff}` +
  `@media (prefers-color-scheme:dark){:root{--page:#061b31;--ink:#fff;--muted:#c4d0dc;--rule:#1d3a5c;--band:#0b2440;--accent:#9a8cff;--on-accent:#061b31}}` +
  `body{background:var(--page);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;margin:0}` +
  `main{max-width:34rem;margin:12vh auto;padding:0 16px}main.wide{max-width:46rem;margin:6vh auto}` +
  `h1{font-size:32px;line-height:1.2;font-weight:300;margin:0 0 16px}h2{font-size:22px;font-weight:300;margin:32px 0 8px}` +
  `a{color:var(--accent)}p{color:var(--muted)}.mark{display:inline-block;width:20px;height:2px;background:var(--accent);vertical-align:middle;margin-right:8px}` +
  `.brand{font-weight:600;color:var(--ink);text-decoration:none;display:block;padding-bottom:16px;margin-bottom:32px;border-bottom:1px solid var(--rule)}` +
  `button{font:inherit;font-size:14px;font-weight:500;padding:10px 18px;border:0;border-radius:4px;background:var(--accent);color:var(--on-accent);cursor:pointer}` +
  `.row{border-top:1px solid var(--rule);padding:12px 0}.meta{font-size:12px;color:var(--muted)}.box{background:var(--band);border:1px solid var(--rule);border-radius:4px;padding:16px}` +
  `pre{white-space:pre-wrap;font:inherit;font-size:14px;margin:6px 0 0}iframe{width:100%;height:80vh;border:1px solid var(--rule);border-radius:4px;background:#fff}`;

function page(title: string, body: string, status = 200, wide = false) {
  const site = (process.env.SITE_URL || "https://aifaultline.com").replace(/\/$/, "");
  return new Response(
    `<!doctype html><html lang="en"><meta charset="utf-8">` +
      `<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">` +
      `<title>${title} · AI Fault Line</title><style>${PAGE_CSS}</style>` +
      `<main${wide ? ' class="wide"' : ""}><a class="brand" href="${site}/"><span class="mark"></span>AI Fault Line</a>` +
      `<h1>${title}</h1>${body}<p><a href="${site}/">Back to AI Fault Line</a></p></main></html>`,
    { status, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } },
  );
}

const escHtml = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

http.route({
  path: "/newsletter/subscribe",
  method: "POST",
  handler: httpAction(async (ctx, req) => {
    const type = req.headers.get("Content-Type") || "";
    let email = "";
    let honeypot = "";
    if (type.includes("application/json")) {
      const b = await req.json().catch(() => ({}));
      email = String(b?.email || "");
      honeypot = String(b?.website || "");
    } else {
      const f = await req.formData().catch(() => null);
      email = String(f?.get("email") || "");
      honeypot = String(f?.get("website") || "");
    }
    const wantsHtml = !type.includes("application/json");
    // bots fill the hidden field; tell them it worked and do nothing
    const r = honeypot
      ? { ok: true }
      : await ctx.runMutation(internal.newsletter.subscribe, {
          email,
          client: req.headers.get("CF-Connecting-IP") || req.headers.get("X-Forwarded-For")?.split(",")[0].trim() || "unknown",
        });
    if (!honeypot) {
      await track(ctx, req, "visitor", [{ activity: "requested_newsletter_signup",
        features: { ok: r.ok, error: r.ok ? "" : (r as any).error || "", form: wantsHtml ? "html" : "json" } }]);
    }
    if (wantsHtml) {
      return r.ok
        ? page("Check your inbox", "<p>If that address can receive email, a confirmation link is on its way. The briefing starts once you click it.</p>")
        : page("That didn't work", `<p>${r.error === "rate_limited" ? "Too many attempts; try again in an hour." : "That doesn't look like an email address."}</p>`, 400);
    }
    return Response.json(r, { status: r.ok ? 200 : 400, headers: { ...CORS, "Cache-Control": "no-store" } });
  }),
});

// Share a published paper or question page by email (share.ts). JSON only:
// {to, path, name?, website (honeypot)}. The email is built from our record.
http.route({
  path: "/api/share",
  method: "POST",
  handler: httpAction(async (ctx, req) => {
    const b = await req.json().catch(() => ({}));
    const noStore = { ...CORS, "Cache-Control": "no-store" };
    if (b?.website) return Response.json({ ok: true }, { headers: noStore }); // bot filled the honeypot
    const to = String(b?.to || "").slice(0, 300);
    const path = String(b?.path || "").slice(0, 400);
    const digest = await crypto.subtle.digest("SHA-256",
      new TextEncoder().encode(`share:${to.trim().toLowerCase()}`));
    const recipientKey = Array.from(new Uint8Array(digest).slice(0, 16), (x) => x.toString(16).padStart(2, "0")).join("");
    const r: { ok: boolean; error?: string; kind?: string } = await ctx.runMutation(internal.share.send, {
      to, path, name: String(b?.name || "").slice(0, 100), recipientKey,
      client: req.headers.get("CF-Connecting-IP") || req.headers.get("X-Forwarded-For")?.split(",")[0].trim() || "unknown",
    });
    await track(ctx, req, "visitor", [{ activity: "sent_share_email",
      features: { ok: r.ok, error: r.error || "", page_kind: r.kind || "", path: path.slice(0, 200) },
      link: path.slice(0, 200) }]);
    return Response.json(r, { status: r.ok ? 200 : r.error === "rate_limited" ? 429 : 400, headers: noStore });
  }),
});

http.route({
  path: "/newsletter/confirm",
  method: "GET",
  handler: httpAction(async (ctx, req) => {
    const ok = await ctx.runMutation(internal.newsletter.confirm, { token: params(req).get("token") || "" });
    await track(ctx, req, "subscriber", [{ activity: "confirmed_newsletter", features: { ok }, link: "" }]);
    return ok
      ? page("You're subscribed", "<p>The weekly briefing will arrive in your inbox. Every email has a one-click unsubscribe link.</p>")
      : page("Link not valid", "<p>This confirmation link has expired or was already replaced. Sign up again from the site.</p>", 404);
  }),
});

http.route({
  path: "/newsletter/unsubscribe",
  method: "GET",
  // a GET only shows the button: link scanners prefetch URLs and must not unsubscribe anyone
  handler: httpAction(async (_ctx, req) => {
    const t = (params(req).get("token") || "").replace(/[^a-f0-9]/g, "");
    return page("Unsubscribe",
      `<form method="post" action="?token=${t}"><p>Stop receiving the weekly AI Fault Line briefing?</p>` +
      `<button type="submit">Unsubscribe</button></form>`);
  }),
});

http.route({
  path: "/newsletter/unsubscribe",
  method: "POST",
  // both the button above and RFC 8058 one-click (List-Unsubscribe-Post) land here
  handler: httpAction(async (ctx, req) => {
    const ok = await ctx.runMutation(internal.newsletter.unsubscribe, { token: params(req).get("token") || "" });
    await track(ctx, req, "subscriber", [{ activity: "unsubscribed_newsletter", features: { ok }, link: "" }]);
    return ok
      ? page("Unsubscribed", "<p>You won't get any more emails from us.</p>")
      : page("Link not valid", "<p>We couldn't find that subscription.</p>", 404);
  }),
});

// One Resend webhook for everything: delivery events (email.*) go to the
// component, which updates its email status and calls handleEmailEvent;
// replies (inbox.email.received from the newsletter's Resend inbox, or plain
// email.received) are stored by recordReply. The signature is checked once
// here with RESEND_WEBHOOK_SECRET, then again by the component for its share.
http.route({
  path: "/resend-webhook",
  method: "POST",
  handler: httpAction(async (ctx, req) => {
    const secret = process.env.RESEND_WEBHOOK_SECRET;
    if (!secret) return new Response("webhook secret not set", { status: 500 });
    const raw = await req.text();
    const headers = {
      "svix-id": req.headers.get("svix-id") ?? "",
      "svix-timestamp": req.headers.get("svix-timestamp") ?? "",
      "svix-signature": req.headers.get("svix-signature") ?? "",
    };
    let event: any;
    try {
      event = new Webhook(secret).verify(raw, headers);
    } catch {
      return new Response("invalid signature", { status: 400 });
    }
    const type = String(event?.type || "");
    const d = event?.data || {};
    if (type === "inbox.email.received") {
      const e = d.email || {};
      if (e.direction && e.direction !== "inbound") return new Response(null, { status: 204 });
      // newsletters we subscribe to (sources@) are a paper/news source, not replies
      if (isSourceMail((e.to || []).map(String))) {
        await ctx.runMutation(internal.sources.recordSourceMail, {
          resendEmailId: String(d.email_id || e.id),
          inboxId: d.inbox_id ? String(d.inbox_id) : undefined,
          threadId: d.thread_id ? String(d.thread_id) : undefined,
          from: String(e.from || ""), subject: String(e.subject || d.thread?.subject || ""),
        });
        return new Response(null, { status: 204 });
      }
      await ctx.runMutation(internal.newsletter.recordReply, {
        resendEmailId: String(d.email_id || e.id), source: "inbox",
        inboxId: d.inbox_id ? String(d.inbox_id) : undefined,
        threadId: d.thread_id ? String(d.thread_id) : undefined,
        from: String(e.from || ""), to: (e.to || []).map(String),
        subject: String(e.subject || d.thread?.subject || ""),
        messageId: e.message_id ? String(e.message_id) : undefined,
      });
      return new Response(null, { status: 204 });
    }
    if (type === "email.received") {
      if (isSourceMail((d.to || []).map(String))) {
        await ctx.runMutation(internal.sources.recordSourceMail, {
          resendEmailId: String(d.email_id), from: String(d.from || ""), subject: String(d.subject || ""),
        });
        return new Response(null, { status: 204 });
      }
      await ctx.runMutation(internal.newsletter.recordReply, {
        resendEmailId: String(d.email_id), source: "inbound",
        from: String(d.from || ""), to: (d.to || []).map(String), subject: String(d.subject || ""),
        messageId: d.message_id ? String(d.message_id) : undefined,
      });
      return new Response(null, { status: 204 });
    }
    if (type.startsWith("email.")) {
      return resend.handleResendEventWebhook(ctx, new Request(req.url, { method: "POST", headers: req.headers, body: raw }));
    }
    return new Response(null, { status: 204 });   // other inbox.* events: nothing to do
  }),
});

// The owner's review page, linked from the Sunday review email. The token is
// an HMAC of the week (newsletter.reviewToken), so the link opens only that
// week's issue. GET shows the draft, the subscriber count and the latest
// replies; only the POST button sends (link scanners prefetch GETs).
async function reviewGuard(req: Request) {
  const p = params(req);
  const week = p.get("week") || "";
  const t = p.get("token") || "";
  const ok = /^\d{4}-W\d{2}$/.test(week) && t.length > 0 && t === (await reviewToken(week));
  return ok ? week : null;
}

const fmtTime = (ms: number) => new Date(ms).toISOString().slice(0, 16).replace("T", " ") + " UTC";

http.route({
  path: "/newsletter/review",
  method: "GET",
  handler: httpAction(async (ctx, req) => {
    const week = await reviewGuard(req);
    if (!week) return page("Link not valid", "<p>This review link is wrong or for another week.</p>", 404);
    const d = await ctx.runQuery(internal.newsletter.reviewData, { week });
    const replies = d.replies.length
      ? d.replies.map((r) => `<div class="row"><div class="meta">${escHtml(fmtTime(r.receivedAt))}` +
          `${r.issueWeek ? ` · reply to ${escHtml(r.issueWeek)}` : ""}${r.seen ? "" : " · new"}</div>` +
          `<b>${escHtml(r.fromName || r.from)}</b> <span class="meta">${escHtml(r.from)}</span>` +
          `<div>${escHtml(r.subject)}</div><pre>${escHtml(r.snippet.slice(0, 1200))}</pre></div>`).join("")
      : "<p>No replies yet.</p>";
    await track(ctx, req, "owner", [{ activity: "viewed_newsletter_review",
      features: { week, status: d.issue?.status ?? "none", confirmed: d.confirmed,
        unseen_replies: d.replies.filter((r) => !r.seen).length }, link: "" }]);
    await ctx.runMutation(internal.newsletter.markRepliesSeen, {
      ids: d.replies.filter((r) => !r.seen).map((r) => r.id) });
    if (!d.issue) return page(`No issue for ${week}`, `<p>There is no draft for this week yet.</p><h2>Replies</h2>${replies}`, 404, true);
    const i = d.issue;
    const action = i.status === "draft"
      ? (d.sendingConfigured
          ? `<form method="post" class="box"><p style="margin:0 0 12px;color:inherit">Send “${escHtml(i.subject)}” to ` +
            `<b>${d.confirmed}</b> confirmed subscriber${d.confirmed === 1 ? "" : "s"} now? A sent email can't be recalled.` +
            (d.testMode ? " <b>Test mode is on</b> (RESEND_TEST_MODE): only Resend test addresses will receive it." : "") +
            `</p><button type="submit">Send to ${d.confirmed} subscriber${d.confirmed === 1 ? "" : "s"}</button></form>`
          : `<p class="box">Sending isn't configured yet (RESEND_API_KEY, NEWSLETTER_FROM).</p>`)
      : `<p class="box">This issue is <b>${i.status}</b>${i.status === "sent" ? ` to ${i.recipients} subscribers` : ""}.</p>`;
    return page(`Review ${week}`,
      `<p>Draft last updated ${escHtml(fmtTime(i.updatedAt))}. It updates with every daily run until it is sent.</p>` +
      action + `<h2>Replies</h2>${replies}<h2>The issue</h2>` +
      `<iframe title="Issue preview" sandbox srcdoc="${escHtml(i.html.replaceAll("{{unsubscribe_url}}", "#"))}"></iframe>`,
      200, true);
  }),
});

http.route({
  path: "/newsletter/review",
  method: "POST",
  handler: httpAction(async (ctx, req) => {
    const week = await reviewGuard(req);
    if (!week) return page("Link not valid", "<p>This review link is wrong or for another week.</p>", 404);
    try {
      const r: any = await ctx.runMutation(internal.newsletter.approveIssue, { week, via: "review_page" });
      return r.status === "sending"
        ? page("Sending", `<p>The ${escHtml(week)} issue is going out now. Reload the review page to see the count.</p>`)
        : page(`Already ${r.status}`, `<p>The ${escHtml(week)} issue was already ${r.status}; nothing new was sent.</p>`);
    } catch (e: any) {
      return page("Not sent", `<p>${escHtml(String(e?.message || e))}</p>`, 400);
    }
  }),
});

// ---------------------------------------------------------------- secret routes

const secretJson = (fn: (ctx: any, body: any) => Promise<unknown>) =>
  httpAction(async (ctx, req) => {
    if (!authorized(req)) return Response.json({ error: "unauthorized" }, { status: 401 });
    const body = await req.json().catch(() => null);
    if (body === null) return Response.json({ error: "JSON body required" }, { status: 400 });
    try {
      return Response.json(await fn(ctx, body) ?? { ok: true });
    } catch (e: any) {
      return Response.json({ error: String(e?.data ?? e?.message ?? e) }, { status: 400 });
    }
  });

http.route({
  path: "/sync/start",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.sync.startRun, { runId: b.runId, commit: b.commit })),
});
http.route({
  path: "/sync/upsert",
  method: "POST",
  handler: secretJson((ctx, b) =>
    ctx.runMutation(internal.sync.upsert, { table: b.table, runId: b.runId, records: b.records })),
});
http.route({
  path: "/sync/decisions",
  method: "POST",
  handler: secretJson((ctx, b) =>
    ctx.runMutation(internal.sync.recordDecisions, { runId: b.runId, records: b.records })),
});
http.route({
  path: "/sync/screen-papers",
  method: "POST",
  handler: secretJson((ctx, b) =>
    ctx.runMutation(internal.jev.upsertPapers, { runId: b.runId, records: b.records })),
});
http.route({
  path: "/sync/paper-stances",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.jevCoding.upsertStancePapers, { records: b.records })),
});
http.route({
  path: "/sync/stance-checks",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.jevCoding.upsertStanceChecks, { records: b.records })),
});
http.route({
  path: "/sync/assumption-papers",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.jevCoding.upsertAssumptionPapers, { records: b.records })),
});
http.route({
  path: "/sync/assumption-checks",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.jevCoding.upsertAssumptionChecks, { records: b.records })),
});
http.route({
  path: "/sync/argument-papers",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.jevCoding.upsertArgumentPapers, { records: b.records })),
});
http.route({
  path: "/sync/clairic-papers",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.clairic.upsertPapers, { records: b.records, offset: b.offset })),
});
http.route({
  path: "/sync/evidence-studies",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.jevCoding.upsertEvidenceStudies, { records: b.records })),
});
http.route({
  path: "/sync/screen-news",
  method: "POST",
  handler: secretJson((ctx, b) =>
    ctx.runMutation(internal.jev.upsertNews, { runId: b.runId, records: b.records })),
});
http.route({
  path: "/sync/jev",
  method: "GET",
  handler: httpAction(async (ctx, req) => {
    if (!authorized(req)) return Response.json({ error: "unauthorized" }, { status: 401 });
    return Response.json(await ctx.runQuery(internal.jev.verdicts, {}));
  }),
});
http.route({
  path: "/sync/finish",
  method: "POST",
  handler: secretJson(async (ctx, b) => {
    const unpublished: Record<string, number> = {};
    for (const table of b.tables ?? []) {
      unpublished[table] = (await ctx.runMutation(internal.sync.finishTable, { table, runId: b.runId })).unpublished;
    }
    await ctx.runMutation(internal.sync.finishRun, { runId: b.runId, counts: { ...b.counts, unpublished } });
    // rebuild the downloads from what was just published (the cron covers days without a sync)
    await ctx.scheduler.runAfter(0, internal.exports.refresh, {});
    // and embed new or changed records for Ask the guide
    await ctx.scheduler.runAfter(0, internal.ask.embedPending, {});
    return { unpublished };
  }),
});
http.route({
  path: "/newsletter/issues",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.newsletter.upsertIssue, {
    week: b.week, subject: b.subject, html: b.html, text: b.text, webUrl: b.webUrl,
  })),
});
http.route({
  path: "/newsletter/issues/send",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.newsletter.approveIssue, { week: b.week, via: "api" })),
});
http.route({
  path: "/newsletter/issues/notify",
  method: "POST",
  handler: secretJson((ctx, b) =>
    ctx.runMutation(internal.newsletter.notifyOwner, { week: b.week, force: Boolean(b.force) })),
});
// the day's drafted X posts (scripts/x_posts.py); mails the owner once a day
http.route({
  path: "/x/drafts",
  method: "POST",
  handler: secretJson((ctx, b) => ctx.runMutation(internal.xPosts.saveDrafts, { date: b.date, drafts: b.drafts })),
});
http.route({
  path: "/newsletter/replies",
  method: "GET",
  handler: httpAction(async (ctx, req) => {
    if (!authorized(req)) return Response.json({ error: "unauthorized" }, { status: 401 });
    return Response.json(await ctx.runQuery(internal.newsletter.listReplies, { limit: num(params(req).get("limit")) }));
  }),
});
http.route({
  path: "/newsletter/overview",
  method: "GET",
  handler: httpAction(async (ctx, req) => {
    if (!authorized(req)) return Response.json({ error: "unauthorized" }, { status: 401 });
    return Response.json(await ctx.runQuery(internal.newsletter.overview, {}));
  }),
});

export default http;
