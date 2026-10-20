// Jev as a second reader on the debate coding (added 2026-10-20 at Bob's
// request, after the trial in /mnt/project-files/jev/debate-evidence-coding-trial.md).
//
// Three private tables, each fed by scripts/convex_sync.py on every sync and
// judged by Jevex (the same Convex AI Gateway as convex/jev.ts):
//
//   stancePapers    every collected paper: what its finding says about each of
//                   the five debate claims. Jev's answers go to the
//                   "research/data/paper_stances.jsonl" store (one record per
//                   paper whenever its coding changes, latest wins).
//   stanceChecks    every coded researcher stance with its cited evidence:
//                   does that evidence document the position? Answers go to
//                   "network/data/jev_stance_checks.jsonl"; build_network.py
//                   --pending-stances lists weakly documented ones for recheck.
//   evidenceStudies the living paper's evidence table, strand hidden: which
//                   kind of study is it? Answers go to
//                   "research/data/jev_evidence_checks.jsonl" for review.
//
// Jev never overwrites a Claude-written record and nothing here reaches the
// site directly. In the trial Jev agreed with the strand coding on 54/69 and
// was weak at coding researcher stances itself (8/26), so it checks them
// instead of coding them.
import { v } from "convex/values";
import { makeFunctionReference } from "convex/server";
import { choice, Jevex, noul, type OnJudged, vOnJudgedArgs } from "@mbilskilets/jevex";
import { components, internal } from "./_generated/api";
import type { DataModel } from "./_generated/dataModel";
import { internalMutation, internalQuery } from "./_generated/server";
import type { MutationCtx } from "./_generated/server";

const jevex = new Jevex<DataModel>(components.jevex);

// network/scripts/build_network.py: CLAIMS (frozen)
export const CLAIMS = {
  productivity: "AI will substantially boost productivity and economic growth",
  jobs: "AI will displace more jobs than it creates",
  inequality: "AI is likely to increase inequality unless policy intervenes",
  regulation: "Governments need to act on AI regulation now",
  pace: "Transformative economic effects of AI will arrive fast (within ~a decade)",
} as const;
type Claim = keyof typeof CLAIMS;
const CLAIM_KEYS = Object.keys(CLAIMS) as Claim[];

export const PAPER_STANCES_STORE = "research/data/paper_stances.jsonl";
export const STANCE_CHECKS_STORE = "network/data/jev_stance_checks.jsonl";
export const EVIDENCE_CHECKS_STORE = "research/data/jev_evidence_checks.jsonl";

const today = () => new Date().toISOString().slice(0, 10);
const r2 = (x: number) => Math.round(x * 100) / 100;

async function append(ctx: MutationCtx, store: string, hash: string, rec: Record<string, unknown>) {
  await ctx.runMutation(internal.store.appendRows, { store, rows: [{ hash, json: JSON.stringify(rec) }] });
}

// ---- paper stances on the five claims

const paperClaim = (claim: Claim) =>
  choice(`What does this paper's finding or argument say about the claim "${CLAIMS[claim]}"?`, {
    supports: "its findings or argument support the claim",
    mixed: "it partly supports the claim: the answer depends on tasks, sectors, policy or time",
    contradicts: "its findings or argument go against the claim",
    not_addressed: "it does not address this claim",
  });

export const paperStanceJudge = jevex.index("stancePapers", {
  state: ({ title, abstract, venue }) => ({ title, abstract: abstract ?? null, venue: venue ?? null }),
  questions: {
    productivity: paperClaim("productivity"),
    jobs: paperClaim("jobs"),
    inequality: paperClaim("inequality"),
    regulation: paperClaim("regulation"),
    pace: paperClaim("pace"),
  },
  onJudged: makeFunctionReference<"mutation">("jevCoding:paperStanceJudged") as unknown as OnJudged,
});

