// The research map on each question page (added 2026-11-22 at Bob's request:
// "publish the umap charts to help navigation").
//
// For each debate question, the published papers on it are laid out in two
// dimensions with UMAP on their Ask embeddings (askEmbeddings, title + summary +
// abstract), and grouped with k-means on that layout, so papers that use
// similar words sit close together. Both are seeded, so the same papers give the
// same map. The result is the derived document "research/data/paper_map.json"
// (rewritten on every run, after the embeddings refresh that follows each sync);
// research/scripts/paper_map.py names the groups through the pending/merge
// pattern and site/research_map.py draws them. The map shows topics, not
// positions: in the 2026-11-22 check the groups matched the hand-coded
// arguments poorly (adjusted Rand ~0.2), which is why arguments are coded.
import { v } from "convex/values";
import { UMAP } from "umap-js";
import { internal } from "./_generated/api";
import { internalAction, internalQuery } from "./_generated/server";

export const MAP_DOC = "research/data/paper_map.json";
const QUESTIONS = {
  productivity: "qProductivity", jobs: "qJobs", inequality: "qInequality",
  regulation: "qRegulation", pace: "qPace",
} as const;
type Question = keyof typeof QUESTIONS;
const SEED = 20261122;

function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const normalize = (x: number[]) => {
  const n = Math.sqrt(x.reduce((s, y) => s + y * y, 0)) || 1;
  return x.map((y) => y / n);
};
const d2 = (a: number[], b: number[]) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2;

/** k-means++ on 2-D points, seeded; best of 8 starts by within-group spread. */
export function kmeans(pts: number[][], k: number, seed = SEED): number[] {
  const rnd = mulberry32(seed);
  let best: { labels: number[]; cost: number } | null = null;
  for (let start = 0; start < 8; start++) {
    const centers: number[][] = [pts[Math.floor(rnd() * pts.length)]];
    while (centers.length < k) {
      const dist = pts.map((p) => Math.min(...centers.map((c) => d2(p, c))));
      let r = rnd() * dist.reduce((s, x) => s + x, 0);
      let i = 0;
      while (i < pts.length - 1 && (r -= dist[i]) > 0) i++;
      centers.push(pts[i]);
    }
    let labels = new Array(pts.length).fill(0);
    for (let it = 0; it < 100; it++) {
      const next = pts.map((p) => {
        let bi = 0;
        for (let c = 1; c < k; c++) if (d2(p, centers[c]) < d2(p, centers[bi])) bi = c;
        return bi;
      });
      const moved = next.some((l, i) => l !== labels[i]);
      labels = next;
      for (let c = 0; c < k; c++) {
        const m = pts.filter((_, i) => labels[i] === c);
        if (m.length) centers[c] = [m.reduce((s, p) => s + p[0], 0) / m.length, m.reduce((s, p) => s + p[1], 0) / m.length];
      }
      if (!moved) break;
    }
    const cost = pts.reduce((s, p, i) => s + d2(p, centers[labels[i]]), 0);
    if (!best || cost < best.cost) best = { labels, cost };
  }
  // number groups by size, largest first, so ids read naturally
  const sizes = new Map<number, number>();
  for (const l of best!.labels) sizes.set(l, (sizes.get(l) ?? 0) + 1);
  const order = [...sizes.keys()].sort((a, b) => sizes.get(b)! - sizes.get(a)! || a - b);
  return best!.labels.map((l) => order.indexOf(l));
}

/** How many groups: about one per 35 papers, between 3 and 6 (few enough to read). */
export const groupCount = (n: number) => Math.max(3, Math.min(6, Math.round(n / 35)));

export function layout(keys: string[], vectors: number[][]) {
  const n = keys.length;
  if (n < 12) return [];
  const umap = new UMAP({
    nComponents: 2, nNeighbors: Math.min(15, n - 1), minDist: 0.1, nEpochs: 400, random: mulberry32(SEED),
  });
  const xy = umap.fit(vectors.map(normalize));
  // scale to 0..1000 so the document stays small and the site needs no maths
  const xs = xy.map((p) => p[0]), ys = xy.map((p) => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const pts = xy.map((p) => [Math.round(((p[0] - x0) / (x1 - x0 || 1)) * 1000), Math.round(((p[1] - y0) / (y1 - y0 || 1)) * 1000)]);
  const groups = kmeans(pts, groupCount(n));
  return keys.map((key, i) => ({ key, x: pts[i][0], y: pts[i][1], group: groups[i] }));
}

/** One page of a question's published papers with their embeddings. */
export const mapInputs = internalQuery({
  args: { question: v.string(), cursor: v.union(v.string(), v.null()) },
  handler: async (ctx, { question, cursor }) => {
    const flag = QUESTIONS[question as Question];
    const page = await ctx.db.query("papers").paginate({ cursor, numItems: 200 });
    const rows: { key: string; embedding: number[] }[] = [];
    for (const d of page.page as any[]) {
      if (!d.published || !d[flag]) continue;
      const e = await ctx.db.query("askEmbeddings")
        .withIndex("by_kind_key", (q) => q.eq("kind", "paper").eq("key", d.key)).unique();
      if (e) rows.push({ key: d.key, embedding: e.embedding });
    }
    return { rows, cursor: page.continueCursor, done: page.isDone };
  },
});

/** Rebuild every question's map; scheduled after each embedding run. */
export const build = internalAction({
  args: {},
  handler: async (ctx): Promise<Record<string, number>> => {
    const maps: Record<string, unknown[]> = {};
    const counts: Record<string, number> = {};
    for (const q of Object.keys(QUESTIONS) as Question[]) {
      const rows: { key: string; embedding: number[] }[] = [];
      let cursor: string | null = null;
      for (let i = 0; i < 100; i++) {
        const res: { rows: typeof rows; cursor: string; done: boolean } =
          await ctx.runQuery(internal.paperMap.mapInputs, { question: q, cursor });
        rows.push(...res.rows);
        if (res.done) break;
        cursor = res.cursor;
      }
      rows.sort((a, b) => (a.key < b.key ? -1 : 1));
      maps[q] = layout(rows.map((r) => r.key), rows.map((r) => r.embedding));
      counts[q] = maps[q].length;
    }
    const text = JSON.stringify({
      built: new Date().toISOString().slice(0, 10), method: "umap-js + k-means on Ask embeddings",
      seed: SEED, questions: maps,
    });
    await ctx.runMutation(internal.store.putDoc, { name: MAP_DOC, part: 0, chunks: [text], last: true });
    return counts;
  },
});
