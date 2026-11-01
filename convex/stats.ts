// The owner's daily stats email (Bob, 2026-11-01: "a daily summary with key
// stats ... articles added, subscribers, visits", plus API use, MCP calls and
// downloads). One email at 07:00 UTC with yesterday (UTC day), the same
// weekday a week earlier, and the last 7 days.
//
// Content, newsletter, Ask and pipeline numbers come from Convex itself;
// visits, API, MCP, download and feed numbers from PostHog's query API, which
// needs a personal API key with read-only query access (POSTHOG_API_KEY,
// "phx_...") and the numeric project id (POSTHOG_PROJECT_ID). Without them, or
// when PostHog fails, the email still goes out and says so.
//
// Counts only: never a subscriber address, a score or a visitor id. Off with
// the Convex env DAILY_STATS=0; nothing is sent without NEWSLETTER_OWNER_EMAIL.
import { v } from "convex/values";
import { internal } from "./_generated/api";
import { internalAction, internalMutation, internalQuery, type QueryCtx } from "./_generated/server";
import { trackServer } from "./analytics";
import { backendUrl, esc, resend, sendingEnabled, shell, siteUrl, small } from "./newsletter";

const DAY = 24 * 3600 * 1000;

/** Midnight UTC of the day `n` days before the one containing `now`. */
export const dayStart = (now: number, n: number) => {
  const d = new Date(now);
  return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) - n * DAY;
};
const isoDay = (t: number) => new Date(t).toISOString().slice(0, 10);

// stores the daily run writes, and how many days old they may be (as in
// site/check_freshness.py)
const FRESHNESS: [string, string, number][] = [
  ["signatures", "data/history.csv", 2],
  ["papers", "research/data/decisions.csv", 2],
  ["news", "news/ASSESSMENT.md", 3],
  ["network", "network/graph.json", 9],
];

type Window = { from: number; to: number };

async function contentCounts(ctx: QueryCtx, { from, to }: Window) {
  const out = {
    paper: { published: 0, withdrawn: 0, collected: 0 },
    article: { published: 0, withdrawn: 0, collected: 0 },
    newPapers: [] as string[],
  };
  const rows = ctx.db.query("decisionLog").withIndex("by_at", (q) => q.gte("at", from).lt("at", to));
  const seen = new Set<string>();
  for await (const r of rows) {
    const id = `${r.kind}:${r.key}`;
    if (seen.has(id)) continue;           // the first entry of the day decides
    seen.add(id);
    const before = await ctx.db.query("decisionLog")
      .withIndex("by_kind_key", (q) => q.eq("kind", r.kind).eq("key", r.key))
      .filter((q) => q.lt(q.field("at"), from)).order("desc").first();
    // the record's state at the end of the window
    const last = await ctx.db.query("decisionLog")
      .withIndex("by_kind_key", (q) => q.eq("kind", r.kind).eq("key", r.key))
      .filter((q) => q.lt(q.field("at"), to)).order("desc").first();
    const c = out[r.kind];
    if (!before) c.collected++;
    const was = Boolean(before?.published), now = Boolean(last?.published);
    if (now && !was) {
      c.published++;
      if (r.kind === "paper") out.newPapers.push(r.key);
    }
    if (was && !now) c.withdrawn++;
  }
  return out;
}