export const upsertStancePapers = internalMutation({
  args: { records: v.array(v.any()) },
  handler: async (ctx, { records }) => {
    let changed = 0;
    for (const r of records) {
      if (typeof r.key !== "string" || !r.key) throw new Error("stancePapers: missing key");
      const doc = {
        key: r.key,
        title: String(r.title || r.key).slice(0, 500),
        abstract: typeof r.abstract === "string" && r.abstract ? r.abstract.slice(0, 3000) : undefined,
        venue: typeof r.venue === "string" && r.venue ? r.venue.slice(0, 200) : undefined,
      };
      const old = await ctx.db.query("stancePapers").withIndex("by_key", (q) => q.eq("key", r.key)).unique();
      if (old && old.title === doc.title && old.abstract === doc.abstract && old.venue === doc.venue) continue;
      const id = old ? (await ctx.db.replace(old._id, doc), old._id) : await ctx.db.insert("stancePapers", doc);
      await paperStanceJudge.judge(ctx, id, (await ctx.db.get(id))!);
      changed++;
    }
    return { sent: records.length, changed };
  },
});

export const paperStanceJudged = internalMutation({
  args: vOnJudgedArgs,
  handler: async (ctx, { docId, answers }) => {
    const paper = await ctx.db.get(docId as any) as any;
    if (!paper || typeof paper.key !== "string") return;
    const a = paperStanceJudge.answers(answers);
    const stances: Record<string, { stance: string; confidence: number }> = {};
    for (const c of CLAIM_KEYS) stances[c] = { stance: a[c].choice, confidence: r2(a[c].confidence) };
    const sig = CLAIM_KEYS.map((c) => stances[c].stance).join(",");
    if (paper.coded === sig) return; // a new store row only when the coding changes
    await ctx.db.patch(paper._id, { coded: sig });
    await append(ctx, PAPER_STANCES_STORE, `jev:${paper.key}:${sig}`, {
      key: paper.key, stances, source: "jev", coded: today(), ai_generated: true,
    });
  },
});

// ---- researcher stances: does the cited evidence document the position?

export const stanceCheckJudge = jevex.index("stanceChecks", {
  state: ({ claim, evidence }) => ({ claim, evidence }),
  questions: {
    documented: noul("The evidence documents the author's own position on the claim, " +
      "not just a topic near it."),
    stance: choice("Based only on this evidence, what position on the claim does its author document?", {
      agree: "clearly argues or finds that the claim is true",
      lean_agree: "mostly supports the claim, with caveats",
      mixed: "finds or argues that it depends: gains in some places, limits or losses in others",
      lean_disagree: "mostly doubts the claim, expecting smaller or slower effects",
      disagree: "clearly argues or finds that the claim is false or overstated",
      unknown: "the evidence does not show the author's position on this claim",
    }),
  },
  onJudged: makeFunctionReference<"mutation">("jevCoding:stanceCheckJudged") as unknown as OnJudged,
});

export const upsertStanceChecks = internalMutation({
  args: { records: v.array(v.object({
    authorId: v.string(), claim: v.string(), stance: v.string(), classified: v.string(), evidence: v.string(),
  })) },
  handler: async (ctx, { records }) => {
    let changed = 0;
    for (const r of records) {
      if (!(r.claim in CLAIMS)) throw new Error(`stanceChecks: unknown claim ${r.claim}`);
      const ref = `${r.authorId}|${r.claim}`;
      const doc = { ref, ...r, claim: CLAIMS[r.claim as Claim], claimKey: r.claim, evidence: r.evidence.slice(0, 8000) };
      const old = await ctx.db.query("stanceChecks").withIndex("by_ref", (q) => q.eq("ref", ref)).unique();
      if (old && old.evidence === doc.evidence && old.stance === doc.stance && old.classified === doc.classified) continue;
      const id = old ? (await ctx.db.replace(old._id, doc), old._id) : await ctx.db.insert("stanceChecks", doc);
      await stanceCheckJudge.judge(ctx, id, (await ctx.db.get(id))!);
      changed++;
    }
    return { sent: records.length, changed };
  },
});

