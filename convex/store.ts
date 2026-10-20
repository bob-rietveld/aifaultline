// The pipeline stores: the source of truth for every record the Python
// pipelines collect, enrich and decide (since 2026-10-20; before that they were
// JSONL/CSV/markdown files in git). scripts/store.py is the only client: it
// calls these internal functions over the Convex HTTP API with the deploy key,
// so none of this is reachable from a public route, query, export or MCP tool.
// Rows carry decision-model scores; keep it that way.
//
// A JSONL store is an ordered list of rows (one JSON record per row, `pos` is
// its line number). A rewrite is sent as a diff against the rows' hashes
// (delete / move / insert), so a daily run that changes ten papers writes ten
// rows, not a thousand. Other files (graph.json, CSVs, digests) are documents:
// one text split into chunks.
import { v } from "convex/values";
import { internalAction, internalMutation, internalQuery } from "./_generated/server";
import type { MutationCtx } from "./_generated/server";

async function touch(ctx: MutationCtx, store: string, kind: "rows" | "doc", delta: number | null, count?: number) {
  const meta = await ctx.db
    .query("storeMeta").withIndex("by_store", (q) => q.eq("store", store)).unique();
  const next = count ?? Math.max(0, (meta?.count ?? 0) + (delta ?? 0));
  if (meta) await ctx.db.patch(meta._id, { kind, count: next, updatedAt: Date.now() });
  else await ctx.db.insert("storeMeta", { store, kind, count: next, updatedAt: Date.now() });
}

// one page of a store's rows in order; `withJson: false` returns only the
// position and hash of each row (what a rewrite needs to compute its diff)
export const rowsPage = internalQuery({
  args: {
    store: v.string(),
    withJson: v.boolean(),
    paginationOpts: v.object({ numItems: v.number(), cursor: v.union(v.string(), v.null()) }),
  },
  handler: async (ctx, { store, withJson, paginationOpts }) => {
    const res = await ctx.db
      .query("storeRows")
      .withIndex("by_store_pos", (q) => q.eq("store", store))
      .paginate(paginationOpts);
    return {
      isDone: res.isDone,
      continueCursor: res.continueCursor,
      page: res.page.map((r) =>
        withJson ? { pos: r.pos, json: r.json } : { id: r._id, pos: r.pos, hash: r.hash }),
    };
  },
});

// apply one batch of a diff: deletes and moves by row id, inserts by position
export const applyRows = internalMutation({
  args: {
    store: v.string(),
    deletes: v.array(v.id("storeRows")),
    moves: v.array(v.object({ id: v.id("storeRows"), pos: v.number() })),
    inserts: v.array(v.object({ pos: v.number(), hash: v.string(), json: v.string() })),
    // the store's row count after the whole diff (sent with the last batch)
    count: v.optional(v.number()),
  },
  handler: async (ctx, { store, deletes, moves, inserts, count }) => {
    for (const id of deletes) {
      const row = await ctx.db.get(id);
      if (row && row.store === store) await ctx.db.delete(id);
    }
    for (const { id, pos } of moves) {
      const row = await ctx.db.get(id);
      if (!row || row.store !== store) throw new Error(`${store}: row ${id} is gone; rerun the write`);
      await ctx.db.patch(id, { pos });
    }
    for (const row of inserts) await ctx.db.insert("storeRows", { store, ...row });
    if (count !== undefined) await touch(ctx, store, "rows", null, count);
  },
});

// append rows after the store's last row; also callable from other Convex
// functions (e.g. a judge writing into "research/data/paper_screens.jsonl")
export const appendRows = internalMutation({
  args: { store: v.string(), rows: v.array(v.object({ hash: v.string(), json: v.string() })) },
  handler: async (ctx, { store, rows }) => {
    const last = await ctx.db
      .query("storeRows")
      .withIndex("by_store_pos", (q) => q.eq("store", store))
      .order("desc")
      .first();
    let pos = last ? last.pos + 1 : 0;
    for (const row of rows) await ctx.db.insert("storeRows", { store, pos: pos++, ...row });
    await touch(ctx, store, "rows", rows.length);
    return pos;
  },
});

export const getDoc = internalQuery({
  args: { name: v.string() },
  handler: async (ctx, { name }) => {
    const chunks = await ctx.db
      .query("storeDocs").withIndex("by_name_chunk", (q) => q.eq("name", name)).collect();
    if (!chunks.length) return null;
    return chunks.map((c) => c.text).join("");
  },
});

// replace a document; a large one is sent in several calls (part 0 clears it)
export const putDoc = internalMutation({
  args: { name: v.string(), part: v.number(), chunks: v.array(v.string()), last: v.boolean() },
  handler: async (ctx, { name, part, chunks, last }) => {
    if (part === 0) {
      const old = await ctx.db
        .query("storeDocs").withIndex("by_name_chunk", (q) => q.eq("name", name)).collect();
      for (const c of old) await ctx.db.delete(c._id);
    }
    const base = part * 1000;
    for (let i = 0; i < chunks.length; i++) {
      await ctx.db.insert("storeDocs", { name, chunk: base + i, text: chunks[i] });
    }
    if (last) await touch(ctx, name, "doc", null, 1);
  },
});

export const deleteDoc = internalMutation({
  args: { name: v.string() },
  handler: async (ctx, { name }) => {
    const old = await ctx.db
      .query("storeDocs").withIndex("by_name_chunk", (q) => q.eq("name", name)).collect();
    for (const c of old) await ctx.db.delete(c._id);
    const meta = await ctx.db
      .query("storeMeta").withIndex("by_store", (q) => q.eq("store", name)).unique();
    if (meta) await ctx.db.delete(meta._id);
  },
});

// every store and document whose name starts with `prefix`
export const list = internalQuery({
  args: { prefix: v.string() },
  handler: async (ctx, { prefix }) => {
    const rows = await ctx.db
      .query("storeMeta")
      .withIndex("by_store", (q) => q.gte("store", prefix).lt("store", prefix + "￿"))
      .collect();
    return rows.map((r) => ({ name: r.store, kind: r.kind, count: r.count, updatedAt: r.updatedAt }));
  },
});

// Rebuild the public site from the stores. The daily run no longer pushes data
// to git, so nothing else would redeploy Render: `python3 scripts/store.py
// rebuild` calls this at the end of every run. Needs RENDER_DEPLOY_HOOK_URL
// (or RENDER_DEPLOY_HOOK; Render dashboard: the static site's Settings,
// Deploy Hook) on the deployment.
export const rebuildSite = internalAction({
  args: {},
  handler: async () => {
    const hook = process.env.RENDER_DEPLOY_HOOK_URL || process.env.RENDER_DEPLOY_HOOK;
    if (!hook) return { ok: false, reason: "RENDER_DEPLOY_HOOK_URL is not set on this deployment" };
    const res = await fetch(hook, { method: "POST" });
    return { ok: res.ok, status: res.status };
  },
});
