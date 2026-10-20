// Jev evidence-coding trial (2026-10-20, Bob's request: "how jevex could
// enhance or complement the coding of /debate/productivity/#evidence").
//
// Run on the dev deployment only. scripts/jev_trial.py loads two sets:
//   trialStudies  the living paper's coded evidence table (strand hidden) and
//                 published papers not in it, coded for strand and direction;
//   trialStances  each coded productivity stance's cited evidence (rationale
//                 and stance hidden), coded for the position it documents.
// Jev's answers stay in the jevex index; `results` returns them for the
// comparison. Nothing here feeds the site or the publish gate.
import { v } from "convex/values";
import { choice, Jevex, noul } from "@mbilskilets/jevex";
import { components } from "./_generated/api";
import type { DataModel } from "./_generated/dataModel";
import { internalMutation, internalQuery } from "./_generated/server";

const jevex = new Jevex<DataModel>(components.jevex);

export const studyJudge = jevex.index("trialStudies", {
  state: ({ text }) => ({ study: text }),
  questions: {
    strand: choice("Which kind of evidence on AI and productivity is this study?", {
      micro_experimental: "a randomised or controlled experiment measuring AI's effect on tasks, workers or firms",
      micro_observational: "observational data on AI use or exposure among workers, firms, products or sectors " +
        "(adoption data, panels, difference-in-differences, case studies)",
      macro_projection: "a projection, forecast or exposure-based estimate of AI's economy-wide productivity, " +
        "growth or labour-market effects",
      macro_observational: "measured economy-wide outcomes from national accounts or aggregate statistics",
      theory_foundational: "a theoretical or conceptual model or framework without new measured estimates",
      review: "a review or synthesis of other studies",
    }),
    direction: choice("What does this study's reported result say about whether AI raises productivity?", {
      gain: "reports a clear productivity, output or growth gain from AI",
      conditional: "reports gains only for some tasks, workers or settings, or gains alongside losses",
      small_or_none: "reports no gain, a loss, or effects too small to matter",
      no_estimate: "reports no productivity, output or growth estimate",
    }),
    empirical: noul("This study reports new measured or modelled estimates of AI's effect on " +
      "productivity, output or economic growth."),
  },
});

export const stanceJudge = jevex.index("trialStances", {
  state: ({ claim, evidence }) => ({ claim, evidence }),
  questions: {
    stance: choice("Based only on this evidence, what position on the claim does its author document?", {
      agree: "clearly argues or finds that the claim is true",
      lean_agree: "mostly supports the claim, with caveats",
      mixed: "finds or argues that it depends: gains in some places, limits or losses in others",
      lean_disagree: "mostly doubts the claim, expecting smaller or slower effects",
      disagree: "clearly argues or finds that the claim is false or overstated",
      unknown: "the evidence does not show the author's position on this claim",
    }),
    documented: noul("The evidence documents the author's own position on the claim, " +
      "not just a topic near it."),
  },
});

export const load = internalMutation({
  args: {
    studies: v.array(v.object({ ref: v.string(), set: v.string(), text: v.string() })),
    stances: v.array(v.object({ ref: v.string(), claim: v.string(), evidence: v.string() })),
  },
  handler: async (ctx, { studies, stances }) => {
    for (const s of studies) {
      const old = await ctx.db.query("trialStudies").withIndex("by_ref", (q) => q.eq("ref", s.ref)).unique();
      const id = old ? (await ctx.db.replace(old._id, s), old._id) : await ctx.db.insert("trialStudies", s);
      await studyJudge.judge(ctx, id, (await ctx.db.get(id))!);
    }
    for (const s of stances) {
      const old = await ctx.db.query("trialStances").withIndex("by_ref", (q) => q.eq("ref", s.ref)).unique();
      const id = old ? (await ctx.db.replace(old._id, s), old._id) : await ctx.db.insert("trialStances", s);
      await stanceJudge.judge(ctx, id, (await ctx.db.get(id))!);
    }
    return { studies: studies.length, stances: stances.length };
  },
});

export const results = internalQuery({
  args: {},
  handler: async (ctx) => {
    const studies = [];
    for await (const d of ctx.db.query("trialStudies")) {
      const j = await studyJudge.get(ctx, d._id);
      studies.push({ ref: d.ref, set: d.set, state: j?.state ?? "missing",
        answers: j && "answers" in j ? j.answers : undefined, error: j && "error" in j ? j.error : undefined });
    }
    const stances = [];
    for await (const d of ctx.db.query("trialStances")) {
      const j = await stanceJudge.get(ctx, d._id);
      stances.push({ ref: d.ref, state: j?.state ?? "missing",
        answers: j && "answers" in j ? j.answers : undefined, error: j && "error" in j ? j.error : undefined });
    }
    return { studies, stances };
  },
});
