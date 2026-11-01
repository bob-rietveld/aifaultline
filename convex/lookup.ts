// Is this URL, DOI or title on AI Fault Line? (Bob, 2026-11-01)
// GET /api/lookup?q= and the MCP tool `lookup` answer from the published
// mirror only: a match is an item the site shows, with its page link; anything
// else is "not on the site", whether it was never collected or held back, so
// no curation decision leaks. The private answer (held, and why) is
// scripts/lookup.py, which reads the stores with the deploy key.
import { v } from "convex/values";
import { query } from "./_generated/server";
import { articleOut, paperOut } from "./content";

const DROP_PARAMS = /^(utm_.*|fbclid|gclid|mc_cid|mc_eid|ref|ref_src|source|s|share|via)$/;
const DOI_RE = /\b(10\.\d{4,9}\/[^\s"<>]+)/i;
const ARXIV_RE = /^(?:arxiv:)?(\d{4}\.\d{4,5})(?:v\d+)?$/i;

export function normDoi(s: string): string | null {
  let t = s || "";
  try { t = decodeURIComponent(t); } catch { /* keep as is */ }
  const m = DOI_RE.exec(t);
  return m ? m[1].replace(/[.,;)\/]+$/, "").toLowerCase() : null;
}

// One comparable form of a link; must match scripts/lookup.py: norm_link().
export function normLink(input: string): string | null {
  let s = (input || "").trim();
  if (!s) return null;
  let m = ARXIV_RE.exec(s);
  if (m) return `arxiv:${m[1]}`;
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(s)) {
    if (/^(doi:)?10\.\d{4,9}\//i.test(s)) return `doi:${normDoi(s)}`;
    if (!/^[\w-]+(\.[\w-]+)+(\/|$)/.test(s)) return null; // a title, not a link
    s = "https://" + s;
  }
  let u: URL;
  try { u = new URL(s); } catch { return null; }
  let host = u.hostname.toLowerCase();
  if (host.startsWith("www.")) host = host.slice(4);
  const path = u.pathname.replace(/\/+$/, "");
  if ((host === "doi.org" || host === "dx.doi.org") && normDoi(path.slice(1))) {
    return `doi:${normDoi(path.slice(1))}`;
  }
  if (host === "arxiv.org" || host.endsWith(".arxiv.org")) {
    m = /^\/(?:abs|pdf|html)\/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?$/i.exec(path);
    if (m) return `arxiv:${m[1]}`;
  }
  const params = [...u.searchParams.entries()]
    .filter(([k]) => !DROP_PARAMS.test(k.toLowerCase()))
    .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
  // the same encoding as Python's urllib.parse.urlencode (spaces as +)
  const enc = (x: string) => encodeURIComponent(x).replace(/%20/g, "+")
    .replace(/[!'()*]/g, (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase());
  const qs = params.map(([k, v]) => `${enc(k)}=${enc(v)}`).join("&");
  return `${host}${path.toLowerCase()}${qs ? "?" + qs : ""}`;
}

export const normTitle = (t: string) => (t || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

export const lookup = query({
  args: { q: v.string() },
  handler: async (ctx, { q }) => {
    const text = q.trim().slice(0, 1000);
    const link = normLink(text);
    const matches: any[] = [];
    const seen = new Set<string>();
    async function add(table: "papers" | "articles", key: string, how: string) {
      if (seen.has(table + key)) return;
      const d = await (ctx.db.query(table) as any).withIndex("by_key", (x: any) => x.eq("key", key)).unique();
      if (!d || !d.published) return;
      seen.add(table + key);
      matches.push({ matched_on: how, ...(table === "papers" ? paperOut(d) : articleOut(d)) });
    }
    if (link) {
      const rows = await ctx.db.query("itemLinks").withIndex("by_link", (x) => x.eq("link", link)).take(10);
      for (const r of rows) await add(r.table, r.key, "link");
    }
    const similar: any[] = [];
    // a title (or a DOI no item carries): exact title first, then close ones
    if (!matches.length && (!link || link.startsWith("doi:")) && normTitle(text).length >= 4) {
      const want = normTitle(text);
      const papers = await ctx.db.query("papers")
        .withSearchIndex("search", (s) => s.search("searchText", text).eq("published", true)).take(5);
      const news = await ctx.db.query("articles")
        .withSearchIndex("search", (s) => s.search("searchText", text).eq("published", true)).take(5);
      for (const d of papers) {
        if (normTitle(d.title) === want) await add("papers", d.key, "title");
        else similar.push(paperOut(d));
      }
      for (const d of news) {
        if (normTitle(d.title) === want) await add("articles", d.key, "title");
        else similar.push(articleOut(d));
      }
    }
    return {
      query: text,
      normalised: link || normTitle(text),
      on_site: matches.length > 0,
      matches,
      similar: matches.length ? [] : similar.slice(0, 5),
      note: matches.length
        ? "Published on AI Fault Line."
        : "Not on AI Fault Line: the guide has no published paper or news item with this link or title. " +
          "Items the editors have not published are not listed.",
    };
  },
});
