// Convex backend for the field guide.
//
// Since 2026-10-20 every pipeline store lives here (storeRows/storeDocs/
// storeMeta below, private) and nothing is written to files in git. The
// Python pipelines keep collecting, enriching and deciding through
// scripts/store.py; scripts/convex_sync.py mirrors the *published* content
// into the public tables on every deploy of main. Decision-model scores stay
// in the private store tables: the mirror sends only what the site shows.
//
// `published` is false for records that dropped out of the publish set since
// an earlier sync; they are kept (never deleted) but every public read filters
// on it.
import { defineSchema, defineTable } from "convex/server";
import { v } from "convex/values";

// one flag per debate question (scripts/debate.py), from the record's
// data.questions, so keyword search can filter by question (sync.ts: clean)
export const QUESTION_FLAGS = {
  productivity: "qProductivity", jobs: "qJobs", inequality: "qInequality",
  regulation: "qRegulation", pace: "qPace",
} as const;
const questionFlags = {
  qProductivity: v.optional(v.boolean()), qJobs: v.optional(v.boolean()),
  qInequality: v.optional(v.boolean()), qRegulation: v.optional(v.boolean()),
  qPace: v.optional(v.boolean()),
};
const FLAG_FIELDS = ["qProductivity", "qJobs", "qInequality", "qRegulation", "qPace"] as const;

const mirror = {
  published: v.boolean(),
  syncRun: v.string(),
  // the display record exactly as the site renders it (no scores)
  data: v.any(),
  searchText: v.string(),
};

const argumentPaperTable = defineTable({
  key: v.string(),
  title: v.string(),
  abstract: v.optional(v.string()),
  coded: v.optional(v.string()),
}).index("by_key", ["key"]);

