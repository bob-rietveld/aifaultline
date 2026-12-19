// Public, read-only access to the published content. Everything the site,
// the /api routes and the MCP server read goes through these functions, and
// every one of them filters on `published`. Nothing here returns subscriber
// data or decision-model scores (the latter never reach Convex at all).
import { v } from "convex/values";
import { query } from "./_generated/server";
import type { Doc } from "./_generated/dataModel";
import { QUESTION_FLAGS } from "./schema";

// the site's search box shows these by default; "page" (a section of any site
// page) and "indicator" (an AI economic indicator series or test) are returned
// only when asked for, as the MCP server and Ask do
export const SEARCH_TYPES = ["paper", "news", "author", "claim"] as const;
export const ALL_TYPES = [...SEARCH_TYPES, "page", "indicator"] as const;
export type SearchType = (typeof ALL_TYPES)[number];

const siteUrl = () =>
  (process.env.SITE_URL || "https://aifaultline.com").replace(/\/$/, "");

const AI_LABEL =
  "AI-written, evidence-cited editorial content; see the methods and labeling rules at /about/";

function snippet(text: string | undefined, max = 280) {
  const s = (text || "").replace(/\s+/g, " ").trim();
  return s.length > max ? s.slice(0, max - 1).trimEnd() + "…" : s;
}

export function paperOut(d: Doc<"papers">, full = false) {
  const p = d.data || {};
  return {
    type: "paper" as const,
    id: d.key,
    title: d.title,
    url: `${siteUrl()}/research/p/${d.slug}/`,
    source_url: p.url || (p.doi ? `https://doi.org/${p.doi}` : null),
    year: d.year ?? null,
    theme: d.theme ?? null,
    authors: (p.authors || []).map((a: any) => a.name),
    venue: p.venue || null,
    summary: p.summary || null,
    snippet: snippet(p.summary || p.abstract),
    ...(full
      ? {
          abstract: p.abstract || null,
          doi: p.doi || null,
          lab_report: Boolean(p.lab),
          explainer: p.explainer || null,
          labels: p.explainer || p.summary ? [AI_LABEL] : [],
        }
      : {}),
  };
}

export function articleOut(d: Doc<"articles">, full = false) {
  const a = d.data || {};
  return {
    type: "news" as const,
    id: d.key,
    kind: d.kind,
    title: d.title,
    url: a.url || null,
    outlet: a.outlet || a.show || null,
    date: d.date ?? null,
    topic: d.topic ?? null,
    region: d.region ?? null,
    summary: a.summary || null,
    snippet: snippet(a.summary || a.description),
    ...(full ? { description: a.description || null, people: a.people || [] } : {}),
  };
}

export function personOut(d: Doc<"people">, full = false) {
  const p = d.data || {};
  return {
    type: "author" as const,
    id: d.personId,
    title: d.name,
    name: d.name,
    url: `${siteUrl()}/authors/${d.personId}/`,
    role: p.role_line || null,
    snippet: snippet(p.role_line || p.bio_md),
    ...(full
      ? {
          bio_md: p.bio_md || null,
          links: p.links || [],
          notable_works: p.notable_works || [],
          sources: p.sources || [],
          stances: p.stances || [],
          labels: [AI_LABEL],
        }
      : {}),
  };
}

export function indicatorOut(d: Doc<"indicators">, full = false) {
  const x = d.data || {};
  const obs: any[] = x.observations || [];
  return {
    type: "indicator" as const,
    id: d.key,
    kind: d.kind, // series | canary | evidence
    title: d.title,
    url: x.url || `${siteUrl()}/indicators/`,
    region: d.geo,
    region_name: x.geo_name || d.geo,
    description: x.description || x.name || null,
    source: x.source || null,
    snippet: snippet(d.kind === "evidence"
      ? `${x.name}, ${x.geo_name}, ${x.period}: ${x.category_label} (percentile ${x.percentile})`
      : `${x.description || d.title}. Latest: ${obs.length ? `${obs[obs.length - 1].period} = ${obs[obs.length - 1].value}` : "none"}`),
    ...(d.kind === "evidence"
      ? { test: { period: x.period, value: x.value, expected_range: x.expected_range, percentile: x.percentile,
          result: x.category_label, method: x.method } }
      : full ? { observations: obs, groups: x.groups || undefined }
        : { latest: obs[obs.length - 1] || null, observations_count: obs.length }),
    labels: ["Official statistics as the /indicators/ dashboards show them; differences between economies, not a measured effect of AI"],
  };
}

