// Ingest side of the mirror. Only reachable through POST /sync/* in http.ts,
// which checks the SYNC_SECRET bearer token; these functions are internal.
import { v } from "convex/values";
import { internalMutation } from "./_generated/server";
import { QUESTION_FLAGS } from "./schema";

const TABLES = ["papers", "articles", "people", "claims", "pages", "indicators", "pageDocs"] as const;
type Table = (typeof TABLES)[number];
export const vTable = v.union(...TABLES.map((t) => v.literal(t)));

// the field each table is keyed on, and the extra indexed fields it carries
const KEY: Record<Table, string> = {
  papers: "key",
  articles: "key",
  people: "personId",
  claims: "claim",
  pages: "name",
  indicators: "key",
  pageDocs: "key",
};
const INDEX_NAME: Record<Table, string> = {
  papers: "by_key",
  articles: "by_key",
  people: "by_personId",
  claims: "by_claim",
  pages: "by_name",
  indicators: "by_key",
  pageDocs: "by_key",
};
const FIELDS: Record<Table, Record<string, "string" | "number" | "optString" | "optNumber">> = {
  papers: { key: "string", slug: "string", title: "string", year: "optNumber", theme: "optString" },
  articles: {
    key: "string", title: "string", kind: "string",
    topic: "optString", region: "optString", date: "optString",
  },
  people: { personId: "string", name: "string" },
  claims: { claim: "string", title: "string" },
  pages: { name: "string" },
  indicators: { key: "string", kind: "string", geo: "string", title: "string" },
  pageDocs: { key: "string", path: "string", title: "string" },
};

function clean(table: Table, rec: any) {
  const out: Record<string, unknown> = {};
  for (const [field, kind] of Object.entries(FIELDS[table])) {
    const value = rec[field];
    if (value === undefined || value === null || value === "") {
      if (kind === "string" || kind === "number") {
        throw new Error(`${table}: record missing ${field}`);
      }
      continue;
    }
    const want = kind.endsWith("umber") ? "number" : "string";
    if (typeof value !== want) throw new Error(`${table}.${field} must be a ${want}`);
    out[field] = value;
  }
  if (typeof rec.searchText !== "string") throw new Error(`${table}: missing searchText`);
  if (rec.data === undefined) throw new Error(`${table}: missing data`);
  // belt and braces: the sync script never sends scores, and this refuses them
  if (JSON.stringify(rec.data).match(/"(score|validity|usefulness|decision|tier)"\s*:/)) {
    throw new Error(`${table}: record ${rec[KEY[table]]} carries an internal score field`);
  }
  out.searchText = rec.searchText.slice(0, 30000);
  out.data = rec.data;
  if (table === "papers" || table === "articles") {
    const qs: unknown[] = Array.isArray(rec.data?.questions) ? rec.data.questions : [];
    for (const [q, flag] of Object.entries(QUESTION_FLAGS)) if (qs.includes(q)) out[flag] = true;
  }
  return out;
}

// the indexed fields besides searchText and data (title, year, question flags…),
// patched along with an unchanged row in case only they moved
function flagsOf(table: Table, doc: Record<string, unknown>) {
  const { searchText: _s, data: _d, published: _p, syncRun: _r, ...rest } = doc;
  void table;
  return rest;
}

export const startRun = internalMutation({
  args: { runId: v.string(), commit: v.optional(v.string()) },
  handler: async (ctx, { runId, commit }) => {
    const existing = await ctx.db
      .query("syncRuns").withIndex("by_runId", (q) => q.eq("runId", runId)).unique();
    if (!existing) await ctx.db.insert("syncRuns", { runId, commit, startedAt: Date.now() });
  },
});

// The item's links for /api/lookup (convex/lookup.ts), replaced on every sync.
async function setLinks(ctx: any, table: "papers" | "articles", key: string, links: unknown[]) {
  const want = new Set(links.filter((l): l is string => typeof l === "string" && l.length > 2 && l.length < 600)
    .slice(0, 12));
  const have = await ctx.db.query("itemLinks")
    .withIndex("by_table_key", (q: any) => q.eq("table", table).eq("key", key)).collect();
  for (const row of have) {
    if (want.has(row.link)) want.delete(row.link);
    else await ctx.db.delete(row._id);
  }
  for (const link of want) await ctx.db.insert("itemLinks", { link, table, key });
}