export default defineSchema({
  papers: defineTable({
    key: v.string(),
    slug: v.string(),
    title: v.string(),
    year: v.optional(v.number()),
    theme: v.optional(v.string()),
    ...questionFlags,
    ...mirror,
  })
    .index("by_key", ["key"])
    .index("by_slug", ["slug"])
    .index("by_published_year", ["published", "year"])
    .index("by_syncRun", ["syncRun"])
    .searchIndex("search", {
      searchField: "searchText",
      filterFields: ["published", "theme", "year", ...FLAG_FIELDS],
    }),

  // news articles and podcast episodes (kind: "article" | "podcast")
  articles: defineTable({
    key: v.string(),
    title: v.string(),
    kind: v.string(),
    topic: v.optional(v.string()),
    region: v.optional(v.string()),
    date: v.optional(v.string()),
    ...questionFlags,
    ...mirror,
  })
    .index("by_key", ["key"])
    .index("by_published_date", ["published", "date"])
    .index("by_syncRun", ["syncRun"])
    .searchIndex("search", {
      searchField: "searchText",
      filterFields: ["published", "kind", "topic", "region", ...FLAG_FIELDS],
    }),

  // researcher profiles (network/data/people.jsonl, latest record per author)
  people: defineTable({
    personId: v.string(),
    name: v.string(),
    ...mirror,
  })
    .index("by_personId", ["personId"])
    .index("by_syncRun", ["syncRun"])
    .searchIndex("search", {
      searchField: "searchText",
      filterFields: ["published"],
    }),

  // the five debate claims with their claim note and stance tallies
  claims: defineTable({
    claim: v.string(),
    title: v.string(),
    ...mirror,
  })
    .index("by_claim", ["claim"])
    .index("by_syncRun", ["syncRun"])
    .searchIndex("search", {
      searchField: "searchText",
      filterFields: ["published"],
    }),

  // single documents: the letter, the claim list, site metadata
  pages: defineTable({
    name: v.string(),
    ...mirror,
  })
    .index("by_name", ["name"])
    .index("by_syncRun", ["syncRun"]),

  // the AI economic indicators (site/indicators.py, /indicators/; added
  // 2026-11-09 so Ask and the MCP server can reach them): one row per
  // published series (kind "series"), per NL/EU canary line the dashboards
  // draw ("canary") and per indicator and region's latest transformation
  // test ("evidence"); observations in data
  indicators: defineTable({
    key: v.string(),
    kind: v.string(),
    geo: v.string(),
    title: v.string(),
    ...mirror,
  })
    .index("by_key", ["key"])
    .index("by_published_geo", ["published", "geo"])
    .index("by_syncRun", ["syncRun"])
    .searchIndex("search", {
      searchField: "searchText",
      filterFields: ["published", "kind", "geo"],
    }),

  // the text of every page the site publishes (its markdown copy,
  // site/agent_md.py), one row per section of at most ~3,500 characters,
  // synced after each build (convex_sync.py --pages). Paper pages are left
  // out: the papers table carries the same. Added 2026-11-09.
  pageDocs: defineTable({
    key: v.string(), // "<path>#<section>"
    path: v.string(),
    title: v.string(),
    ...mirror,
  })
    .index("by_key", ["key"])
    .index("by_path", ["path"])
    .index("by_syncRun", ["syncRun"])
    .searchIndex("search", {
      searchField: "searchText",
      filterFields: ["published"],
    }),

  // every link a published paper or news item answers to, normalised by
  // convex/lookup.ts: normLink() (scripts/lookup.py: norm_link()), so
  // /api/lookup and the MCP tool `lookup` find an item by its URL, DOI or
  // arXiv id. Written by sync.ts with each record; public (the item's own
  // links, nothing else).
  itemLinks: defineTable({
    link: v.string(),
    table: v.union(v.literal("papers"), v.literal("articles")),
    key: v.string(),
  })
    .index("by_link", ["link"])
    .index("by_table_key", ["table", "key"]),

  // ---- curation decisions (private: never in the API, MCP or exports) ----
  // the latest publish in/out call for every collected paper and news item,
  // mirrored from research/scripts/assess.py and news/scripts/assess.py on
  // every sync. No scores, only the decision and its reason.
  decisions: defineTable({
    kind: v.union(v.literal("paper"), v.literal("article")),
    key: v.string(),
    title: v.string(),
    published: v.boolean(),
    decision: v.string(),
    modelDecision: v.optional(v.string()),
    screen: v.optional(v.string()),
    reason: v.optional(v.string()),
    basis: v.optional(v.string()),
    // debate questions the Claude screen says the record relates to
    screenQuestions: v.optional(v.array(v.string())),
    // Jev's own answers (convex/jev.ts): per-question scores, the questions
    // scoring >= 0.5, and the verdict. jevInScope/jevKind are from the first,
    // pre-debate screen and no longer written.
    jevScores: v.optional(v.any()),
    jevQuestions: v.optional(v.array(v.string())),
    jevScope: v.optional(v.string()),
    jevInScope: v.optional(v.number()),
    jevKind: v.optional(v.string()),
    jevVerdict: v.optional(v.string()),
    jevAt: v.optional(v.number()),
    decidedAt: v.number(),
    syncRun: v.string(),
  })
    .index("by_kind_key", ["kind", "key"])
    .index("by_kind_published", ["kind", "published"]),

  // every collected paper (published or held) as Jev sees it; private.
  // Writes go through convex/jev.ts so each new or changed paper is judged.
  screenPapers: defineTable({
    key: v.string(),
    title: v.string(),
    abstract: v.optional(v.string()),
    venue: v.optional(v.string()),
    syncRun: v.string(),
  }).index("by_key", ["key"]),

  // Jev as second reader on the debate coding (convex/jevCoding.ts); private.
  // every collected paper, coded for each of the five debate claims
  stancePapers: defineTable({
    key: v.string(),
    title: v.string(),
    abstract: v.optional(v.string()),
    venue: v.optional(v.string()),
    coded: v.optional(v.string()),
  }).index("by_key", ["key"]),
  // every collected paper with an abstract, for Clairic's data-point
  // extraction (convex/clairic.ts); results live in the clairic_* stores
  clairicPapers: defineTable({
    key: v.string(),
    abstract: v.string(),
    fingerprint: v.string(),
    status: v.union(v.literal("queued"), v.literal("done"), v.literal("error")),
    runId: v.optional(v.string()),
    points: v.optional(v.number()),
    accepted: v.optional(v.number()),
    error: v.optional(v.string()),
  }).index("by_key", ["key"]),
  // every coded researcher stance with its cited evidence as text
  stanceChecks: defineTable({
    ref: v.string(),
    authorId: v.string(),
    claimKey: v.string(),
    claim: v.string(),
    stance: v.string(),
    classified: v.string(),
    evidence: v.string(),
    checkedSig: v.optional(v.string()),
  }).index("by_ref", ["ref"]),
  // the living paper's evidence table; `strand` is never shown to Jev
  evidenceStudies: defineTable({
    studyId: v.string(),
    strand: v.string(),
    text: v.string(),
    checkedSig: v.optional(v.string()),
  }).index("by_studyId", ["studyId"]),
  // why experts disagree (convex/jevCoding.ts): every collected paper, coded
  // on the disagreement drivers, and every session-coded assumption's quote
  assumptionPapers: defineTable({
    key: v.string(),
    title: v.string(),
    abstract: v.optional(v.string()),
    venue: v.optional(v.string()),
    coded: v.optional(v.string()),
  }).index("by_key", ["key"]),
  // one table per debate question for Jev's reading of the main arguments
  // (convex/jevCoding.ts; Jevex indexes one table per question list)
  argumentPapers_productivity: argumentPaperTable,
  argumentPapers_jobs: argumentPaperTable,
  argumentPapers_inequality: argumentPaperTable,
  argumentPapers_pace: argumentPaperTable,
  argumentPapers_regulation: argumentPaperTable,
  assumptionChecks: defineTable({
    ref: v.string(),
    key: v.string(),
    driver: v.string(),
    value: v.string(),
    quote: v.string(),
    statement: v.string(),
    checkedSig: v.optional(v.string()),
  }).index("by_ref", ["ref"]),
  // every collected news item as Jev sees it (title, summary, outlet); private
  screenNews: defineTable({
    key: v.string(),
    title: v.string(),
    text: v.optional(v.string()),
    outlet: v.optional(v.string()),
    syncRun: v.string(),
  }).index("by_key", ["key"]),

  // one row each time a record's decision changes (append-only history)
  decisionLog: defineTable({
    kind: v.union(v.literal("paper"), v.literal("article")),
    key: v.string(),
    published: v.boolean(),
    decision: v.string(),
    modelDecision: v.optional(v.string()),
    screen: v.optional(v.string()),
    reason: v.optional(v.string()),
    at: v.number(),
    syncRun: v.string(),
  }).index("by_kind_key", ["kind", "key"]).index("by_at", ["at"]),

  // the downloadable CSV/JSON exports (exports.ts): one stored file each,
  // built from the published mirror only
  exports: defineTable({
    name: v.string(),
    contentType: v.string(),
    storageId: v.id("_storage"),
    rows: v.number(),
    bytes: v.number(),
    generatedAt: v.number(),
  }).index("by_name", ["name"]),

  syncRuns: defineTable({
    runId: v.string(),
    commit: v.optional(v.string()),
    startedAt: v.number(),
    finishedAt: v.optional(v.number()),
    counts: v.optional(v.any()),
  }).index("by_runId", ["runId"]),

  // ---- pipeline stores (private: the source of truth since 2026-10-20) ----
  // Every store the Python pipelines read and write lives here instead of in
  // files in git (scripts/store.py; Bob, 2026-10-20: "make sure nothing is
  // written to files, everything is in convex"). Stores keep the repo path
  // they had as their name (e.g. "research/data/papers.jsonl"). JSONL stores
  // are ordered rows, one JSON record per row; everything else (graph.json,
  // CSVs, markdown digests and briefings) is a text document, chunked to stay
  // under the document size limit. Rows carry scores, so these tables are
  // reachable only through the internal functions in store.ts (deploy key),
  // never through a public query, route, export or MCP tool.
  storeRows: defineTable({
    store: v.string(),
    pos: v.number(),
    // sha1 of the JSON line: lets a rewrite send only what changed
    hash: v.string(),
    json: v.string(),
  })
    .index("by_store_pos", ["store", "pos"])
    .index("by_store_hash", ["store", "hash"]),

  storeDocs: defineTable({
    name: v.string(),
    chunk: v.number(),
    text: v.string(),
  }).index("by_name_chunk", ["name", "chunk"]),

  // one row per store or document: size and last write, for freshness checks
  storeMeta: defineTable({
    store: v.string(),
    kind: v.union(v.literal("rows"), v.literal("doc")),
    count: v.number(),
    updatedAt: v.number(),
  }).index("by_store", ["store"]),

  // ---- Ask the guide (convex/ask.ts; private: never in the API, MCP or exports) ----
  // one embedding per published paper and news item, for the agent's retrieval.
  // Kept apart from the mirror rows, which the sync replaces wholesale.
  askEmbeddings: defineTable({
    kind: v.union(v.literal("paper"), v.literal("news"), v.literal("page"), v.literal("indicator")),
    key: v.string(),
    hash: v.string(),
    embedding: v.array(v.float64()),
  })
    .index("by_kind_key", ["kind", "key"])
    .vectorIndex("by_embedding", { vectorField: "embedding", dimensions: 1536, filterFields: ["kind"] }),

  // every question asked and how it was answered, kept indefinitely (Bob,
  // 2026-10-21). No IP, no caller id: only the question and the answer.
  asks: defineTable({
    question: v.string(),
    threadId: v.optional(v.string()),
    turn: v.number(),
    page: v.optional(v.string()),
    outcome: v.string(),
    answer: v.optional(v.string()),
    // the model's text before citations were checked, when it differs
    rawAnswer: v.optional(v.string()),
    // the numbered sources shown under the answer (JSON), for cache replays
    sourcesJson: v.optional(v.string()),
    // the tables and charts shown with the answer (JSON), for cache replays
    figuresJson: v.optional(v.string()),
    debateQuestions: v.optional(v.array(v.string())),
    cited: v.optional(v.array(v.string())),
    dropped: v.optional(v.array(v.string())),
    // tool failures during the answer (e.g. the search was unavailable)
    errors: v.optional(v.array(v.string())),
    retrieved: v.optional(v.array(v.string())),
    model: v.optional(v.string()),
    inputTokens: v.optional(v.number()),
    outputTokens: v.optional(v.number()),
    costUsd: v.optional(v.number()),
    latencyMs: v.optional(v.number()),
    firstTextMs: v.optional(v.number()),
    cached: v.optional(v.boolean()),
    helpful: v.optional(v.boolean()),
    eval: v.optional(v.string()),
    at: v.number(),
  })
    .index("by_threadId", ["threadId"])
    .index("by_at", ["at"]),

  // one row per UTC day: answers given and dollars spent (the daily budget)
  askBudget: defineTable({
    day: v.string(),
    answers: v.number(),
    costUsd: v.number(),
  }).index("by_day", ["day"]),

  // identical first questions within 24 h are answered from here
  askCache: defineTable({
    hash: v.string(),
    askId: v.id("asks"),
    at: v.number(),
  }).index("by_hash", ["hash"]),

  // ---- newsletter (private: never exported, never in the API or MCP) ----
  subscribers: defineTable({
    email: v.string(),
    status: v.union(
      v.literal("pending"),
      v.literal("confirmed"),
      v.literal("unsubscribed"),
      v.literal("bounced"),
      v.literal("complained"),
    ),
    confirmToken: v.string(),
    unsubToken: v.string(),
    createdAt: v.number(),
    confirmedAt: v.optional(v.number()),
    unsubscribedAt: v.optional(v.number()),
    lastConfirmSentAt: v.optional(v.number()),
  })
    .index("by_email", ["email"])
    .index("by_confirmToken", ["confirmToken"])
    .index("by_unsubToken", ["unsubToken"])
    .index("by_status", ["status"]),

  // one issue per ISO week; sent only after an explicit approve call
  issues: defineTable({
    week: v.string(),
    subject: v.string(),
    html: v.string(),
    text: v.string(),
    webUrl: v.optional(v.string()),
    status: v.union(v.literal("draft"), v.literal("sending"), v.literal("sent")),
    createdAt: v.number(),
    updatedAt: v.number(),
    approvedAt: v.optional(v.number()),
    sentAt: v.optional(v.number()),
    recipients: v.optional(v.number()),
    notifiedAt: v.optional(v.number()),     // review email sent to the owner
  }).index("by_week", ["week"]),

  // the day's drafted posts for X, mailed to the owner once a day (xPosts.ts);
  // private, never posted from here: the owner presses Post on X himself
  xDrafts: defineTable({
    date: v.string(),
    drafts: v.array(v.object({
      slot: v.string(), key: v.string(), title: v.string(), text: v.string(), url: v.string(),
    })),
    createdAt: v.number(),
    updatedAt: v.number(),
    mailedAt: v.optional(v.number()),
  }).index("by_date", ["date"]),

  // which subscriber got which issue (dedupe + bounce handling)
  deliveries: defineTable({
    issueWeek: v.string(),
    subscriberId: v.id("subscribers"),
    emailId: v.string(),
    kind: v.union(v.literal("issue"), v.literal("confirm")),
  })
    .index("by_emailId", ["emailId"])
    .index("by_issue_subscriber", ["issueWeek", "subscriberId"])
    .index("by_subscriber", ["subscriberId"]),

  // replies to the newsletter, captured from the Resend inbox (inbox.email.received)
  // or plain inbound email (email.received); private like the subscribers
  replies: defineTable({
    resendEmailId: v.string(),
    source: v.union(v.literal("inbox"), v.literal("inbound")),
    inboxId: v.optional(v.string()),
    threadId: v.optional(v.string()),
    from: v.string(),                         // the sender's address
    fromName: v.optional(v.string()),
    to: v.array(v.string()),
    subject: v.string(),
    messageId: v.optional(v.string()),
    text: v.optional(v.string()),             // body as text, filled by fetchReplyBody
    snippet: v.optional(v.string()),          // the new part, without the quoted issue
    subscriberId: v.optional(v.id("subscribers")),
    issueWeek: v.optional(v.string()),        // the last issue that subscriber was sent
    receivedAt: v.number(),
    seenAt: v.optional(v.number()),
    notifiedAt: v.optional(v.number()),     // forwarded to the owner by email
  })
    .index("by_resendEmailId", ["resendEmailId"])
    .index("by_receivedAt", ["receivedAt"]),

  // newsletters the project subscribes to at sources@ (convex/sources.ts): one
  // row per email, for dedupe and status; the links themselves go to the
  // pipeline store research/data/inbox_mails.jsonl
  sourceMails: defineTable({
    resendEmailId: v.string(),
    inboxId: v.optional(v.string()),
    threadId: v.optional(v.string()),
    from: v.string(),
    fromName: v.optional(v.string()),
    subject: v.string(),
    status: v.union(v.literal("new"), v.literal("read"), v.literal("no_body")),
    kind: v.optional(v.union(v.literal("issue"), v.literal("confirmation"))),
    links: v.optional(v.number()),
    confirmed: v.optional(v.boolean()),
    receivedAt: v.number(),
  })
    .index("by_resendEmailId", ["resendEmailId"])
    .index("by_receivedAt", ["receivedAt"]),
});