export const stanceCheckJudged = internalMutation({
  args: vOnJudgedArgs,
  handler: async (ctx, { docId, answers }) => {
    const row = await ctx.db.get(docId as any) as any;
    if (!row || typeof row.ref !== "string") return;
    const a = stanceCheckJudge.answers(answers);
    const sig = `${row.stance}:${row.classified}:${a.stance.choice}:${a.documented.noul.toFixed(2)}`;
    if (row.checkedSig === sig) return;
    await ctx.db.patch(row._id, { checkedSig: sig });
    await append(ctx, STANCE_CHECKS_STORE, `jev:${row.ref}:${sig}`, {
      author_id: row.authorId, claim: row.claimKey, stance: row.stance, classified: row.classified,
      documented: r2(a.documented.noul), jev_stance: a.stance.choice, jev_confidence: r2(a.stance.confidence),
      source: "jev", checked: today(), ai_generated: true,
    });
  },
});

// ---- the living paper's evidence table: second reader on the strand

export const evidenceJudge = jevex.index("evidenceStudies", {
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
  onJudged: makeFunctionReference<"mutation">("jevCoding:evidenceJudged") as unknown as OnJudged,
});

export const upsertEvidenceStudies = internalMutation({
  args: { records: v.array(v.object({ studyId: v.string(), strand: v.string(), text: v.string() })) },
  handler: async (ctx, { records }) => {
    let changed = 0;
    for (const r of records) {
      const old = await ctx.db.query("evidenceStudies").withIndex("by_studyId", (q) => q.eq("studyId", r.studyId)).unique();
      if (old && old.text === r.text && old.strand === r.strand) continue;
      const doc = { studyId: r.studyId, strand: r.strand, text: r.text.slice(0, 4000) };
      const id = old ? (await ctx.db.replace(old._id, doc), old._id) : await ctx.db.insert("evidenceStudies", doc);
      // the coded strand is on the row but never in Jev's state
      await evidenceJudge.judge(ctx, id, (await ctx.db.get(id))!);
      changed++;
    }
    return { sent: records.length, changed };
  },
});

export const evidenceJudged = internalMutation({
  args: vOnJudgedArgs,
  handler: async (ctx, { docId, answers }) => {
    const row = await ctx.db.get(docId as any) as any;
    if (!row || typeof row.studyId !== "string") return;
    const a = evidenceJudge.answers(answers);
    const jevStrand = a.strand.choice.replace(/_/g, "-");
    const sig = `${row.strand}:${jevStrand}:${a.direction.choice}:${a.empirical.noul.toFixed(2)}`;
    if (row.checkedSig === sig) return;
    await ctx.db.patch(row._id, { checkedSig: sig });
    await append(ctx, EVIDENCE_CHECKS_STORE, `jev:${row.studyId}:${sig}`, {
      study_id: row.studyId, strand: row.strand, jev_strand: jevStrand,
      strand_confidence: r2(a.strand.confidence), agrees: jevStrand === row.strand,
      direction: a.direction.choice, empirical: r2(a.empirical.noul),
      source: "jev", checked: today(), ai_generated: true,
    });
  },
});

// counts per table and judgment state, for checking a backfill (deploy key only)
export const status = internalQuery({
  args: {},
  handler: async (ctx) => {
    const out: Record<string, Record<string, number>> = {};
    const tally = async (name: string, rows: any[], judge: any) => {
      const t: Record<string, number> = {};
      for (const r of rows) {
        const s = (await judge.get(ctx, r._id))?.state ?? "missing";
        t[s] = (t[s] ?? 0) + 1;
      }
      out[name] = t;
    };
    await tally("stancePapers", await ctx.db.query("stancePapers").collect(), paperStanceJudge);
    await tally("stanceChecks", await ctx.db.query("stanceChecks").collect(), stanceCheckJudge);
    await tally("evidenceStudies", await ctx.db.query("evidenceStudies").collect(), evidenceJudge);
    return out;
  },
});