export function pageDocOut(d: Doc<"pageDocs">) {
  const x = d.data || {};
  return {
    type: "page" as const,
    id: d.key,
    title: x.heading ? `${d.title}: ${x.heading}` : d.title,
    url: x.url || `${siteUrl()}${d.path}`,
    path: d.path,
    snippet: snippet(d.searchText),
  };
}

export function claimOut(d: Doc<"claims">, full = false) {
  const c = d.data || {};
  return {
    type: "claim" as const,
    id: d.claim,
    title: d.title,
    statement: c.statement || null,
    url: `${siteUrl()}/debate/${d.claim}/`,
    snippet: snippet(c.note?.summary_md),
    stance_counts: c.stance_counts || null,
    ...(full
      ? {
          note: c.note || null,
          coded_authors: c.coded_authors || [],
          labels: [AI_LABEL],
        }
      : {}),
  };
}

const clamp = (n: number | undefined, lo: number, hi: number, dflt: number) =>
  Math.max(lo, Math.min(hi, Math.floor(n ?? dflt)));

export const search = query({
  args: {
    q: v.string(),
    types: v.optional(v.array(v.string())),
    limit: v.optional(v.number()),
    cursor: v.optional(v.string()),
    theme: v.optional(v.string()),
    topic: v.optional(v.string()),
    region: v.optional(v.string()),
    kind: v.optional(v.string()),
    question: v.optional(v.string()),
  },
  handler: async (ctx, args) => {
    const q = args.q.trim().slice(0, 200);
    // a debate question narrows papers and news by their flag, and the debates to that one
    const flag = args.question && args.question in QUESTION_FLAGS
      ? QUESTION_FLAGS[args.question as keyof typeof QUESTION_FLAGS] : undefined;
    const limit = clamp(args.limit, 1, 50, 20);
    const wanted = new Set(
      (args.types?.length ? args.types : SEARCH_TYPES).filter((t) =>
        (ALL_TYPES as readonly string[]).includes(t)),
    );
    if (!q) return { query: q, results: [] };
    const groups: any[][] = [];
    let nextCursor: string | null = null;
    // Convex allows one paginated query per function. A single selected type
    // can continue; mixed results remain a bounded overview of each index.
    async function read<T>(index: {
      take(n: number): Promise<T[]>;
      paginate(options: { numItems: number; cursor: string | null }): Promise<{ page: T[]; isDone: boolean; continueCursor: string }>;
    }): Promise<T[]> {
      if (wanted.size !== 1) return index.take(limit);
      const page = await index.paginate({ numItems: limit, cursor: args.cursor || null });
      nextCursor = page.isDone ? null : page.continueCursor;
      return page.page;
    }
    if (wanted.has("paper")) {
      const docs = await read(ctx.db.query("papers").withSearchIndex("search", (s) => {
        let x = s.search("searchText", q).eq("published", true);
        if (args.theme) x = x.eq("theme", args.theme);
        if (flag) x = x.eq(flag, true);
        return x;
      }));
      groups.push(docs.map((d) => paperOut(d)));
    }
    if (wanted.has("news")) {
      const docs = await read(ctx.db.query("articles").withSearchIndex("search", (s) => {
        let x = s.search("searchText", q).eq("published", true);
        if (args.topic) x = x.eq("topic", args.topic);
        if (args.region) x = x.eq("region", args.region);
        if (args.kind) x = x.eq("kind", args.kind);
        if (flag) x = x.eq(flag, true);
        return x;
      }));
      groups.push(docs.map((d) => articleOut(d)));
    }
    if (wanted.has("author")) {
      const docs = await read(ctx.db.query("people").withSearchIndex("search", (s) =>
        s.search("searchText", q).eq("published", true)));
      groups.push(docs.map((d) => personOut(d)));
    }
    if (wanted.has("claim")) {
      const docs = await read(ctx.db.query("claims").withSearchIndex("search", (s) =>
        s.search("searchText", q).eq("published", true)));
      groups.push(docs.filter((d) => !flag || d.claim === args.question).map((d) => claimOut(d)));
    }
    if (wanted.has("page")) {
      const docs = await read(ctx.db.query("pageDocs").withSearchIndex("search", (s) =>
        s.search("searchText", q).eq("published", true)));
      groups.push(docs.map((d) => pageDocOut(d)));
    }
    if (wanted.has("indicator")) {
      const docs = await read(ctx.db.query("indicators").withSearchIndex("search", (s) => {
        let x = s.search("searchText", q).eq("published", true);
        if (args.region) x = x.eq("geo", args.region);
        return x;
      }));
      groups.push(docs.map((d) => indicatorOut(d)));
    }
    // each group is relevance-ordered; interleave so one type can't crowd out the rest
    const results: any[] = [];
    for (let i = 0; results.length < limit && groups.some((g) => i < g.length); i++) {
      for (const g of groups) if (i < g.length && results.length < limit) results.push(g[i]);
    }
    return { query: q, results, nextCursor };
  },
});

