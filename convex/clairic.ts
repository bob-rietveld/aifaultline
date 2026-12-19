// Clairic data-point extraction (added 2026-10-20 at Bob's request).
//
// Clairic (@cf/cloudflare/clairic, Cloudflare Workers AI) reads a paper's
// abstract and returns typed numbers with a confidence each. It is the first
// pass on the per-paper data points behind the debate charts; the scheduled
// session (research/scripts/datapoints.py --pending → merge_datapoints.py)
// still codes the rest and its records always win.
//
// convex_sync.py sends every collected paper with an abstract to
// POST /sync/clairic-papers. A new or changed abstract (or a new FIELDSET
// version) schedules one Clairic call, and the results go to two private
// stores, written by Convex only:
//
//   research/data/clairic_runs.jsonl        one row per call: the exact request
//                                           body, the model, the abstract's
//                                           sha256 and Clairic's full response,
//                                           so every run can be replayed.
//   research/data/clairic_datapoints.jsonl  one row per extracted number, keyed
//                                           point_id = run_id:field, with its
//                                           claim/measure/unit (the frozen enums
//                                           of merge_datapoints.py), the quote
//                                           and its character span in the
//                                           abstract, confidence, and whether it
//                                           was accepted (and why not).
//
// A point is accepted only when Clairic's confidence is >= MIN_CONFIDENCE and
// the number appears verbatim in a sentence of the abstract, which becomes the
// quote (the merge_datapoints.py rules). In the 2026-10-20 test against 43
// hand-coded numbers, the 10 at >= 0.6 were all correct; below that only 15
// of 33 were. datapoints.py re-validates accepted points with
// merge_datapoints.validate() before using them.
// Only the abstract leaves the deployment. Needs CF_ACCOUNT_ID and CF_TOKEN
// (a Workers AI token) on the deployment; without them nothing is called.
import { v } from "convex/values";
import { internal } from "./_generated/api";
import { internalAction, internalMutation, internalQuery } from "./_generated/server";

export const RUNS_STORE = "research/data/clairic_runs.jsonl";
export const POINTS_STORE = "research/data/clairic_datapoints.jsonl";
const MODEL = "@cf/cloudflare/clairic";
const MIN_CONFIDENCE = 0.6;
// calls are spaced out across the whole sync (offset = the batch's position in
// it), keeping well under the Workers AI rate limit
const SPACING_MS = 1000;

type Field = { claim: string; measure: string; unit: string; label: string; spec: Record<string, unknown> };
const num = (instructions: string, unit: string) => ({
  type: "number", decimals: 3, unit,
  instructions: `${instructions} The paper's main estimate. Null if the text does not state it.`,
});

