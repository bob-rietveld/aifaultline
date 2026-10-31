// HTTP surface of the backend.
//
//   public, read-only    GET  /api/search, /api/papers/<id>, /api/papers,
//                              /api/news, /api/authors[/<id>], /api/claims[/<id>],
//                              /api/letter, /api/status, /api/openapi.json
//                        GET  /export/, /export/<papers|authors>.<csv|json>  (downloads)
//                        GET  /rss?question=&type=&category=&source=&region=&topic=  (feeds.ts)
//                        POST /mcp                      (MCP server)
//   ask the guide        POST /api/ask {question, thread?, page?}  (ask.ts; streams NDJSON events)
//   one box              GET  /api/route?q=   search (+ filters) or ask, decided by Jev (route.ts)
//                        POST /api/ask/rate {ask, helpful}, GET /api/ask/status
//   newsletter           POST /newsletter/subscribe     (site signup form)
//                        GET  /newsletter/confirm, GET+POST /newsletter/unsubscribe
//                        POST /resend-webhook           (Resend delivery events)
//   secret (SYNC_SECRET) POST /sync/start, /sync/upsert, /sync/finish, /sync/decisions,
//                              /sync/screen-papers, /sync/screen-news, GET /sync/jev (Jev answers),
//                              /sync/paper-stances, /sync/stance-checks, /sync/evidence-studies,
//                              /sync/assumption-papers, /sync/assumption-checks (convex/jevCoding.ts),
//                              /sync/clairic-papers (convex/clairic.ts)
//                        POST /newsletter/issues, /newsletter/issues/send
//                        GET  /newsletter/overview
import { httpRouter } from "convex/server";
import { api, internal } from "./_generated/api";
import { httpAction } from "./_generated/server";
import { apiActivity, callerId, mcpActivities, track } from "./analytics";
import { checkLimits, enabled as askEnabled, LIMITS, MODEL, runAsk, type AskEvent } from "./ask";
import { EXPORT_FILES } from "./exports";
import { invalidFilters, renderRss } from "./feeds";
import { handleMcp, mcpToolNames } from "./mcp";
import { resend } from "./newsletter";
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
        title: "AI & the Economy field guide API",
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
        "Content-Disposition": `attachment; filename="ai-economy-${stem}-${day}.${ext}"`,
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

function page(title: string, body: string, status = 200) {
  const site = (process.env.SITE_URL || "https://wemustactnow.onrender.com").replace(/\/$/, "");
  return new Response(
    `<!doctype html><html lang="en"><meta charset="utf-8">` +
      `<meta name="viewport" content="width=device-width, initial-scale=1"><title>${title}</title>` +
      `<style>:root{--bg:#fbfaf7;--fg:#0b0b0b;--muted:#5b5b57;--accent:#2a78d6}` +
      `@media (prefers-color-scheme:dark){:root{--bg:#111110;--fg:#ededea;--muted:#a3a39e;--accent:#3987e5}}` +
      `body{background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,sans-serif;max-width:34rem;margin:12vh auto;padding:0 16px}` +
      `a{color:var(--accent)}p{color:var(--muted)}button{font:inherit;padding:.5rem 1rem;cursor:pointer}</style>` +
      `<h1>${title}</h1>${body}<p><a href="${site}/">Back to AI &amp; the Economy</a></p></html>`,
    { status, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } },
  );
}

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
      `<form method="post" action="?token=${t}"><p>Stop receiving the weekly AI &amp; the Economy briefing?</p>` +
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

http.route({
  path: "/resend-webhook",
  method: "POST",
  handler: httpAction(async (ctx, req) => resend.handleResendEventWebhook(ctx, req)),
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
  handler: secretJson((ctx, b) => ctx.runMutation(internal.newsletter.approveIssue, { week: b.week })),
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