export const getPaper = query({
  args: { id: v.string() },
  handler: async (ctx, { id }) => {
    const d =
      (await ctx.db.query("papers").withIndex("by_key", (q) => q.eq("key", id)).unique()) ??
      (await ctx.db.query("papers").withIndex("by_slug", (q) => q.eq("slug", id)).unique());
    return d && d.published ? paperOut(d, true) : null;
  },
});

export const recentPapers = query({
  args: { limit: v.optional(v.number()) },
  handler: async (ctx, { limit }) => {
    const docs = await ctx.db.query("papers")
      .withIndex("by_published_year", (q) => q.eq("published", true))
      .order("desc").take(clamp(limit, 1, 100, 20));
    return docs.map((d) => paperOut(d));
  },
});

export const recentNews = query({
  args: {
    limit: v.optional(v.number()),
    kind: v.optional(v.string()),
    topic: v.optional(v.string()),
    region: v.optional(v.string()),
  },
  handler: async (ctx, args) => {
    const limit = clamp(args.limit, 1, 100, 20);
    const out = [];
    for await (const d of ctx.db.query("articles")
      .withIndex("by_published_date", (q) => q.eq("published", true)).order("desc")) {
      if (args.kind && d.kind !== args.kind) continue;
      if (args.topic && d.topic !== args.topic) continue;
      if (args.region && d.region !== args.region) continue;
      out.push(articleOut(d));
      if (out.length >= limit) break;
    }
    return out;
  },
});

export const getAuthor = query({
  args: { id: v.string() },
  handler: async (ctx, { id }) => {
    const d = await ctx.db.query("people")
      .withIndex("by_personId", (q) => q.eq("personId", id)).unique();
    return d && d.published ? personOut(d, true) : null;
  },
});

export const listAuthors = query({
  args: {},
  handler: async (ctx) => {
    const docs = await ctx.db.query("people").collect();
    return docs.filter((d) => d.published).map((d) => personOut(d))
      .sort((a, b) => a.name.localeCompare(b.name));
  },
});

export const getClaim = query({
  args: { id: v.string() },
  handler: async (ctx, { id }) => {
    const d = await ctx.db.query("claims").withIndex("by_claim", (q) => q.eq("claim", id)).unique();
    return d && d.published ? claimOut(d, true) : null;
  },
});

