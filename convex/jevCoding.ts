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
//   assumptionPapers every collected paper: what does it assume on each of the
//                   disagreement drivers (research/scripts/assumptions.py:
//                   DRIVERS, Bob 2026-10-31)? Answers go to
//                   "research/data/jev_assumptions.jsonl"; they count on the
//                   site only for drivers where Jev agrees with the session's
//                   quote-checked coding (assumptions.coded()).
//   argumentPapers_<question> every published paper on that debate question:
//                   does it make each of the question's main arguments
//                   (research/scripts/arguments.py: ARGUMENTS, mirrored in
//                   convex/argumentList.ts; Bob 2026-11-22)? Answers go to
//                   "research/data/jev_arguments.jsonl" for
//                   `arguments.py --agreement`; nothing reaches the site.
//   assumptionChecks every session-coded assumption with its quote: does the
//                   quote document that value? Answers go to
//                   "research/data/jev_assumption_checks.jsonl";
//                   assumptions.py --pending lists weak ones for recheck.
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
import { ARGUMENT_LISTS } from "./argumentList";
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
export const ASSUMPTIONS_STORE = "research/data/jev_assumptions.jsonl";
export const ASSUMPTION_CHECKS_STORE = "research/data/jev_assumption_checks.jsonl";
export const ARGUMENTS_STORE = "research/data/jev_arguments.jsonl";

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

// ---- why experts disagree: the assumptions behind each paper

// research/scripts/assumptions.py: DRIVERS (frozen; extend both together)
export const ASSUMPTION_DRIVERS = {
  task_exposure: ["How much of the work does this paper assume or find AI can do?", {
    high: "a large share of tasks or jobs (roughly a quarter or more)",
    moderate: "a moderate share of tasks or jobs",
    low: "a small share of tasks or jobs (roughly under a tenth)",
  }],
  adoption_speed: ["How fast does this paper assume or find firms and workers take AI up?", {
    fast: "within a few years",
    gradual: "over a decade or more",
    slow: "slowly, held back by costs, skills or barriers",
  }],
  substitution: ["Does this paper assume or find that AI replaces workers or helps them?", {
    replaces: "mostly replaces workers' tasks",
    augments: "mostly helps workers do more or better",
    both: "both, depending on the task or worker",
  }],
  capability_path: ["How capable does this paper assume AI gets, and how soon?", {
    transformative: "reaches human-level or broadly transformative capability within years",
    steady: "keeps improving at a steady pace",
    current: "roughly today's capabilities, no big jump assumed",
  }],
  reallocation: ["Does this paper assume or find that new tasks and jobs appear fast enough?", {
    strong: "new tasks and jobs absorb displaced workers, as in past technology waves",
    weak: "new work lags behind or falls short of what is displaced",
  }],
  bottlenecks: ["Does this paper say bottlenecks hold AI's gains back?", {
    binding: "bottlenecks (tasks AI can't do, energy, compute, regulation, organisation) limit gains",
    minor: "bottlenecks matter little for the result",
  }],
  method: ["How does this paper estimate AI's effect?", {
    experiment: "an experiment with workers or firms",
    observational: "observed data on AI use, adoption or outcomes",
    task_scaling: "task- or job-level exposure or savings scaled up to the economy",
    historical: "by analogy with past technologies such as electricity or computers",
    growth_model: "a macroeconomic or growth model",
    survey: "a survey of firms, workers, experts or the public",
    judgment: "an expert's or insider's own judgment",
  }],
  time_horizon: ["Over what period are the paper's effects?", {
    short: "the next few years (up to about five)",
    decade: "about ten years",
    long: "the longer run or a steady state",
  }],
  distribution: ["Who does this paper say captures AI's gains?", {
    workers: "workers, through wages or easier work",
    capital: "firms and the owners of capital",
    depends_policy: "it depends on policy and institutions",
  }],
} as const satisfies Record<string, readonly [string, Record<string, string>]>;
type Driver = keyof typeof ASSUMPTION_DRIVERS;
const DRIVER_KEYS = Object.keys(ASSUMPTION_DRIVERS) as Driver[];
const NOT_STATED = "the title and abstract do not say";

const driverQuestion = (d: Driver) =>
  choice(ASSUMPTION_DRIVERS[d][0], { ...ASSUMPTION_DRIVERS[d][1], not_stated: NOT_STATED });

