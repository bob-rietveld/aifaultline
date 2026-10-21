// RSS feeds a reader can tailor (GET /rss, built on the site at /sources/rss/).
//
// Filters, all optional and combinable: question (productivity, jobs,
// inequality, regulation, pace), type (paper, news, podcast), category (labs,
// research, news, newsletters, podcasts), source (the slug from /sources/<slug>/),
// region and topic (news only), limit (1-100, default 50). Each comma-separated
// list matches any of its values. Every item is a published record; the source,
// category and questions are the ones scripts/convex_sync.py sends with it, so a
// feed matches the site's /sources/ pages exactly. No scores reach this file.
import { v } from "convex/values";
import { query } from "./_generated/server";

export const QUESTIONS: Record<string, string> = {
  productivity: "Will AI actually boost productivity and growth?",
  jobs: "Will AI destroy more jobs than it creates?",
  inequality: "Will AI widen inequality?",
  regulation: "Should governments act on AI now?",
  pace: "How fast will the impact arrive?",
};
export const TYPES: Record<string, string> = { paper: "Research", news: "News", podcast: "Podcasts" };
export const CATEGORIES: Record<string, string> = {
  labs: "AI labs",
  research: "Journals and working papers",
  news: "News outlets",
  newsletters: "Newsletters",
  podcasts: "Podcasts",
};
const REGIONS: Record<string, string> = { us: "US", eu: "EU", global: "Global" };

const siteUrl = () =>
  (process.env.SITE_URL || "https://wemustactnow.onrender.com").replace(/\/$/, "");

const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

// "2026-10-16", or the year (and month) of "July 2026"
function isoDay(d: unknown): string {
  const s = String(d || "");
  const m = /^\d{4}-\d{2}(-\d{2})?/.exec(s);
  if (m) return m[0].length === 7 ? m[0] + "-01" : m[0];
  const y = /\d{4}/.exec(s);
  if (!y) return "";
  const mo = MONTHS.findIndex((n) => s.toLowerCase().includes(n)) + 1;
  return `${y[0]}-${String(mo || 1).padStart(2, "0")}-01`;
}

const list = (s?: string) =>
  (s || "").split(",").map((x) => x.trim().toLowerCase()).filter(Boolean);

export type FeedFilters = {
  question?: string; type?: string; category?: string; source?: string;
  region?: string; topic?: string; limit?: number;
};

// unknown filter values, so the route can say what is wrong instead of serving an empty feed
export function invalidFilters(f: FeedFilters): string[] {
  const bad: string[] = [];
  const check = (name: string, vals: string[], allowed: Record<string, string>) => {
    for (const x of vals) if (!(x in allowed)) bad.push(`${name}=${x} (one of ${Object.keys(allowed).join(", ")})`);
  };
  check("question", list(f.question), QUESTIONS);
  check("type", list(f.type), TYPES);
  check("category", list(f.category), CATEGORIES);
  check("region", list(f.region), REGIONS);
  return bad;
}

export const feedItems = query({
  args: {
    question: v.optional(v.string()),
    type: v.optional(v.string()),
    category: v.optional(v.string()),
    source: v.optional(v.string()),
    region: v.optional(v.string()),
    topic: v.optional(v.string()),
    limit: v.optional(v.number()),
  },
  handler: async (ctx, f) => {
    const qs = list(f.question), types = list(f.type), cats = list(f.category),
      srcs = list(f.source), regions = list(f.region),
      topics = (f.topic || "").split(",").map((x) => x.trim().toLowerCase()).filter(Boolean);
    const limit = Math.max(1, Math.min(100, Math.floor(f.limit ?? 50)));
    const keep = (it: { type: string; questions: string[]; category: string; sourceSlug: string;
                        region: string; topic: string }) =>
      (!qs.length || qs.some((q) => it.questions.includes(q))) &&
      (!types.length || types.includes(it.type)) &&
      (!cats.length || cats.includes(it.category)) &&
      (!srcs.length || srcs.includes(it.sourceSlug)) &&
      (!regions.length || (it.type !== "paper" && regions.includes(it.region))) &&
      (!topics.length || (it.type !== "paper" && topics.includes(it.topic.toLowerCase())));
    const out = [];
    if (!types.length || types.includes("paper")) {
      for (const d of await ctx.db.query("papers")
        .withIndex("by_published_year", (q) => q.eq("published", true)).collect()) {
        const p = d.data || {};
        const it = {
          type: "paper", questions: p.questions || [], category: p.source_category || "",
          sourceSlug: p.source_slug || "", region: "", topic: "",
        };
        if (!keep(it)) continue;
        const authors = (p.authors || []).map((a: any) => a.name).filter(Boolean);
        out.push({
          ...it, id: d.key, title: d.title, url: `${siteUrl()}/research/p/${d.slug}/`,
          date: isoDay(p.date), source: p.source_name || p.venue || "",
          authors, summary: p.summary || p.abstract || "",
        });
      }
    }
    if (!types.length || types.includes("news") || types.includes("podcast")) {
      for (const d of await ctx.db.query("articles")
        .withIndex("by_published_date", (q) => q.eq("published", true)).collect()) {
        const a = d.data || {};
        const it = {
          type: d.kind === "podcast" ? "podcast" : "news", questions: a.questions || [],
          category: a.source_category || "", sourceSlug: a.source_slug || "",
          region: d.region || "global", topic: d.topic || "",
        };
        if (!keep(it)) continue;
        out.push({
          ...it, id: d.key, title: d.title, url: a.url || `${siteUrl()}/news/`,
          date: isoDay(d.date || a.date), source: a.source_name || a.show || a.outlet || "",
          authors: [] as string[], summary: a.summary || a.description || "",
        });
      }
    }
    out.sort((x, y) => (y.date || "").localeCompare(x.date || "") || x.title.localeCompare(y.title));
    return out.slice(0, limit);
  },
});

