// Jev evaluation of every collected paper and news item (added 2026-10-20 at
// Bob's request; scoped to the five debate questions the same evening).
//
// convex_sync.py upserts every paper into the private `screenPapers` table
// (POST /sync/screen-papers) and every news item into `screenNews`
// (POST /sync/screen-news). Each new or changed record is handed to Jevex
// (@mbilskilets/jevex), which asks Jev (TypeSafe, through the Convex AI
// Gateway) whether it bears on each debate question and stores the typed
// answers in its own index. `judged` / `judgedNews` copy them onto the
// record's row in the private `decisions` table and append changed verdicts
// to the jev_screens stores the publish gates read.
// Only the title, abstract/summary and venue/outlet leave the deployment.
import { v } from "convex/values";
import { makeFunctionReference } from "convex/server";
import { Jevex, noul, type OnJudged, vOnJudgedArgs } from "@mbilskilets/jevex";
import { components, internal } from "./_generated/api";
import type { DataModel } from "./_generated/dataModel";
import { internalMutation, internalQuery } from "./_generated/server";
import type { MutationCtx } from "./_generated/server";

const jevex = new Jevex<DataModel>(components.jevex);

// Scope = the five debate questions on /debate/ (Bob, 2026-10-20: "if a paper
// or news article isn't related to any of these questions, then it should be
// out of scope"). One noul per question, same keys as the stance claims
// (network/scripts/build_network.py: CLAIMS) and scripts/debate.py.
const DEBATE = {
  productivity: noul(
    "This record bears on the debate question 'Will AI actually boost productivity and growth?': " +
      "it studies, measures, forecasts or argues about AI's or automation's effect on productivity, " +
      "output or economic growth, for workers, firms, sectors or whole economies.",
  ),
  jobs: noul(
    "This record bears on the debate question 'Will AI destroy more jobs than it creates?': " +
      "it studies, measures, forecasts or argues about AI's or automation's effect on employment, " +
      "job loss or creation, tasks, occupations, hiring or labour demand.",
  ),
  inequality: noul(
    "This record bears on the debate question 'Will AI widen inequality?': it studies, measures, " +
      "forecasts or argues about AI's or automation's effect on wages, income or wealth distribution, " +
      "the labour share, or gaps between workers, firms, regions or countries.",
  ),
  regulation: noul(
    "This record bears on the debate question 'Should governments act on AI now?': it is about " +
      "AI regulation, governance or public policy, including policy responses to AI's economic " +
      "effects such as taxation, competition policy, labour-market or education programmes.",
  ),
  pace: noul(
    "This record bears on the debate question 'How fast will the impact arrive?': it studies, " +
      "measures, forecasts or argues about how fast AI is adopted or diffuses, or the timeline " +
      "and scenarios of its economic effects.",
  ),
};
export const QUESTIONS = Object.keys(DEBATE) as (keyof typeof DEBATE)[];

export const paperJudge = jevex.index("screenPapers", {
  state: ({ title, abstract, venue }) => ({ title, abstract: abstract ?? null, venue: venue ?? null }),
  questions: DEBATE,
  // by name: internal.jev.judged would make this module's type refer to itself
  onJudged: makeFunctionReference<"mutation">("jev:judged") as unknown as OnJudged,
});

export const newsJudge = jevex.index("screenNews", {
  state: ({ title, text, outlet }) => ({ title, text: text ?? null, outlet: outlet ?? null }),
  questions: DEBATE,
  onJudged: makeFunctionReference<"mutation">("jev:judgedNews") as unknown as OnJudged,
});

// Jev's in/out verdict: in when at least one debate question scores >= 0.5.
export const RELEVANT_MIN = 0.5;
type Scores = Record<string, number>;
function scoresOf(answers: Record<string, { noul: number }>): Scores {
  return Object.fromEntries(QUESTIONS.map((q) => [q, answers[q]?.noul ?? 0]));
}
export function relevantQuestions(scores: Scores): string[] {
  return QUESTIONS.filter((q) => (scores[q] ?? 0) >= RELEVANT_MIN);
}
export function jevVerdict(scores: Scores): "in" | "out" {
  return relevantQuestions(scores).length ? "in" : "out";
}

// The publish gates (research/scripts/assess.py, news/scripts/assess.py) read
// Jev's verdicts from these stores, latest record per key. Same record shape
// as merge_screens.py, source "jev", scope "debate".
export const JEV_STORE = "research/data/jev_screens.jsonl";
export const JEV_NEWS_STORE = "news/data/jev_screens.jsonl";

function reasonOf(scores: Scores): string {
  const rel = relevantQuestions(scores);
  const fmt = (q: string) => `${q} ${scores[q].toFixed(2)}`;
  if (rel.length) return `Jev: relates to ${rel.map(fmt).join(", ")}.`;
  const top = [...QUESTIONS].sort((a, b) => scores[b] - scores[a])[0];
  return `Jev: none of the five debate questions (highest ${fmt(top)}).`;
}

async function appendVerdict(ctx: MutationCtx, store: string, key: string, scores: Scores) {
  const verdict = jevVerdict(scores);
  const rec = {
    key, verdict, questions: relevantQuestions(scores), reason: reasonOf(scores),
    source: "jev", scope: "debate", screened: new Date().toISOString().slice(0, 10), ai_generated: true,
  };
  const sig = QUESTIONS.map((q) => scores[q].toFixed(3)).join(",");
  await ctx.runMutation(internal.store.appendRows, {
    store, rows: [{ hash: `jev:debate:${key}:${sig}`, json: JSON.stringify(rec) }],
  });
}