// Bump FIELDSET whenever a field or the acceptance rules change: every paper
// is then extracted again (older runs stay in the trace; the latest wins).
// v2: same request as v1, stricter acceptance; v3 (2026-10-21): jobs at risk,
// forecast year for human-level AI, support for AI rules (the jobs, pace and
// regulation charts)
export const FIELDSET = "v3";
const FIELDS: Record<string, Field> = {
  gdp_growth_pp_per_year: {
    claim: "productivity", measure: "gdp", unit: "pp_per_year", label: "Extra annual GDP growth from AI",
    spec: num("Extra percentage points of annual GDP growth attributed to AI.", "percentage points per year"),
  },
  tfp_growth_pp_per_year: {
    claim: "productivity", measure: "tfp", unit: "pp_per_year", label: "Extra annual TFP growth from AI",
    spec: num("Extra percentage points of annual total factor productivity (TFP) growth attributed to AI.",
      "percentage points per year"),
  },
  labor_productivity_growth_pp_per_year: {
    claim: "productivity", measure: "labor_productivity", unit: "pp_per_year",
    label: "Extra annual labour productivity growth from AI",
    spec: num("Extra percentage points of annual labour productivity growth attributed to AI.",
      "percentage points per year"),
  },
  gdp_level_gain_pct: {
    claim: "productivity", measure: "gdp", unit: "pct_level", label: "GDP level gain from AI",
    spec: num("Cumulative percent increase in the level of GDP due to AI over the stated horizon.", "percent"),
  },
  tfp_level_gain_pct: {
    claim: "productivity", measure: "tfp", unit: "pct_level", label: "TFP level gain from AI",
    spec: num("Cumulative percent increase in the level of total factor productivity due to AI over the " +
      "stated horizon.", "percent"),
  },
  task_time_change_pct: {
    claim: "productivity", measure: "task_time", unit: "pct_change", label: "Change in task completion time with AI",
    spec: num("Percent change in the time workers need to complete tasks when using AI, in a study " +
      "(negative = faster).", "percent"),
  },
  task_output_change_pct: {
    claim: "productivity", measure: "task_output", unit: "pct_change", label: "Change in output per worker with AI",
    spec: num("Percent change in tasks completed or output per worker when using AI, in a study.", "percent"),
  },
  employment_change_pct: {
    claim: "jobs", measure: "employment", unit: "pct_change", label: "Change in employment from AI",
    spec: num("Percent change in employment, jobs or hours caused by AI.", "percent"),
  },
  wage_change_pct: {
    claim: "inequality", measure: "wages", unit: "pct_change", label: "Change in wages from AI",
    spec: num("Percent change in wages or earnings caused by AI.", "percent"),
  },
  exposure_share_pct: {
    claim: "jobs", measure: "exposure", unit: "share_pct", label: "Share of jobs or tasks exposed to AI",
    spec: num("Share of jobs, tasks or workers exposed to AI, in percent.", "percent"),
  },
  jobs_at_risk_share_pct: {
    claim: "jobs", measure: "employment", unit: "share_pct", label: "Share of jobs at high risk or displaced by AI",
    spec: num("Share of jobs or workers at high risk of automation, or expected to be displaced by AI, in " +
      "percent (not merely exposed).", "percent"),
  },
  human_level_ai_year: {
    claim: "pace", measure: "capability", unit: "year", label: "Forecast year AI matches humans",
    spec: { type: "number", decimals: 0, unit: "calendar year",
      instructions: "The calendar year (four digits) by which AI is forecast to match or outperform humans " +
        "at all tasks, e.g. a survey's 50% year. Null if the text does not state a year." },
  },
  support_rules_share_pct: {
    claim: "regulation", measure: "support", unit: "share_pct",
    label: "Share backing AI rules or worried they fall short",
    spec: num("Share of survey respondents who support rules or regulation for AI, or worry the government " +
      "will not go far enough, in percent.", "percent"),
  },
  adoption_share_pct: {
    claim: "pace", measure: "adoption", unit: "share_pct", label: "Share of workers or firms using AI",
    spec: num("Share of workers or firms that use AI, in percent.", "percent"),
  },
};
// context fields, attached to every accepted point
const CONTEXT = {
  horizon_years: num("Time horizon of the main estimate, in years.", "years"),
  region: { type: "text", instructions: "Country or region the main estimate is for." },
};

const requestBody = (abstract: string) => ({
  model: "clairic",
  state: abstract,
  fields: { ...Object.fromEntries(Object.entries(FIELDS).map(([k, f]) => [k, f.spec])), ...CONTEXT },
});

// cheap change detector for the sync; the trace carries the real sha256
const fingerprint = (s: string) => {
  let h1 = 0xdeadbeef, h2 = 0x41c6ce57;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 2654435761);
    h2 = Math.imul(h2 ^ c, 1597334677);
  }
  return `${FIELDSET}:${(h1 >>> 0).toString(16)}${(h2 >>> 0).toString(16)}`;
};

export const upsertPapers = internalMutation({
  args: { records: v.array(v.object({ key: v.string(), abstract: v.string() })), offset: v.optional(v.number()) },
  handler: async (ctx, { records, offset }) => {
    let changed = 0;
    for (const r of records) {
      const abstract = r.abstract.trim().slice(0, 6000);
      if (!r.key || abstract.length < 40) continue;
      const fp = fingerprint(abstract);
      const old = await ctx.db.query("clairicPapers").withIndex("by_key", (q) => q.eq("key", r.key)).unique();
      // an errored call is retried on the next sync
      if (old && old.fingerprint === fp && old.status !== "error") continue;
      const doc = { key: r.key, abstract, fingerprint: fp, status: "queued" as const };
      const id = old ? (await ctx.db.replace(old._id, doc), old._id) : await ctx.db.insert("clairicPapers", doc);
      await ctx.scheduler.runAfter(((offset ?? 0) + changed) * SPACING_MS, internal.clairic.extract, { id, fingerprint: fp });
      changed++;
    }
    return { sent: records.length, changed };
  },
});