/** Everything the email needs that lives in Convex, for one window. */
export const convexStats = internalQuery({
  args: { from: v.number(), to: v.number(), details: v.optional(v.boolean()) },
  handler: async (ctx, { from, to, details }) => {
    const w = { from, to };
    const content = await contentCounts(ctx, w);
    const inWin = (t?: number) => t !== undefined && t >= from && t < to;

    const subs = { confirmed: 0, pending: 0, unsubscribed: 0, bounced: 0,
      newConfirmed: 0, newPending: 0, left: 0 };
    for await (const s of ctx.db.query("subscribers")) {
      if (s.status === "confirmed") subs.confirmed++;
      if (s.status === "pending") subs.pending++;
      if (s.status === "unsubscribed") subs.unsubscribed++;
      if (s.status === "bounced" || s.status === "complained") subs.bounced++;
      if (inWin(s.confirmedAt)) subs.newConfirmed++;
      if (inWin(s.createdAt) && !s.confirmedAt) subs.newPending++;
      if (inWin(s.unsubscribedAt)) subs.left++;
    }
    const replies = await ctx.db.query("replies")
      .withIndex("by_receivedAt", (q) => q.gte("receivedAt", from).lt("receivedAt", to)).collect();

    const asks = { questions: 0, answered: 0, declined: 0, errors: 0, costUsd: 0, latest: [] as string[] };
    const askRows = await ctx.db.query("asks").withIndex("by_at", (q) => q.gte("at", from).lt("at", to)).collect();
    for (const a of askRows) {
      asks.questions++;
      if (a.outcome === "answered" || a.outcome === "done") asks.answered++;
      else if (a.outcome === "error") asks.errors++;
      else asks.declined++;
      asks.costUsd += a.costUsd ?? 0;
    }
    if (details) asks.latest = askRows.slice(-3).reverse().map((a) => a.question.slice(0, 160));

    if (!details) return { content: { ...content, newPapers: [] }, subs, replies: replies.length, asks };

    // details for the headline window only: titles, totals, health
    const newPapers = [];
    for (const key of content.newPapers.slice(0, 5)) {
      const p = await ctx.db.query("papers").withIndex("by_key", (q) => q.eq("key", key)).unique();
      if (p) newPapers.push({ title: p.title, url: `${siteUrl()}/research/p/${p.slug}/` });
    }
    let papersLive = 0, newsLive = 0, podcastsLive = 0;
    for await (const _ of ctx.db.query("papers").withIndex("by_published_year", (q) => q.eq("published", true))) papersLive++;
    for await (const a of ctx.db.query("articles").withIndex("by_published_date", (q) => q.eq("published", true))) {
      newsLive++;
      if (a.kind === "podcast") podcastsLive++;
    }
    const unseenReplies = (await ctx.db.query("replies").withIndex("by_receivedAt").order("desc").take(200))
      .filter((r) => !r.seenAt).length;

    let signatures: { total: number; added: number } | null = null;
    const hist = (await ctx.db.query("storeDocs")
      .withIndex("by_name_chunk", (q) => q.eq("name", "data/history.csv")).collect()).map((d) => d.text).join("");
    if (hist) {
      const rows = hist.trim().split("\n").slice(1).map((l) => l.split(","));
      const total = (r?: string[]) => (r ? Number(r[1]) : NaN);
      const last = rows.filter((r) => r[0] < isoDay(to)).pop();
      const prev = rows.filter((r) => r[0] < isoDay(from)).pop();
      if (last) signatures = { total: total(last), added: prev ? total(last) - total(prev) : 0 };
    }

    const lastSync = await ctx.db.query("syncRuns").order("desc").first();
    const stale: string[] = [];
    for (const [label, store, maxDays] of FRESHNESS) {
      const m = await ctx.db.query("storeMeta").withIndex("by_store", (q) => q.eq("store", store)).unique();
      const age = m ? Math.floor((dayStart(to, 0) - dayStart(m.updatedAt, 0)) / DAY) : Infinity;
      if (age > maxDays) stale.push(`${label} (${m ? `${age} days` : "never written"})`);
    }
    const issue = await ctx.db.query("issues").order("desc").first();

    return {
      content: { ...content, newPapers },
      totals: { papersLive, newsLive, podcastsLive },
      signatures,
      subs, replies: replies.length, unseenReplies, asks,
      issue: issue ? { week: issue.week, status: issue.status, recipients: issue.recipients ?? 0 } : null,
      health: {
        lastSync: lastSync ? (lastSync.finishedAt ?? lastSync.startedAt) : null,
        syncFinished: Boolean(lastSync?.finishedAt),
        stale,
      },
    };
  },
});

// ------------------------------------------------------------------ PostHog

export type Traffic = {
  visitors: number; pageviews: number; searches: number; outbound: number; signups: number;
  apiRequests: number; apiClients: number; mcpClients: number; mcpCalls: number;
  downloads: number; feedFetches: number; feeds: number;
};

const posthogReady = () => Boolean(process.env.POSTHOG_API_KEY?.startsWith("phx_") &&
  /^\d+$/.test(process.env.POSTHOG_PROJECT_ID || ""));