export const listClaims = query({
  args: {},
  handler: async (ctx) => {
    const docs = await ctx.db.query("claims").collect();
    return docs.filter((d) => d.published)
      .sort((a, b) => (a.data?.order ?? 99) - (b.data?.order ?? 99))
      .map((d) => claimOut(d));
  },
});

async function getPageData(ctx: any, name: string) {
  const d = await ctx.db.query("pages").withIndex("by_name", (q: any) => q.eq("name", name)).unique();
  return d && d.published ? d.data : null;
}

export const getPage = query({
  args: { name: v.string() },
  handler: async (ctx, { name }) => getPageData(ctx, name),
});

/** One site page's full text (its markdown copy), by path, e.g. "/debate/jobs/". */
export const getSitePage = query({
  args: { path: v.string() },
  handler: async (ctx, { path }) => {
    let p = path.trim().replace(/^https?:\/\/[^/]+/, "").split(/[?#]/)[0] || "/";
    if (!p.startsWith("/")) p = "/" + p;
    if (!p.endsWith("/")) p += "/";
    const docs = (await ctx.db.query("pageDocs").withIndex("by_path", (q) => q.eq("path", p)).collect())
      .filter((d) => d.published).sort((a, b) => (a.data?.section ?? 0) - (b.data?.section ?? 0));
    if (!docs.length) return null;
    return {
      type: "page", path: p, title: docs[0].title, url: docs[0].data?.url || `${siteUrl()}${p}`,
      markdown: docs.map((d) => d.searchText).join("\n\n"),
      labels: ["The site page as published; sections marked AI-written are AI-written, see /about/"],
    };
  },
});

/** The AI economic indicators: series, canary lines and transformation tests, newest data included. */
export const listIndicators = query({
  args: { region: v.optional(v.string()), kind: v.optional(v.string()) },
  handler: async (ctx, { region, kind }) => {
    const docs = region
      ? await ctx.db.query("indicators").withIndex("by_published_geo", (q) => q.eq("published", true).eq("geo", region)).collect()
      : (await ctx.db.query("indicators").collect()).filter((d) => d.published);
    return docs.filter((d) => !kind || d.kind === kind).map((d) => indicatorOut(d))
      .sort((a, b) => a.id.localeCompare(b.id));
  },
});

export const getIndicator = query({
  args: { id: v.string() },
  handler: async (ctx, { id }) => {
    const d = await ctx.db.query("indicators").withIndex("by_key", (q) => q.eq("key", id)).unique();
    return d && d.published ? indicatorOut(d, true) : null;
  },
});

const MIRROR_TABLES = ["papers", "articles", "people", "claims", "pages", "indicators", "pageDocs"];

export const status = query({
  args: {},
  handler: async (ctx) => {
    const runs = (await ctx.db.query("syncRuns").order("desc").take(30)).filter((r) => r.finishedAt);
    // the last full content sync (the page index syncs on its own, after the build)
    const last = runs.find((r) => (r.counts as any)?.papers !== undefined) ?? runs[0];
    // when each public table was last synced and how many records it received,
    // so check_freshness.py --convex can tell a table the sync stopped filling
    const mirror: Record<string, { synced: string; sent: number }> = {};
    for (const r of runs) {
      for (const [t, n] of Object.entries((r.counts as any) || {})) {
        if (typeof n === "number" && !(t in mirror) && MIRROR_TABLES.includes(t)) {
          mirror[t] = { synced: new Date(r.finishedAt!).toISOString(), sent: n };
        }
      }
    }
    return {
      site: siteUrl(),
      last_sync: last ? new Date(last.finishedAt!).toISOString() : null,
      commit: last?.commit ?? null,
      counts: last?.counts ?? null,
      mirror,
      // when each pipeline store was last written (names and times only; the
      // stores themselves are private), for site/check_freshness.py
      stores: Object.fromEntries(
        (await ctx.db.query("storeMeta").collect())
          .map((m) => [m.store, new Date(m.updatedAt).toISOString()])),
    };
  },
});
