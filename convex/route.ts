// One box, two functions (added 2026-10-31 at Bob's request): the home page's
// box and /search/ accept anything a visitor types, and Jev decides whether
// it is a keyword search (and with which filters) or a question for Ask the
// guide. GET /api/route?q= answers with the route; the page then runs the
// search or the ask and shows which one it chose, with a one-click switch.
//
// Speed first: one- and two-word inputs never wait for a model (they are
// keyword searches), and Jev gets ROUTE_TIMEOUT_MS with no retries. When Jev
// is slow, errors or is unsure, fixed rules decide (`byRules`), so the box
// always answers. Filters only ever narrow to values /api/search accepts
// (content.ts: search): type paper/news/author/claim, region us/eu/global,
// kind podcast/article, question (one of the five debates). Words that only name a filter ("news", "papers",
// "podcasts") are dropped from the keywords.
//
// Only the visitor's query leaves the deployment (Jev through the Convex AI
// Gateway, like convex/jev.ts). Nothing is stored here.
import { choice, noul, TypeSafeClient } from "@typesafe-ai/sdk";
import { getServiceToken } from "convex/server";

export const ROUTE_TIMEOUT_MS = 2500;
const CONVEX_DECISIONS_URL = "https://ai-gateway.convex.dev/alpha/decisions";
const MAX_CHARS = 400;
// below this confidence Jev's mode call is left to the rules
const MODE_MIN = 0.6;
// below this a filter is not applied: a wrong filter hides results
const FILTER_MIN = 0.7;
// a debate question narrows hardest (only records screened for it), so Jev must be surer
const QUESTION_MIN = 0.85;

export type Route = "search" | "ask";
export type Filters = { type?: string[]; region?: string; kind?: string; question?: string };
export type Routed = {
  route: Route;
  query: string;     // the visitor's text as typed (trimmed)
  keywords: string;  // what the keyword search should look for
  filters: Filters;
  by: "jev" | "rules";
  confidence?: number;
  ms: number;
};

// ------------------------------------------------------------------ rules

const QUESTION_START = /^(how|why|what|when|where|who|whom|whose|which|will|would|should|shall|can|could|does|do|did|is|are|was|were|has|have|had|may|might|must|explain|tell me|is it|am i|give me|compare)\b/i;
const TYPE_WORDS: [RegExp, string[], string?][] = [
  [/\b(podcasts?|episodes?)\b/i, ["news"], "podcast"],
  [/\b(news|articles?|headlines?|coverage)\b/i, ["news"]],
  [/\b(papers?|studies|research|reports?)\b/i, ["paper"]],
  [/\b(researchers?|economists?|authors?|people|experts?)\b/i, ["author"]],
];
const REGION_WORDS: [RegExp, string][] = [
  [/\b(eu|europe|european|brussels)\b/i, "eu"],
  [/\b(US|USA|U\.S\.)(?![\w.])/, "us"],  // capitals only: "us" is a pronoun
  [/\b(united states|america|american)\b/i, "us"],
];
// words that only name a filter or tie the request together
const FILLER = /\b(podcasts?|episodes?|news|articles?|headlines?|coverage|papers?|studies|research|reports?|researchers?|authors?|about|on|for|find|show( me)?|latest|recent|any|some)\b/gi;

export function words(q: string) {
  return q.trim().split(/\s+/).filter(Boolean);
}

/** Does it read like a question? (used when Jev is unavailable or unsure) */
export function looksLikeQuestion(q: string) {
  const n = words(q).length;
  if (n < 3) return false;
  if (/\?\s*$/.test(q)) return true;
  return n >= 4 && QUESTION_START.test(q.trim());
}

/** Filters named outright by the visitor's words. */
export function filtersFromWords(q: string): Filters {
  const f: Filters = {};
  const types = new Set<string>();
  for (const [re, t, kind] of TYPE_WORDS) {
    if (re.test(q)) { t.forEach((x) => types.add(x)); if (kind) f.kind = kind; }
  }
  // "research on X" names no type: the whole guide is research
  if (types.size === 1 && types.has("paper") && !/\b(papers?|studies|reports?)\b/i.test(q)) types.clear();
  if (types.size) f.type = [...types];
  for (const [re, r] of REGION_WORDS) if (re.test(q)) { f.region = r; break; }
  return tidy(f);
}

/** region and kind only exist on news: without news among the types they are dropped */
function tidy(f: Filters): Filters {
  if (f.type && !f.type.includes("news")) { delete f.region; delete f.kind; }
  // researcher profiles carry no debate question
  if (f.type && f.type.every((t) => t === "author")) delete f.question;
  return f;
}