export const assumptionJudge = jevex.index("assumptionPapers", {
  state: ({ title, abstract, venue }) => ({ title, abstract: abstract ?? null, venue: venue ?? null }),
  questions: Object.fromEntries(DRIVER_KEYS.map((d) => [d, driverQuestion(d)])) as {
    [D in Driver]: ReturnType<typeof driverQuestion>
  },
  onJudged: makeFunctionReference<"mutation">("jevCoding:assumptionJudged") as unknown as OnJudged,
});

export const upsertAssumptionPapers = internalMutation({
  args: { records: v.array(v.any()) },
  handler: async (ctx, { records }) => {
    let changed = 0;
    for (const r of records) {
      if (typeof r.key !== "string" || !r.key) throw new Error("assumptionPapers: missing key");
      const doc = {
        key: r.key,
        title: String(r.title || r.key).slice(0, 500),
        abstract: typeof r.abstract === "string" && r.abstract ? r.abstract.slice(0, 3000) : undefined,
        venue: typeof r.venue === "string" && r.venue ? r.venue.slice(0, 200) : undefined,
      };
      const old = await ctx.db.query("assumptionPapers").withIndex("by_key", (q) => q.eq("key", r.key)).unique();
      if (old && old.title === doc.title && old.abstract === doc.abstract && old.venue === doc.venue) continue;
      const id = old ? (await ctx.db.replace(old._id, doc), old._id) : await ctx.db.insert("assumptionPapers", doc);
      await assumptionJudge.judge(ctx, id, (await ctx.db.get(id))!);
      changed++;
    }
    return { sent: records.length, changed };
  },
});

export const assumptionJudged = internalMutation({
  args: vOnJudgedArgs,
  handler: async (ctx, { docId, answers }) => {
    const paper = await ctx.db.get(docId as any) as any;
    if (!paper || typeof paper.key !== "string") return;
    const a = assumptionJudge.answers(answers) as Record<Driver, { choice: string; confidence: number }>;
    const assumptions: Record<string, { value: string; confidence: number }> = {};
    for (const d of DRIVER_KEYS) assumptions[d] = { value: a[d].choice, confidence: r2(a[d].confidence) };
    const sig = DRIVER_KEYS.map((d) => assumptions[d].value).join(",");
    if (paper.coded === sig) return;
    await ctx.db.patch(paper._id, { coded: sig });
    await append(ctx, ASSUMPTIONS_STORE, `jev:${paper.key}:${sig}`, {
      key: paper.key, assumptions, source: "jev", coded: today(), ai_generated: true,
    });
  },
});

export const assumptionCheckJudge = jevex.index("assumptionChecks", {
  state: ({ statement, quote }) => ({ statement, quote }),
  questions: {
    documented: noul("The quote shows that the paper states or relies on the statement, " +
      "not just that it mentions the topic."),
  },
  onJudged: makeFunctionReference<"mutation">("jevCoding:assumptionCheckJudged") as unknown as OnJudged,
});

export const upsertAssumptionChecks = internalMutation({
  args: { records: v.array(v.object({ key: v.string(), driver: v.string(), value: v.string(), quote: v.string() })) },
  handler: async (ctx, { records }) => {
    let changed = 0;
    for (const r of records) {
      const spec = ASSUMPTION_DRIVERS[r.driver as Driver];
      const label = spec && (spec[1] as Record<string, string>)[r.value];
      if (!label) throw new Error(`assumptionChecks: unknown ${r.driver}=${r.value}`);
      const ref = `${r.key}|${r.driver}`;
      const doc = { ref, ...r, quote: r.quote.slice(0, 1000), statement: `${spec[0]} Answer: ${label}.` };
      const old = await ctx.db.query("assumptionChecks").withIndex("by_ref", (q) => q.eq("ref", ref)).unique();
      if (old && old.value === doc.value && old.quote === doc.quote) continue;
      const id = old ? (await ctx.db.replace(old._id, doc), old._id) : await ctx.db.insert("assumptionChecks", doc);
      await assumptionCheckJudge.judge(ctx, id, (await ctx.db.get(id))!);
      changed++;
    }
    return { sent: records.length, changed };
  },
});