export const upsert = internalMutation({
  args: { table: vTable, runId: v.string(), records: v.array(v.any()) },
  handler: async (ctx, { table, runId, records }) => {
    let inserted = 0;
    let updated = 0;
    for (const rec of records) {
      const doc: Record<string, unknown> = { ...clean(table, rec), published: true, syncRun: runId };
      const key = doc[KEY[table]] as string;
      const existing = await (ctx.db.query(table) as any)
        .withIndex(INDEX_NAME[table], (q: any) => q.eq(KEY[table], key))
        .unique();
      if (existing && existing.searchText === doc.searchText &&
          JSON.stringify(existing.data) === JSON.stringify(doc.data)) {
        // unchanged: only mark it as sent in this run (keeps big tables cheap to sync)
        await ctx.db.patch(existing._id, { published: true, syncRun: runId, ...flagsOf(table, doc) });
      } else if (existing) {
        await ctx.db.replace(existing._id, doc as any);
        updated++;
      } else {
        await ctx.db.insert(table, doc as any);
        inserted++;
      }
      if ((table === "papers" || table === "articles") && Array.isArray(rec.links)) {
        await setLinks(ctx, table, key, rec.links);
      }
    }
    return { inserted, updated };
  },
});

// Records not sent in this run left the publish set: keep them, unpublish them.
export const finishTable = internalMutation({
  args: { table: vTable, runId: v.string() },
  handler: async (ctx, { table, runId }) => {
    let unpublished = 0;
    for await (const doc of ctx.db.query(table)) {
      if (doc.syncRun !== runId && doc.published) {
        await ctx.db.patch(doc._id, { published: false });
        unpublished++;
      }
    }
    return { unpublished };
  },
});

export const finishRun = internalMutation({
  args: { runId: v.string(), counts: v.any() },
  handler: async (ctx, { runId, counts }) => {
    const run = await ctx.db
      .query("syncRuns").withIndex("by_runId", (q) => q.eq("runId", runId)).unique();
    if (run) await ctx.db.patch(run._id, { finishedAt: Date.now(), counts });
  },
});

// Curation decisions: upsert the latest call per (kind, key) and append a
// decisionLog row whenever it changes, so every in/out decision is on record.
const DECISION_FIELDS = ["published", "decision", "modelDecision", "screen", "reason"] as const;
const optStr = (x: unknown) => (typeof x === "string" && x ? x : undefined);

export const recordDecisions = internalMutation({
  args: { runId: v.string(), records: v.array(v.any()) },
  handler: async (ctx, { runId, records }) => {
    let changed = 0;
    const now = Date.now();
    for (const rec of records) {
      if (rec.kind !== "paper" && rec.kind !== "article") throw new Error("decision: bad kind");
      if (typeof rec.key !== "string" || !rec.key) throw new Error("decision: missing key");
      if (typeof rec.decision !== "string" || typeof rec.published !== "boolean") {
        throw new Error(`decision ${rec.key}: needs decision and published`);
      }
      if (JSON.stringify(rec).match(/"(score|validity|usefulness|tier|criteria)"\s*:/)) {
        throw new Error(`decision ${rec.key}: carries a score field`);
      }
      const fields = {
        published: rec.published as boolean,
        decision: rec.decision as string,
        modelDecision: optStr(rec.modelDecision),
        screen: optStr(rec.screen),
        reason: optStr(rec.reason)?.slice(0, 500),
      };
      const screenQuestions = Array.isArray(rec.questions)
        ? rec.questions.filter((q: unknown) => typeof q === "string").slice(0, 5) : undefined;
      const existing = await ctx.db.query("decisions")
        .withIndex("by_kind_key", (q) => q.eq("kind", rec.kind).eq("key", rec.key)).unique();
      const differs = !existing || DECISION_FIELDS.some((f) => (existing as any)[f] !== fields[f]);
      const doc = {
        kind: rec.kind, key: rec.key, title: String(rec.title || rec.key).slice(0, 500),
        ...fields, basis: optStr(rec.basis), screenQuestions,
        decidedAt: differs ? now : existing!.decidedAt, syncRun: runId,
        // Jev's answers are written by convex/jev.ts; keep them across syncs
        jevInScope: existing?.jevInScope, jevKind: existing?.jevKind,
        jevScores: existing?.jevScores, jevQuestions: existing?.jevQuestions,
        jevScope: existing?.jevScope, jevVerdict: existing?.jevVerdict, jevAt: existing?.jevAt,
      };
      if (existing) await ctx.db.replace(existing._id, doc);
      else await ctx.db.insert("decisions", doc);
      if (differs) {
        await ctx.db.insert("decisionLog", { kind: rec.kind, key: rec.key, ...fields, at: now, syncRun: runId });
        changed++;
      }
    }
    return { recorded: records.length, changed };
  },
});
