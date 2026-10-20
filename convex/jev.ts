// Jev evaluation of every collected paper (added 2026-10-20 at Bob's request).
//
// convex_sync.py upserts every paper into the private `screenPapers` table via
// POST /sync/screen-papers. Each new or changed paper is handed to Jevex
// (@mbilskilets/jevex), which asks Jev (TypeSafe, through the Convex AI
// Gateway) the same in/out question the daily screen uses and stores the typed
// answers in its own index. `judged` copies them onto the paper's row in the
// private `decisions` table; GET /sync/jev returns them to the pipeline.
// Only the title, abstract and venue leave the deployment.
import { v } from "convex/values";
import { makeFunctionReference } from "convex/server";
import { choice, Jevex, noul, type OnJudged, vOnJudgedArgs } from "@mbilskilets/jevex";
import { components, internal } from "./_generated/api";
import type { DataModel } from "./_generated/dataModel";
import { internalMutation, internalQuery } from "./_generated/server";
import type { MutationCtx } from "./_generated/server";

const jevex = new Jevex<DataModel>(components.jevex);

export const paperJudge = jevex.index("screenPapers", {
  state: ({ title, abstract, venue }) => ({ title, abstract: abstract ?? null, venue: venue ?? null }),
  questions: {
    inScope: noul(
      "This record is a study or report about AI or automation AND its economic effects: " +
        "on work, jobs or wages, firms or productivity, markets, growth, inequality, or " +
        "economic policy and regulation of AI.",
    ),
    kind: choice("What kind of record is this?", {
      economic_study: "studies the economic effects of AI or automation",
      ai_method: "an AI or computer-science method, benchmark or system, with no economic outcome",
      ai_as_tool: "uses AI as a research or business tool, without studying its economic effects",
      social_effects: "about social, educational, political or safety effects of AI, not economic ones",
      non_ai: "not about AI or automation",
      not_a_paper: "an editorial, peer-review report, chapter, conference notice or announcement",
    }),
  },
  // by name: internal.jev.judged would make this module's type refer to itself
  onJudged: makeFunctionReference<"mutation">("jev:judged") as unknown as OnJudged,
});

// Jev's in/out verdict: in scope with probability >= 0.5 AND classed as an
// economic study. On the 313 papers Claude screened first, this agrees on 270
// (86%); inScope alone agreed on 268 but let editorials and review reports in.
export const IN_SCOPE_MIN = 0.5;
export function jevVerdict(inScope: number, kind: string): "in" | "out" {
  return inScope >= IN_SCOPE_MIN && kind === "economic_study" ? "in" : "out";
}

// The publish gate (research/scripts/assess.py) reads Jev's verdicts from the
// "research/data/jev_screens.jsonl" store, latest record per key, and publishes
// a paper only when both this verdict and the Claude screen say "in" (Bob,
// 2026-10-20). Same record shape as merge_screens.py, source "jev".
export const JEV_STORE = "research/data/jev_screens.jsonl";
const KIND_REASON: Record<string, string> = {
  economic_study: "Jev: studies the economic effects of AI or automation.",
  ai_method: "Jev: AI or computer-science method with no economic outcome.",
  ai_as_tool: "Jev: uses AI as a tool; does not study its economic effects.",
  social_effects: "Jev: about social, educational, political or safety effects, not economic ones.",
  non_ai: "Jev: not about AI or automation.",
  not_a_paper: "Jev: not a research paper (editorial, report, chapter or announcement).",
};

async function appendVerdict(ctx: MutationCtx, key: string, inScope: number, kind: string) {
  const verdict = jevVerdict(inScope, kind);
  if (verdict !== "in" && verdict !== "out") throw new Error("jev: bad verdict");
  const rec = {
    key, verdict, reason: `${KIND_REASON[kind] ?? `Jev: ${kind}.`} In scope ${inScope.toFixed(2)}.`,
    source: "jev", screened: new Date().toISOString().slice(0, 10), ai_generated: true,
  };
  const json = JSON.stringify(rec);
  await ctx.runMutation(internal.store.appendRows, {
    store: JEV_STORE, rows: [{ hash: `jev:${key}:${verdict}:${kind}:${inScope.toFixed(3)}`, json }],
  });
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
    const a = paperJudge.answers(answers);
    const row = await ctx.db.query("decisions")
      .withIndex("by_kind_key", (q) => q.eq("kind", "paper").eq("key", paper.key)).unique();
    const verdict = jevVerdict(a.inScope.noul, a.kind.choice);
    // a new row in the store only when Jev's call for this paper changes
    if (!row || row.jevVerdict !== verdict || row.jevKind !== a.kind.choice) {
      await appendVerdict(ctx, paper.key, a.inScope.noul, a.kind.choice);
    }
    if (row) {
      await ctx.db.patch(row._id, {
        jevInScope: a.inScope.noul, jevKind: a.kind.choice,
        jevVerdict: jevVerdict(a.inScope.noul, a.kind.choice), jevAt: Date.now(),
      });
    }
  },
});

// one-off: write every current Jev answer into the store (first run, 2026-10-20)
export const backfillStore = internalMutation({
  args: {},
  handler: async (ctx) => {
    let n = 0;
    for await (const p of ctx.db.query("screenPapers")) {
      const j = await paperJudge.get(ctx, p._id);
      if (j && "answers" in j && j.answers) {
        await appendVerdict(ctx, p.key, j.answers.inScope.noul, j.answers.kind.choice);
        n++;
      }
    }
    return n;
  },
});

// all Jev answers, for GET /sync/jev (secret) and convex_sync.py
export const verdicts = internalQuery({
  args: {},
  handler: async (ctx) => {
    const out = [];
    for await (const p of ctx.db.query("screenPapers")) {
      const j = await paperJudge.get(ctx, p._id);
      const answers = j && "answers" in j ? j.answers : undefined;
      out.push({
        key: p.key,
        state: j?.state ?? "missing",
        inScope: answers?.inScope.noul,
        kind: answers?.kind.choice,
        kindConfidence: answers?.kind.confidence,
        verdict: answers ? jevVerdict(answers.inScope.noul, answers.kind.choice) : undefined,
      });
    }
    return out;
  },
});