/** Keywords for the full-text search: the query without filter-only words. */
export function keywordsOf(q: string) {
  const kept = q.replace(/[?!.]+$/, "").replace(FILLER, " ").replace(/\s+/g, " ").trim();
  return kept.length >= 2 ? kept : q.trim();
}

export function byRules(q: string, askOn: boolean, started = Date.now()): Routed {
  const query = q.trim();
  return {
    route: askOn && looksLikeQuestion(query) ? "ask" : "search",
    query, keywords: keywordsOf(query), filters: filtersFromWords(query), by: "rules",
    ms: Date.now() - started,
  };
}

// ------------------------------------------------------------------ Jev

const QUESTIONS = {
  mode: choice(
    "A visitor typed this into the one box on a guide to research and news about AI's impact on the " +
      "economy (jobs, productivity and growth, inequality, regulation, the pace of change). " +
      "What do they want back?",
    {
      ask: "A written answer to a question or a request to explain something, e.g. 'Will AI take my job?', " +
        "'how much will AI add to GDP', 'why do economists disagree about automation', " +
        "'explain the productivity J-curve'.",
      search: "A list of matching items found by keyword: a topic, a paper or report title, a researcher's or " +
        "outlet's name, or a few terms, e.g. 'Acemoglu', 'call center productivity', 'EU AI Act news', " +
        "'Goldman Sachs 2023 report'.",
    },
  ),
  type: choice("If they want a list, which kind of item does the text ask for?", {
    any: "No particular kind, several kinds, or a name or topic only.",
    paper: "Research papers, studies or reports, named as such.",
    news: "News articles, coverage or podcast episodes, named as such.",
    author: "Researchers or economists as people, e.g. 'economists who study automation'.",
  }),
  region: choice("Does the text limit it to a region?", {
    none: "No region named.",
    us: "The United States.",
    eu: "The European Union or Europe.",
  }),
  podcast: noul("The text asks for podcasts or podcast episodes."),
  question: choice("Is the text clearly about one of these debate questions?", {
    none: "None, several, or a name or title only.",
    productivity: "Whether AI will boost productivity and economic growth.",
    jobs: "Whether AI will destroy more jobs than it creates: employment, job loss, hiring.",
    inequality: "Whether AI will widen inequality: wages, income gaps, the labour share.",
    regulation: "Whether governments should act on AI now: regulation, policy, taxes.",
    pace: "How fast AI's economic impact will arrive: adoption speed, timelines.",
  }),
};

async function jev() {
  return new TypeSafeClient({
    apiKey: await getServiceToken("ai-gateway"),
    defaultModel: "typesafe/jev-1.13",
    fetch: (_url, init) => fetch(CONVEX_DECISIONS_URL, init),
    timeout: ROUTE_TIMEOUT_MS,
    retry: { maxRetries: 0 },
    logLevel: "error",
  });
}

/** Route one query. Never throws: the rules answer whenever Jev can't. */
export async function routeQuery(raw: string, askOn: boolean): Promise<Routed> {
  const started = Date.now();
  const query = raw.trim().slice(0, MAX_CHARS);
  const rules = byRules(query, askOn, started);
  // one or two words are a keyword search: no reason to wait for a model
  if (words(query).length < 3) return rules;
  try {
    const client = await jev();
    const { answers } = await client.systemOne({ state: { query }, questions: QUESTIONS },
      { timeout: ROUTE_TIMEOUT_MS, signal: AbortSignal.timeout(ROUTE_TIMEOUT_MS + 200) });
    const m = answers.mode;
    const route: Route = !askOn ? "search"
      : m.confidence >= MODE_MIN ? (m.choice as Route) : rules.route;
    // filters: the visitor's own words win; Jev adds only what it is sure of
    const filters: Filters = { ...rules.filters };
    if (!filters.type && answers.type.choice !== "any" && answers.type.confidence >= FILTER_MIN) {
      filters.type = [answers.type.choice];
    }
    if (!filters.region && answers.region.choice !== "none" && answers.region.confidence >= FILTER_MIN) {
      filters.region = answers.region.choice;
    }
    if (!filters.kind && answers.podcast.noul >= FILTER_MIN) {
      filters.kind = "podcast";
      filters.type = ["news"];
    }
    if (answers.question.choice !== "none" && answers.question.confidence >= QUESTION_MIN) {
      filters.question = answers.question.choice;
    }
    return { route, query, keywords: rules.keywords, filters: tidy(filters), by: "jev",
      confidence: Math.round(m.confidence * 100) / 100, ms: Date.now() - started };
  } catch (e) {
    console.warn("route: Jev unavailable, rules decide", String(e).slice(0, 200));
    return { ...rules, ms: Date.now() - started };
  }
}