// writes Jev's answers onto the record's private decisions row, and a store
// record when its verdict or question list changes
async function recordJudgment(ctx: MutationCtx, kind: "paper" | "article", key: string, scores: Scores) {
  const row = await ctx.db.query("decisions")
    .withIndex("by_kind_key", (q) => q.eq("kind", kind).eq("key", key)).unique();
  const verdict = jevVerdict(scores);
  const questions = relevantQuestions(scores);
  if (!row || row.jevVerdict !== verdict || (row.jevQuestions ?? []).join() !== questions.join()
      || row.jevScope !== "debate") {
    await appendVerdict(ctx, kind === "paper" ? JEV_STORE : JEV_NEWS_STORE, key, scores);
  }
  if (row) {
    await ctx.db.patch(row._id, {
      jevScores: scores, jevQuestions: questions, jevVerdict: verdict, jevScope: "debate",
      jevAt: Date.now(),
    });
  }
}

export const upsertPapers = internalMutation({
  args: { runId: v.string(), records: v.array(v.any()) },
  handler: async (ctx, { runId, records }) => {
    let queued = 0;
    for (const r of records) {
      if (typeof r.key !== "string" || !r.key) throw new Error("screenPapers: missing key");
      const doc = {
        key: r.key,
        title: String(r.title || r.key).slice(0, 500),
        abstract: typeof r.abstract === "string" && r.abstract ? r.abstract.slice(0, 3000) : undefined,
        venue: typeof r.venue === "string" && r.venue ? r.venue.slice(0, 200) : undefined,
        syncRun: runId,
      };
      const existing = await ctx.db.query("screenPapers")
        .withIndex("by_key", (q) => q.eq("key", r.key)).unique();
      const changed = !existing || existing.title !== doc.title
        || existing.abstract !== doc.abstract || existing.venue !== doc.venue;
      let id;
      if (existing) {
        await ctx.db.replace(existing._id, doc);
        id = existing._id;
      } else {
        id = await ctx.db.insert("screenPapers", doc);
      }
      // jevex hashes title/abstract/venue itself, so this is a no-op for unchanged papers
      await paperJudge.judge(ctx, id, { ...doc, _id: id, _creationTime: existing?._creationTime ?? Date.now() });
      if (changed) queued++;
    }
    return { sent: records.length, changed: queued };
  },
});

export const judged = internalMutation({
  args: vOnJudgedArgs,
  handler: async (ctx, { docId, answers }) => {
    const paper = await ctx.db.get(docId as any) as any;
    if (!paper || paper.key === undefined) return;
    await recordJudgment(ctx, "paper", paper.key, scoresOf(answers as any));
  },
});

export const upsertNews = internalMutation({
  args: { runId: v.string(), records: v.array(v.any()) },
  handler: async (ctx, { runId, records }) => {
    let queued = 0;
    for (const r of records) {
      if (typeof r.key !== "string" || !r.key) throw new Error("screenNews: missing key");
      const doc = {
        key: r.key,
        title: String(r.title || r.key).slice(0, 500),
        text: typeof r.text === "string" && r.text ? r.text.slice(0, 2000) : undefined,
        outlet: typeof r.outlet === "string" && r.outlet ? r.outlet.slice(0, 200) : undefined,
        syncRun: runId,
      };
      const existing = await ctx.db.query("screenNews")
        .withIndex("by_key", (q) => q.eq("key", r.key)).unique();
      const changed = !existing || existing.title !== doc.title
        || existing.text !== doc.text || existing.outlet !== doc.outlet;
      let id;
      if (existing) {
        await ctx.db.replace(existing._id, doc);
        id = existing._id;
      } else {
        id = await ctx.db.insert("screenNews", doc);
      }
      await newsJudge.judge(ctx, id, { ...doc, _id: id, _creationTime: existing?._creationTime ?? Date.now() });
      if (changed) queued++;
    }
    return { sent: records.length, changed: queued };
  },
});

export const judgedNews = internalMutation({
  args: vOnJudgedArgs,
  handler: async (ctx, { docId, answers }) => {
    const item = await ctx.db.get(docId as any) as any;
    if (!item || item.key === undefined) return;
    await recordJudgment(ctx, "article", item.key, scoresOf(answers as any));
  },
});

// all Jev answers, for GET /sync/jev (secret) and the Jev-vs-Claude comparison
export const verdicts = internalQuery({
  args: {},
  handler: async (ctx) => {
    const out = [];
    for await (const p of ctx.db.query("screenPapers")) {
      const j = await paperJudge.get(ctx, p._id);
      const answers = j && "answers" in j ? j.answers : undefined;
      const scores = answers ? scoresOf(answers as any) : undefined;
      out.push({ kind: "paper", key: p.key, state: j?.state ?? "missing", scores,
                 verdict: scores ? jevVerdict(scores) : undefined });
    }
    for await (const n of ctx.db.query("screenNews")) {
      const j = await newsJudge.get(ctx, n._id);
      const answers = j && "answers" in j ? j.answers : undefined;
      const scores = answers ? scoresOf(answers as any) : undefined;
      out.push({ kind: "article", key: n.key, state: j?.state ?? "missing", scores,
                 verdict: scores ? jevVerdict(scores) : undefined });
    }
    return out;
  },
});