async function hogql(query: string): Promise<any[][]> {
  // the query API lives on the app host (eu.posthog.com), not the ingest host
  const host = (process.env.POSTHOG_APP_HOST ||
    (process.env.POSTHOG_HOST || "https://eu.i.posthog.com").replace("://eu.i.", "://eu.").replace("://us.i.", "://us."))
    .replace(/\/$/, "");
  const r = await fetch(`${host}/api/projects/${process.env.POSTHOG_PROJECT_ID}/query/`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${process.env.POSTHOG_API_KEY}` },
    body: JSON.stringify({ query: { kind: "HogQLQuery", query }, name: "daily stats email" }),
  });
  if (!r.ok) throw new Error(`PostHog query: HTTP ${r.status}`);
  return ((await r.json()) as any).results ?? [];
}

const ts = (t: number) => `toDateTime('${new Date(t).toISOString().slice(0, 19).replace("T", " ")}', 'UTC')`;

/** One query for the counts of every window, so the email costs a few calls. */
async function traffic(windows: Window[]): Promise<Traffic[]> {
  const cols = (w: Window) => {
    const inW = `timestamp >= ${ts(w.from)} and timestamp < ${ts(w.to)}`;
    const ep = "JSONExtractString(properties.feature_json, 'endpoint')";
    return [
      `uniqIf(properties.anonymous_customer_id, ${inW} and event = '$pageview' and properties.entity = 'visitor')`,
      `countIf(${inW} and event = '$pageview' and properties.entity = 'visitor')`,
      `countIf(${inW} and event in ('submitted_site_search', 'searched', 'routed_query'))`,
      `countIf(${inW} and event = 'clicked_outbound_link')`,
      `countIf(${inW} and event = 'requested_newsletter_signup')`,
      // external API use: callers that are not the site's own pages
      `countIf(${inW} and event = 'requested_api' and properties.entity != 'visitor' and ${ep} != '/rss' and not startsWith(${ep}, '/export'))`,
      `uniqIf(properties.anonymous_customer_id, ${inW} and event = 'requested_api' and properties.entity != 'visitor' and ${ep} != '/rss' and not startsWith(${ep}, '/export'))`,
      `uniqIf(properties.anonymous_customer_id, ${inW} and event = 'connected_mcp_client')`,
      `countIf(${inW} and event = 'called_mcp_tool')`,
      `countIf(${inW} and (event = 'downloaded_export' or (event = 'requested_api' and startsWith(${ep}, '/export/') and properties.entity != 'visitor')))`,
      `countIf(${inW} and event = 'requested_api' and ${ep} = '/rss')`,
      `uniqIf(properties.link, ${inW} and event = 'requested_api' and ${ep} = '/rss')`,
    ];
  };
  const from = Math.min(...windows.map((w) => w.from)), to = Math.max(...windows.map((w) => w.to));
  const [row] = await hogql(`select ${windows.flatMap(cols).join(", ")} from events ` +
    `where timestamp >= ${ts(from)} and timestamp < ${ts(to)}`);
  const n = 12;
  return windows.map((_, i) => {
    const r = (row ?? []).slice(i * n, i * n + n).map(Number);
    return { visitors: r[0], pageviews: r[1], searches: r[2], outbound: r[3], signups: r[4],
      apiRequests: r[5], apiClients: r[6], mcpClients: r[7], mcpCalls: r[8],
      downloads: r[9], feedFetches: r[10], feeds: r[11] };
  });
}

async function topLists(w: Window) {
  const inW = `timestamp >= ${ts(w.from)} and timestamp < ${ts(w.to)}`;
  const [pages, refs, tools, files] = await Promise.all([
    hogql(`select properties.$pathname, count() as n from events where ${inW} and event = '$pageview' ` +
      `and properties.entity = 'visitor' group by 1 order by n desc limit 5`),
    hogql(`select properties.$referring_domain, count() as n from events where ${inW} and event = '$pageview' ` +
      `and properties.entity = 'visitor' and properties.$referring_domain not in ('$direct', 'aifaultline.com', 'www.aifaultline.com') ` +
      `group by 1 order by n desc limit 3`),
    hogql(`select JSONExtractString(properties.feature_json, 'tool'), count() as n from events where ${inW} ` +
      `and event = 'called_mcp_tool' group by 1 order by n desc limit 5`),
    hogql(`select coalesce(nullIf(JSONExtractString(properties.feature_json, 'file'), ''), ` +
      `replaceOne(JSONExtractString(properties.feature_json, 'endpoint'), '/export/', '')), count() as n ` +
      `from events where ${inW} and (event = 'downloaded_export' or (event = 'requested_api' ` +
      `and startsWith(JSONExtractString(properties.feature_json, 'endpoint'), '/export/') and properties.entity != 'visitor')) ` +
      `group by 1 order by n desc limit 5`),
  ]);
  const pairs = (rows: any[][]) => rows.map(([k, n]) => [String(k || "(none)"), Number(n)] as [string, number]);
  return { pages: pairs(pages), referrers: pairs(refs), tools: pairs(tools), files: pairs(files) };
}

// -------------------------------------------------------------------- email

const fmt = (n: number) => n.toLocaleString("en-US");
function delta(now: number, before: number) {
  if (!before && !now) return "";
  if (!before) return "new";
  const p = Math.round(((now - before) / before) * 100);
  return p === 0 ? "same" : `${p > 0 ? "+" : ""}${p}%`;
}

const TH = "width:96px;text-align:right;font-size:12px;font-weight:400;color:#50617a;padding:4px 0 4px 12px";
const TD = "width:96px;text-align:right;padding:6px 0 6px 12px;border-top:1px solid #e5edf5;white-space:nowrap";
const TL = "padding:6px 0;border-top:1px solid #e5edf5";

type Row = [label: string, day: number, weekAgo: number, week: number];

function table(title: string, rows: Row[]) {
  const head = `<p style="font-size:12px;letter-spacing:.04em;text-transform:uppercase;color:#50617a;margin:28px 0 4px">${esc(title)}</p>`;
  const body = rows.map(([label, d, wa, wk]) =>
    `<tr><td style="${TL}">${esc(label)}</td><td style="${TD}"><b>${fmt(d)}</b></td>` +
    `<td style="${TD};color:#50617a;font-size:14px">${delta(d, wa)}</td><td style="${TD}">${fmt(wk)}</td></tr>`).join("");
  return head + `<table style="width:100%;border-collapse:collapse;font-size:16px"><tr><th></th>` +
    `<th style="${TH}">Yesterday</th><th style="${TH}">vs week before</th><th style="${TH}">Last 7 days</th></tr>${body}</table>`;
}
const list = (title: string, items: string[]) => items.length
  ? `<p style="font-size:14px;margin:12px 0 0"><span style="color:#50617a">${esc(title)}:</span> ${items.join(" · ")}</p>` : "";

export function render(day: string, s: any, sWeekAgo: any, sWeek: any,
  t: Traffic[] | null, top: Awaited<ReturnType<typeof topLists>> | null, posthogNote: string) {
  const r = (label: string, f: (x: any) => number): Row => [label, f(s), f(sWeekAgo), f(sWeek)];
  const tr = (label: string, f: (x: Traffic) => number): Row => [label, f(t![0]), f(t![1]), f(t![2])];
  const c = s.content, tot = s.totals;
  const lede = [
    `${fmt(c.paper.published)} paper${c.paper.published === 1 ? "" : "s"} and ${fmt(c.article.published)} news item${c.article.published === 1 ? "" : "s"} published`,
    t ? `${fmt(t[0].visitors)} visitor${t[0].visitors === 1 ? "" : "s"}` : null,
    `${fmt(s.subs.newConfirmed)} new subscriber${s.subs.newConfirmed === 1 ? "" : "s"}`,
  ].filter(Boolean).join(", ") + ".";

  let html = `<p style="font-size:22px;line-height:28px;font-weight:300;margin:0 0 8px">Yesterday on AI Fault Line</p>` +
    `<p style="margin:0 0 4px">${esc(lede)}</p>` + small(`${day} (UTC). Change is against the same weekday a week earlier.`);

  html += table("Content", [
    r("Papers published", (x) => x.content.paper.published),
    r("Papers collected", (x) => x.content.paper.collected),
    r("News items published", (x) => x.content.article.published),
    r("News items collected", (x) => x.content.article.collected),
    ...(s.signatures ? [r("New signatures", (x) => x.signatures?.added ?? 0)] : []),
  ]);
  html += small(`Live now: ${fmt(tot.papersLive)} papers, ${fmt(tot.newsLive)} news items (${fmt(tot.podcastsLive)} podcasts)` +
    (s.signatures ? `, ${fmt(s.signatures.total)} signatures` : "") +
    (c.paper.withdrawn || c.article.withdrawn ? `. Taken off the site: ${c.paper.withdrawn} paper${c.paper.withdrawn === 1 ? "" : "s"}, ${c.article.withdrawn} news item${c.article.withdrawn === 1 ? "" : "s"}` : "") + ".");
  if (c.newPapers.length) html += `<p style="font-size:14px;margin:8px 0 0;color:#50617a">New papers:</p>` +
    `<ul style="font-size:14px;margin:4px 0 0;padding-left:18px">` +
    c.newPapers.map((p: any) => `<li><a href="${p.url}" style="color:#533afd">${esc(p.title)}</a></li>`).join("") + `</ul>`;

  if (t) {
    html += table("Visitors", [
      tr("Visitors", (x) => x.visitors), tr("Page views", (x) => x.pageviews),
      tr("Searches", (x) => x.searches), tr("Clicks to sources", (x) => x.outbound),
    ]);
    if (top) html += list("Top pages", top.pages.map(([p, n]) => `${esc(p)} ${n}`)) +
      list("Referrers", top.referrers.map(([p, n]) => `${esc(p)} ${n}`));
    html += table("API, MCP and data", [
      tr("API requests", (x) => x.apiRequests), tr("API callers", (x) => x.apiClients),
      tr("MCP clients connected", (x) => x.mcpClients), tr("MCP tool calls", (x) => x.mcpCalls),
      tr("Data downloads", (x) => x.downloads), tr("RSS feed fetches", (x) => x.feedFetches),
    ]);
    if (top) html += list("MCP tools", top.tools.map(([p, n]) => `${esc(p)} ${n}`)) +
      list("Downloads", top.files.map(([p, n]) => `${esc(p)} ${n}`));
  } else {
    html += small(`Visitor, API, MCP and download numbers unavailable: ${esc(posthogNote)}`);
  }

  html += table("Newsletter", [
    r("New confirmed subscribers", (x) => x.subs.newConfirmed),
    r("Signups waiting to confirm", (x) => x.subs.newPending),
    r("Unsubscribes", (x) => x.subs.left),
    r("Replies", (x) => x.replies),
    ...(t ? [tr("Signup forms sent", (x) => x.signups)] : []),
  ]);
  html += small(`${fmt(s.subs.confirmed)} confirmed subscribers, ${fmt(s.subs.pending)} pending` +
    (s.unseenReplies ? `, ${s.unseenReplies} unread repl${s.unseenReplies === 1 ? "y" : "ies"}` : "") +
    (s.issue ? `. Issue ${esc(s.issue.week)}: ${s.issue.status === "sent" ? `sent to ${s.issue.recipients}` : s.issue.status}` : "") + ".");

  html += table("Ask the guide", [
    r("Questions", (x) => x.asks.questions), r("Answered", (x) => x.asks.answered),
    r("Declined", (x) => x.asks.declined), r("Errors", (x) => x.asks.errors),
  ]);
  html += small(`Cost yesterday $${s.asks.costUsd.toFixed(2)} of the $${Number(process.env.ASK_DAILY_BUDGET_USD || 15)} daily budget.`);
  if (s.asks.latest.length) html += list("Latest questions", s.asks.latest.map((q: string) => `“${esc(q)}”`));

  const h = s.health;
  const health = [
    h.lastSync ? `Last sync ${new Date(h.lastSync).toISOString().slice(0, 16).replace("T", " ")} UTC${h.syncFinished ? "" : " (not finished)"}` : "No sync yet",
    h.stale.length ? `stale: ${h.stale.join(", ")}` : "all pipelines fresh",
  ].join("; ");
  html += `<p style="font-size:12px;letter-spacing:.04em;text-transform:uppercase;color:#50617a;margin:28px 0 4px">Pipelines</p>` +
    `<p style="margin:0">${esc(health)}.</p>`;
  html += small(`<a href="${siteUrl()}/" style="color:#50617a">Site</a> · ` +
    `<a href="https://eu.posthog.com/project/${esc(process.env.POSTHOG_PROJECT_ID || "")}" style="color:#50617a">PostHog</a> · ` +
    `<a href="${backendUrl()}/api/status" style="color:#50617a">Status</a>. Counts only; no addresses or visitor ids.`);

  const text = `Yesterday on AI Fault Line (${day} UTC)\n\n${lede}\n\n` +
    `Papers published ${c.paper.published}, news published ${c.article.published}` +
    (t ? `\nVisitors ${t[0].visitors}, page views ${t[0].pageviews}\nAPI requests ${t[0].apiRequests}, MCP tool calls ${t[0].mcpCalls}, downloads ${t[0].downloads}, RSS fetches ${t[0].feedFetches}` : "") +
    `\nSubscribers +${s.subs.newConfirmed} (${s.subs.confirmed} confirmed)\nAsk: ${s.asks.questions} questions, $${s.asks.costUsd.toFixed(2)}\n${health}.`;
  return { subject: `AI Fault Line, ${day}: ${lede.replace(/\.$/, "")}`, html: shell(html), text };
}

/** Build yesterday's email; send it to the owner unless `dry`. */
export const send = internalAction({
  args: { dry: v.optional(v.boolean()), daysAgo: v.optional(v.number()) },
  handler: async (ctx, { dry, daysAgo }) => {
    if (!dry && process.env.DAILY_STATS === "0") return { sent: false, reason: "DAILY_STATS=0" };
    const now = Date.now(), n = Math.max(1, daysAgo ?? 1);
    const day: Window = { from: dayStart(now, n), to: dayStart(now, n - 1) };
    const weekAgo: Window = { from: day.from - 7 * DAY, to: day.to - 7 * DAY };
    const week: Window = { from: day.to - 7 * DAY, to: day.to };
    const [s, sWeekAgo, sWeek] = await Promise.all([
      ctx.runQuery(internal.stats.convexStats, { ...day, details: true }),
      ctx.runQuery(internal.stats.convexStats, weekAgo),
      ctx.runQuery(internal.stats.convexStats, week),
    ]);

    let t: Traffic[] | null = null, top = null, note = "";
    if (!posthogReady()) note = "set POSTHOG_API_KEY (a personal key, phx_) and POSTHOG_PROJECT_ID on Convex";
    else {
      try {
        [t, top] = await Promise.all([traffic([day, weekAgo, week]), topLists(day)]);
      } catch (e: any) {
        note = String(e?.message ?? e).slice(0, 120);
      }
    }
    const mail = render(isoDay(day.from), s, sWeekAgo, sWeek, t, top, note);
    if (dry) return { sent: false, dry: true, ...mail, posthog: t ? "ok" : note };

    const owner = process.env.NEWSLETTER_OWNER_EMAIL;
    if (!owner || !sendingEnabled()) return { sent: false, reason: "NEWSLETTER_OWNER_EMAIL or sending not configured" };
    await ctx.runMutation(internal.stats.deliver, { to: owner, subject: mail.subject, html: mail.html, text: mail.text,
      day: isoDay(day.from), posthog: Boolean(t) });
    return { sent: true, subject: mail.subject, posthog: t ? "ok" : note };
  },
});

export const deliver = internalMutation({
  args: { to: v.string(), subject: v.string(), html: v.string(), text: v.string(), day: v.string(), posthog: v.boolean() },
  handler: async (ctx, a) => {
    await resend.sendEmail(ctx, { from: process.env.NEWSLETTER_FROM!, to: a.to, subject: a.subject, html: a.html, text: a.text });
    await trackServer(ctx, "newsletter", "owner-daily-stats", [
      { activity: "sent_daily_stats", features: { day: a.day, with_posthog: a.posthog } },
    ]);
  },
});
