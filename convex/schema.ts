// Convex backend for the field guide.
//
// Phase 1 (see /mnt/project-files/convex/backend-plan.md): the JSONL stores in
// git stay the source of truth and the Python pipelines keep collecting,
// enriching and deciding. scripts/convex_sync.py mirrors the *published*
// content into these tables after every push to main. Decision-model scores
// never leave the repo: the sync sends only what the site already shows.
//
// `published` is false for records that dropped out of the publish set since
// an earlier sync; they are kept (never deleted) but every public read filters
// on it.
import { defineSchema, defineTable } from "convex/server";
import { v } from "convex/values";

const mirror = {
  published: v.boolean(),
  syncRun: v.string(),
  // the display record exactly as the site renders it (no scores)
  data: v.any(),
  searchText: v.string(),
};

export default defineSchema({
  papers: defineTable({
    key: v.string(),
    slug: v.string(),
    title: v.string(),
    year: v.optional(v.number()),
    theme: v.optional(v.string()),
    ...mirror,
  })
    .index("by_key", ["key"])
    .index("by_slug", ["slug"])
    .index("by_published_year", ["published", "year"])
    .index("by_syncRun", ["syncRun"])
    .searchIndex("search", {
      searchField: "searchText",
      filterFields: ["published", "theme", "year"],
    }),

  // news articles and podcast episodes (kind: "article" | "podcast")
  articles: defineTable({
    key: v.string(),
    title: v.string(),
    kind: v.string(),
    topic: v.optional(v.string()),
    region: v.optional(v.string()),
    date: v.optional(v.string()),
    ...mirror,
  })
    .index("by_key", ["key"])
    .index("by_published_date", ["published", "date"])
    .index("by_syncRun", ["syncRun"])
    .searchIndex("search", {
      searchField: "searchText",
      filterFields: ["published", "kind", "topic", "region"],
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
    // Jev's own answers (convex/jev.ts), papers only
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
  }).index("by_kind_key", ["kind", "key"]),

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
  }).index("by_week", ["week"]),

  // which subscriber got which issue (dedupe + bounce handling)
  deliveries: defineTable({
    issueWeek: v.string(),
    subscriberId: v.id("subscribers"),
    emailId: v.string(),
    kind: v.union(v.literal("issue"), v.literal("confirm")),
  })
    .index("by_emailId", ["emailId"])
    .index("by_issue_subscriber", ["issueWeek", "subscriberId"]),
});