export const getPaper = internalQuery({
  args: { id: v.id("clairicPapers") },
  handler: (ctx, { id }) => ctx.db.get(id),
});

async function sha256(s: string) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, "0")).join("");
}

export const extract = internalAction({
  args: { id: v.id("clairicPapers"), fingerprint: v.string() },
  handler: async (ctx, { id, fingerprint: fp }) => {
    const paper = await ctx.runQuery(internal.clairic.getPaper, { id });
    if (!paper || paper.fingerprint !== fp) return; // superseded by a newer abstract
    const account = process.env.CF_ACCOUNT_ID, token = process.env.CF_TOKEN;
    if (!account || !token) {
      await ctx.runMutation(internal.clairic.failed, { id, fingerprint: fp, error: "CF_ACCOUNT_ID / CF_TOKEN unset" });
      return;
    }
    const body = requestBody(paper.abstract);
    const url = `https://api.cloudflare.com/client/v4/accounts/${account}/ai/run/${MODEL}`;
    let res: Response;
    try {
      res = await fetch(url, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch (e) {
      await ctx.runMutation(internal.clairic.failed, { id, fingerprint: fp, error: String(e).slice(0, 300) });
      return;
    }
    const out = await res.json().catch(() => null) as any;
    if (!res.ok || !out?.success || !out.result?.answers) {
      const err = `HTTP ${res.status}: ${JSON.stringify(out?.errors ?? out).slice(0, 300)}`;
      await ctx.runMutation(internal.clairic.failed, { id, fingerprint: fp, error: err });
      return;
    }
    await ctx.runMutation(internal.clairic.recordRun, {
      id, fingerprint: fp, inputSha256: await sha256(paper.abstract),
      request: JSON.stringify(body), result: JSON.stringify(out.result), calledAt: new Date().toISOString(),
    });
  },
});

export const failed = internalMutation({
  args: { id: v.id("clairicPapers"), fingerprint: v.string(), error: v.string() },
  handler: async (ctx, { id, fingerprint: fp, error }) => {
    const row = await ctx.db.get(id);
    if (row && row.fingerprint === fp) await ctx.db.patch(id, { status: "error", error });
  },
});

// merge_datapoints.py: number_forms()
function numberForms(x: number) {
  x = Math.abs(x);
  const forms = new Set([String(Number(x.toPrecision(6))), x.toFixed(1), x.toFixed(2)]);
  if (Number.isInteger(x)) forms.add(String(x));
  if (x < 1) for (const f of [...forms]) if (f.startsWith("0.")) forms.add(f.slice(1));
  return [...forms];
}

// the abstract's first sentence that states the number, with its span
function quoteFor(text: string, value: number): { quote: string; span: [number, number] } | null {
  const forms = numberForms(value);
  // sentence splitting that keeps decimals ("1.5%") inside their sentence
  const sentences: [number, number][] = [];
  let start = 0;
  for (let i = 0; i < text.length; i++) {
    if (/[.!?]/.test(text[i]) && (i + 1 === text.length || /\s/.test(text[i + 1]))) {
      sentences.push([start, i + 1]);
      start = i + 1;
    }
  }
  if (start < text.length) sentences.push([start, text.length]);
  for (const [a, b] of sentences) {
    const s = text.slice(a, b);
    // the number must stand alone: not a digit run inside a bigger number
    const hit = forms.some((f) => new RegExp(`(^|[^0-9.])${f.replace(/\./g, "\\.")}(?![0-9])`).test(s));
    if (!hit) continue;
    let qa = a, qb = b;
    while (qa < qb && /\s/.test(text[qa])) qa++;
    if (qb - qa > 600) continue; // merge_datapoints.py caps quotes at 600 chars
    return { quote: text.slice(qa, qb), span: [qa, qb] };
  }
  return null;
}

const r3 = (x: number) => Math.round(x * 1000) / 1000;

export const recordRun = internalMutation({
  args: {
    id: v.id("clairicPapers"), fingerprint: v.string(), inputSha256: v.string(),
    request: v.string(), result: v.string(), calledAt: v.string(),
  },
  handler: async (ctx, a) => {
    const paper = await ctx.db.get(a.id);
    if (!paper || paper.fingerprint !== a.fingerprint) return;
    const result = JSON.parse(a.result);
    const answers = result.answers ?? {};
    const runId = `clairic:${paper.key}:${a.inputSha256.slice(0, 12)}:${FIELDSET}:${a.calledAt}`;
    const extracted = a.calledAt.slice(0, 10);
    await ctx.runMutation(internal.store.appendRows, {
      store: RUNS_STORE,
      rows: [{ hash: runId, json: JSON.stringify({
        run_id: runId, key: paper.key, model: MODEL, fieldset: FIELDSET, input_sha256: a.inputSha256,
        endpoint: `https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/run/${MODEL}`,
        request: JSON.parse(a.request), response: result, called_at: a.calledAt, ai_generated: true,
      }) }],
    });
    const horizonYears = answers.horizon_years?.value;
    const horizon = typeof horizonYears === "number" && (answers.horizon_years.confidence ?? 0) >= MIN_CONFIDENCE
      ? `${Number(horizonYears.toPrecision(4))} years` : undefined;
    const region = typeof answers.region?.value === "string" && (answers.region.confidence ?? 0) >= MIN_CONFIDENCE
      ? answers.region.value.slice(0, 60) : undefined;
    // the same number confidently given for several fields means Clairic
    // couldn't tell which measure it is (2026-10-20: one "0.75" came back as
    // GDP, TFP and labour productivity growth), so none of them is accepted
    const confident = new Map<number, number>();
    for (const field of Object.keys(FIELDS)) {
      const ans = answers[field];
      if (typeof ans?.value === "number" && (ans.confidence ?? 0) >= MIN_CONFIDENCE)
        confident.set(ans.value, (confident.get(ans.value) ?? 0) + 1);
    }
    const rows = [];
    let accepted = 0;
    for (const [field, f] of Object.entries(FIELDS)) {
      const ans = answers[field];
      if (!ans || typeof ans.value !== "number") continue;
      const confidence = typeof ans.confidence === "number" ? r3(ans.confidence) : 0;
      const q = quoteFor(paper.abstract, ans.value);
      const reason = confidence < MIN_CONFIDENCE ? `confidence below ${MIN_CONFIDENCE}`
        : ans.value === 0 ? "zero: Clairic's placeholder when nothing is stated"
        : (confident.get(ans.value) ?? 0) > 1 ? "the same number was given for several fields"
        : !q ? "the number is not stated in the abstract" : null;
      if (!reason) accepted++;
      const pointId = `${runId}:${field}`;
      rows.push({ hash: pointId, json: JSON.stringify({
        point_id: pointId, run_id: runId, key: paper.key, field, fieldset: FIELDSET,
        claim: f.claim, measure: f.measure, unit: f.unit, value: ans.value,
        ...(horizon ? { horizon } : {}), ...(region ? { region } : {}),
        label: f.label, quote: q?.quote ?? null, quote_span: q?.span ?? null,
        confidence, p_null: typeof ans.p_null === "number" ? Number(ans.p_null.toPrecision(3)) : null,
        accepted: !reason, ...(reason ? { reason } : {}),
        source: "clairic", extracted, ai_generated: true,
      }) });
    }
    if (rows.length) await ctx.runMutation(internal.store.appendRows, { store: POINTS_STORE, rows });
    await ctx.db.patch(a.id, { status: "done", runId, points: rows.length, accepted, error: undefined });
  },
});

// counts by state, for checking a backfill (deploy key only)
export const status = internalQuery({
  args: {},
  handler: async (ctx) => {
    const t: Record<string, number> = {};
    let points = 0, accepted = 0;
    const errors: string[] = [];
    for (const r of await ctx.db.query("clairicPapers").collect()) {
      t[r.status] = (t[r.status] ?? 0) + 1;
      points += r.points ?? 0;
      accepted += r.accepted ?? 0;
      if (r.error && errors.length < 5) errors.push(`${r.key}: ${r.error}`);
    }
    return { papers: t, points, accepted, errors };
  },
});