const xml = (s: unknown) =>
  String(s ?? "").replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const clip = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s);

const rfc822 = (day: string) => {
  const t = Date.parse(day ? day + "T00:00:00Z" : "");
  return Number.isNaN(t) ? "" : new Date(t).toUTCString();
};

// "Jobs · Research · AI labs" — the channel title names what the reader picked
export function feedTitle(f: FeedFilters, sourceName?: string): string {
  const parts: string[] = [];
  const name = (vals: string[], labels: Record<string, string>) =>
    vals.map((x) => labels[x] || x).join(" or ");
  if (list(f.question).length) parts.push(name(list(f.question), QUESTIONS));
  if (sourceName) parts.push(sourceName);
  else if (list(f.source).length) parts.push(list(f.source).join(" or "));
  if (list(f.category).length) parts.push(name(list(f.category), CATEGORIES));
  if (list(f.type).length) parts.push(name(list(f.type), TYPES));
  if (list(f.region).length) parts.push(name(list(f.region), REGIONS));
  if (f.topic) parts.push(f.topic);
  return "AI & the Economy" + (parts.length ? ": " + parts.join(" · ") : "");
}

export function renderRss(items: any[], f: FeedFilters, selfUrl: string): string {
  const site = siteUrl();
  // a single-source feed is titled by the source's display name
  const srcs = list(f.source);
  const sourceName = srcs.length === 1 ? items.find((it) => it.sourceSlug === srcs[0])?.source : undefined;
  const link = srcs.length === 1 ? `${site}/sources/${srcs[0]}/` : `${site}/sources/rss/`;
  const entries = items.map((it) => {
    const cats = [TYPES[it.type], it.source, ...it.questions.map((q: string) => QUESTIONS[q])]
      .filter(Boolean).map((c) => `<category>${xml(c)}</category>`).join("");
    const by = it.authors.length
      ? it.authors.slice(0, 3).join(", ") + (it.authors.length > 3 ? " et al." : "") : "";
    const meta = [it.source, by].filter(Boolean).join(" · ");
    const desc = (meta ? `<p>${xml(meta)}</p>` : "") +
      (it.summary ? `<p>${xml(clip(String(it.summary), 1200))}</p>` : "");
    const date = rfc822(it.date);
    return `<item><title>${xml(it.title)}</title><link>${xml(it.url)}</link>` +
      `<guid isPermaLink="false">${xml(`${it.type}:${it.id}`)}</guid>` +
      (date ? `<pubDate>${date}</pubDate>` : "") + cats +
      `<description>${xml(desc)}</description></item>`;
  }).join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
<title>${xml(feedTitle(f, sourceName))}</title>
<link>${xml(link)}</link>
<atom:link href="${xml(selfUrl)}" rel="self" type="application/rss+xml"/>
<description>New research, news and podcast episodes on AI's impact on the economy, from a neutral, evidence-cited field guide. Summaries are AI-written; see ${xml(site)}/about/.</description>
<language>en</language>
<lastBuildDate>${new Date().toUTCString()}</lastBuildDate>
${entries}
</channel>
</rss>
`;
}
