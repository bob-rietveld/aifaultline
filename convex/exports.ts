// Downloadable exports of the annotated papers and researcher profiles, as
// CSV and JSON, kept in Convex file storage and served at GET /export/<file>.
// Rebuilt by a daily cron (crons.ts) and after every sync, from the published
// mirror only: the same records the API serves, so no scores, decisions or
// subscriber data can end up in a file. One stored file per export; the
// previous one is deleted when its replacement is in place.
import { v } from "convex/values";
import { internal } from "./_generated/api";
import { internalAction, internalMutation, internalQuery, query } from "./_generated/server";
import { paperOut, personOut } from "./content";

export const EXPORT_FILES = ["papers.csv", "papers.json", "authors.csv", "authors.json"] as const;
const PAGE = 100;

const CLAIMS = ["productivity", "jobs", "inequality", "regulation", "pace"];

// ------------------------------------------------------------ reading

export const papersPage = internalQuery({
  args: { cursor: v.union(v.string(), v.null()) },
  handler: async (ctx, { cursor }) => {
    const r = await ctx.db.query("papers").paginate({ cursor, numItems: PAGE });
    const rows = r.page.filter((d) => d.published).map((d) => {
      const p = d.data || {};
      const institutions = new Set<string>();
      for (const a of p.authors || []) for (const i of a.institutions || []) if (i) institutions.add(i);
      const { type: _t, snippet: _s, ...out } = paperOut(d, true);
      return {
        ...out,
        date: p.date || null,
        institutions: [...institutions],
        open_access: p.open_access ?? null,
        cited_by: typeof p.cited_by === "number" ? p.cited_by : null,
        collected_from: p.source || null,
      };
    });
    return { rows, cursor: r.continueCursor, done: r.isDone };
  },
});

export const peoplePage = internalQuery({
  args: { cursor: v.union(v.string(), v.null()) },
  handler: async (ctx, { cursor }) => {
    const r = await ctx.db.query("people").paginate({ cursor, numItems: PAGE });
    const rows = r.page.filter((d) => d.published).map((d) => {
      const { type: _t, title: _n, snippet: _s, ...out } = personOut(d, true);
      return { ...out, updated: d.data?.updated || null };
    });
    return { rows, cursor: r.continueCursor, done: r.isDone };
  },
});

// ------------------------------------------------------------ formatting