export const assumptionCheckJudged = internalMutation({
  args: vOnJudgedArgs,
  handler: async (ctx, { docId, answers }) => {
    const row = await ctx.db.get(docId as any) as any;
    if (!row || typeof row.ref !== "string") return;
    const a = assumptionCheckJudge.answers(answers);
    const sig = `${row.value}:${a.documented.noul.toFixed(2)}`;
    if (row.checkedSig === sig) return;
    await ctx.db.patch(row._id, { checkedSig: sig });
    await append(ctx, ASSUMPTION_CHECKS_STORE, `jev:${row.ref}:${sig}`, {
      ref: row.ref, key: row.key, driver: row.driver, value: row.value,
      documented: r2(a.documented.noul), source: "jev", checked: today(), ai_generated: true,
    });
  },
});

// ---- the main arguments: which of its question's arguments does a paper make?

type ArgQuestion = keyof typeof ARGUMENT_LISTS;
const ARG_QUESTIONS = Object.keys(ARGUMENT_LISTS) as ArgQuestion[];
const argTable = (q: ArgQuestion) => `argumentPapers_${q}` as const;

const argumentJudgeFor = (q: ArgQuestion) =>
  jevex.index(argTable(q), {
    state: ({ title, abstract }) => ({ title, abstract: abstract ?? null }),
    questions: Object.fromEntries(Object.entries(ARGUMENT_LISTS[q]).map(([id, text]) => [id, noul(
      `The paper itself makes this argument, as a reason for its answer on ${q}, ` +
      `or reports a result that is evidence for it (not just mentions the topic): ${text}`)])),
    onJudged: makeFunctionReference<"mutation">("jevCoding:argumentJudged") as unknown as OnJudged,
  });

export const argumentJudges = Object.fromEntries(ARG_QUESTIONS.map((q) => [q, argumentJudgeFor(q)])) as
  Record<ArgQuestion, ReturnType<typeof argumentJudgeFor>>;

export const upsertArgumentPapers = internalMutation({
  args: { records: v.array(v.object({ key: v.string(), question: v.string(), title: v.string(),
                                      abstract: v.optional(v.string()) })) },
  handler: async (ctx, { records }) => {
    let changed = 0;
    for (const r of records) {
      const q = r.question as ArgQuestion;
      if (!ARGUMENT_LISTS[q]) throw new Error(`argumentPapers: unknown question ${r.question}`);
      const table = argTable(q);
      const doc = { key: r.key, title: r.title.slice(0, 500),
                    abstract: r.abstract ? r.abstract.slice(0, 3000) : undefined };
      const old = await (ctx.db.query(table) as any).withIndex("by_key", (x: any) => x.eq("key", r.key)).unique();
      if (old && old.title === doc.title && old.abstract === doc.abstract) continue;
      const id = old ? (await ctx.db.replace(old._id, doc), old._id) : await ctx.db.insert(table, doc);
      await (argumentJudges[q] as any).judge(ctx, id, await ctx.db.get(id));
      changed++;
    }
    return { sent: records.length, changed };
  },
});

export const argumentJudged = internalMutation({
  args: vOnJudgedArgs,
  handler: async (ctx, { docId, answers }) => {
    let q: ArgQuestion | undefined;
    let paper: any = null;
    for (const qq of ARG_QUESTIONS) {
      const id = ctx.db.normalizeId(argTable(qq), docId as string);
      if (id) { q = qq; paper = await ctx.db.get(id); break; }
    }
    if (!q || !paper || typeof paper.key !== "string") return;
    const a = argumentJudges[q].answers(answers) as Record<string, { noul: number }>;
    const scores: Record<string, number> = {};
    for (const id of Object.keys(ARGUMENT_LISTS[q])) scores[id] = r2(a[id].noul);
    const sig = Object.keys(scores).map((id) => (scores[id] >= 0.5 ? id : "")).filter(Boolean).join(",") || "none";
    if (paper.coded === sig) return;
    await ctx.db.patch(paper._id, { coded: sig });
    await append(ctx, ARGUMENTS_STORE, `jev:${paper.key}:${q}:${sig}`, {
      key: paper.key, question: q, arguments: scores, source: "jev", coded: today(), ai_generated: true,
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
    await tally("assumptionPapers", await ctx.db.query("assumptionPapers").collect(), assumptionJudge);
    await tally("assumptionChecks", await ctx.db.query("assumptionChecks").collect(), assumptionCheckJudge);
    for (const q of ARG_QUESTIONS) {
      await tally(argTable(q), await (ctx.db.query(argTable(q)) as any).collect(), argumentJudges[q]);
    }
    return out;
  },
});