function cell(x: unknown) {
  const s = x === null || x === undefined ? "" : Array.isArray(x) ? x.join("; ") : String(x);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

function toCsv(header: string[], rows: unknown[][]) {
  // BOM so Excel reads the file as UTF-8
  return "﻿" + [header, ...rows].map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";
}

function papersCsv(papers: any[]) {
  const header = [
    "id", "title", "year", "date", "authors", "institutions", "venue", "theme", "doi",
    "source_url", "page_url", "open_access", "cited_by", "lab_report", "summary",
    "question", "approach", "findings", "limitations", "method_type", "ai_written", "abstract",
  ];
  return toCsv(header, papers.map((p) => [
    p.id, p.title, p.year, p.date, p.authors, p.institutions, p.venue, p.theme, p.doi,
    p.source_url, p.url, p.open_access, p.cited_by, p.lab_report, p.summary,
    p.explainer?.question, p.explainer?.approach, p.explainer?.findings,
    p.explainer?.limitations, p.explainer?.method_type, p.labels.length > 0, p.abstract,
  ]));
}

function authorsCsv(people: any[]) {
  const header = [
    "id", "name", "role", "bio", "profile_url", "links", "sources",
    ...CLAIMS.flatMap((c) => [`${c}_position`, `${c}_confidence`]),
    "positions_coded", "updated", "ai_written",
  ];
  return toCsv(header, people.map((a) => {
    const by = new Map((a.stances || []).map((s: any) => [s.claim, s]));
    return [
      a.id, a.name, a.role, a.bio_md, a.url,
      (a.links || []).map((l: any) => l.url).filter(Boolean),
      (a.sources || []).map((s: any) => s.url).filter(Boolean),
      ...CLAIMS.flatMap((c) => {
        const s: any = by.get(c);
        return [s?.stance ?? "", s?.confidence ?? ""];
      }),
      `${by.size} of ${CLAIMS.length}`, a.updated, true,
    ];
  }));
}

const siteUrl = () =>
  (process.env.SITE_URL || "https://wemustactnow.onrender.com").replace(/\/$/, "");

function envelope(what: string, generatedAt: string, records: any[]) {
  return JSON.stringify({
    title: `AI & the Economy: ${what}`,
    source: siteUrl(),
    generated_at: generatedAt,
    count: records.length,
    notes:
      "Published records only. Summaries, explainers and researcher bios are AI-written " +
      "(see each record's labels); positions are documented positions with cited evidence. " +
      `Keep source links when reusing, and give position counts with their denominator. ` +
      `Methods: ${siteUrl()}/about/`,
    records,
  }, null, 1);
}

// ------------------------------------------------------------ building

export const refresh = internalAction({
  args: {},
  handler: async (ctx) => {
    const collect = async (fn: any) => {
      const rows: any[] = [];
      let cursor: string | null = null;
      for (;;) {
        const r: any = await ctx.runQuery(fn, { cursor });
        rows.push(...r.rows);
        if (r.done) return rows;
        cursor = r.cursor;
      }
    };
    const papers = await collect(internal.exports.papersPage);
    const people = await collect(internal.exports.peoplePage);
    // dates are free-form ("September 2026"), so newest year first, then by title
    papers.sort((a, b) => (b.year ?? 0) - (a.year ?? 0) || a.title.localeCompare(b.title));
    people.sort((a, b) => a.name.localeCompare(b.name));
    const generatedAt = new Date().toISOString();
    const files: [string, string, string, number][] = [
      ["papers.csv", "text/csv; charset=utf-8", papersCsv(papers), papers.length],
      ["papers.json", "application/json; charset=utf-8",
        envelope("annotated papers", generatedAt, papers), papers.length],
      ["authors.csv", "text/csv; charset=utf-8", authorsCsv(people), people.length],
      ["authors.json", "application/json; charset=utf-8",
        envelope("researcher profiles", generatedAt, people), people.length],
    ];
    for (const [name, contentType, body, rows] of files) {
      const blob = new Blob([body], { type: contentType });
      const storageId = await ctx.storage.store(blob);
      await ctx.runMutation(internal.exports.record, {
        name, contentType, storageId, rows, bytes: blob.size, generatedAt: Date.parse(generatedAt),
      });
    }
    return { papers: papers.length, authors: people.length };
  },
});

export const record = internalMutation({
  args: {
    name: v.string(), contentType: v.string(), storageId: v.id("_storage"),
    rows: v.number(), bytes: v.number(), generatedAt: v.number(),
  },
  handler: async (ctx, args) => {
    const old = await ctx.db.query("exports").withIndex("by_name", (q) => q.eq("name", args.name)).unique();
    if (old) {
      await ctx.db.replace(old._id, args);
      await ctx.storage.delete(old.storageId);
    } else {
      await ctx.db.insert("exports", args);
    }
  },
});

// ------------------------------------------------------------ serving

export const get = internalQuery({
  args: { name: v.string() },
  handler: async (ctx, { name }) =>
    ctx.db.query("exports").withIndex("by_name", (q) => q.eq("name", name)).unique(),
});

// the manifest the site's Download page reads (public: names, sizes, dates)
export const list = query({
  args: {},
  handler: async (ctx) => {
    const base = (process.env.CONVEX_SITE_URL || "").replace(/\/$/, "");
    const rows = await ctx.db.query("exports").collect();
    return rows
      .sort((a, b) => EXPORT_FILES.indexOf(a.name as any) - EXPORT_FILES.indexOf(b.name as any))
      .map((r) => ({
        file: r.name, url: `${base}/export/${r.name}`, records: r.rows, bytes: r.bytes,
        generated_at: new Date(r.generatedAt).toISOString(),
      }));
  },
});
