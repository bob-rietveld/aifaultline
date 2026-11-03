// Weekly newsletter on the Resend component.
//
// Subscribers are private: no public query reads this table, nothing exports
// it. Signup is double opt-in; every email carries a one-click unsubscribe.
// An issue is assembled as a draft (POST /newsletter/issues, by
// scripts/newsletter_issue.py after every deploy of main) and goes out only
// when the owner approves it: on the review page that the Sunday cron mails
// to NEWSLETTER_OWNER_EMAIL, or with POST /newsletter/issues/send. A sent
// email can't be recalled, so sending is never a side effect of a sync.
//
// Replies: the issue goes out from (or with Reply-To) an address that is a
// Resend inbox; Resend posts inbox.email.received (or email.received) to
// /resend-webhook, recordReply stores it in the private `replies` table and
// fetchReplyBody adds the text. The owner sees them on the review page and in
// GET /newsletter/replies.
//
// Activity (PostHog, Activity Schema, no addresses): approved_newsletter_issue,
// sent_newsletter_issue, delivered_newsletter, opened_newsletter,
// clicked_newsletter_link, bounced_newsletter, complained_newsletter,
// replied_newsletter; signup, confirm and unsubscribe are logged in http.ts.
//
// Needs, on the Convex deployment: RESEND_API_KEY, NEWSLETTER_FROM
// ("AI Fault Line <briefing@aifaultline.com>"), RESEND_WEBHOOK_SECRET,
// RESEND_TEST_MODE=false to mail real addresses, NEWSLETTER_OWNER_EMAIL for
// the review email, optionally NEWSLETTER_REPLY_TO.
import { v } from "convex/values";
import { Resend, vOnEmailEventArgs } from "@convex-dev/resend";
import { RateLimiter, HOUR, MINUTE } from "@convex-dev/rate-limiter";
import { components, internal } from "./_generated/api";
import {
  internalAction, internalMutation, internalQuery, type MutationCtx,
} from "./_generated/server";
import type { Id } from "./_generated/dataModel";
import { anonId, trackServer } from "./analytics";

export const resend: Resend = new Resend(components.resend, {
  testMode: process.env.RESEND_TEST_MODE !== "false",
  onEmailEvent: internal.newsletter.handleEmailEvent,
});

const limiter = new RateLimiter(components.rateLimiter, {
  subscribeGlobal: { kind: "token bucket", rate: 200, period: HOUR, capacity: 50 },
  subscribeByClient: { kind: "token bucket", rate: 5, period: HOUR, capacity: 3 },
  resendConfirm: { kind: "fixed window", rate: 1, period: 10 * MINUTE },
});

const BATCH = 100;
const EMAIL_RX = /^[^\s@<>()",;:]+@[^\s@<>()",;:]+\.[a-z]{2,}$/i;

export const backendUrl = () => (process.env.CONVEX_SITE_URL || "").replace(/\/$/, "");
export const siteUrl = () =>
  (process.env.SITE_URL || "https://aifaultline.com").replace(/\/$/, "");
export const sendingEnabled = () => Boolean(process.env.RESEND_API_KEY && process.env.NEWSLETTER_FROM);
const replyTo = () => {
  const r = process.env.NEWSLETTER_REPLY_TO;
  return r ? [r] : undefined;
};

function token() {
  const b = new Uint8Array(24);
  crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

/** ISO week of a date, "2026-W44". */
export function isoWeek(d = new Date()) {
  const t = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  const day = t.getUTCDay() || 7;
  t.setUTCDate(t.getUTCDate() + 4 - day);
  const y = t.getUTCFullYear();
  const w = Math.ceil(((t.getTime() - Date.UTC(y, 0, 1)) / 86400000 + 1) / 7);
  return `${y}-W${String(w).padStart(2, "0")}`;
}

/** The review page's token for one week: HMAC of the week with SYNC_SECRET. */
export async function reviewToken(week: string) {
  const secret = process.env.SYNC_SECRET;
  if (!secret) return "";
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = new Uint8Array(await crypto.subtle.sign("HMAC", key,
    new TextEncoder().encode(`newsletter-review:${week}`)));
  return Array.from(sig.slice(0, 20), (b) => b.toString(16).padStart(2, "0")).join("");
}

export const reviewUrl = async (week: string) =>
  `${backendUrl()}/newsletter/review?week=${week}&token=${await reviewToken(week)}`;

const unsubUrl = (t: string) => `${backendUrl()}/newsletter/unsubscribe?token=${t}`;
const subjectId = (id: Id<"subscribers">) => anonId("sub", id);

function listHeaders(unsubToken: string) {
  return [
    { name: "List-Unsubscribe", value: `<${unsubUrl(unsubToken)}>` },
    { name: "List-Unsubscribe-Post", value: "List-Unsubscribe=One-Click" },
  ];
}

export const esc = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

// The short transactional emails (confirm, owner review) in the issue's look:
// white canvas, Midnight Ink, Frost hairline, one Indigo button.
const FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif";
export function shell(inner: string) {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8">` +
    `<meta name="viewport" content="width=device-width,initial-scale=1"></head>` +
    `<body style="margin:0;padding:40px 16px;background:#ffffff">` +
    `<div style="max-width:560px;margin:0 auto;font:400 16px/25px ${FONT};color:#061b31">` +
    `<div style="padding:0 0 20px;margin:0 0 24px;border-bottom:1px solid #e5edf5">` +
    `<span style="display:inline-block;width:20px;height:2px;background:#533afd;vertical-align:middle;margin-right:8px"></span>` +
    `<a href="${siteUrl()}/" style="font-weight:600;color:#061b31;text-decoration:none">AI Fault Line</a></div>` +
    inner + `</div></body></html>`;
}
export const button = (href: string, label: string) =>
  `<p style="margin:24px 0"><a href="${href}" style="display:inline-block;padding:10px 18px;background:#533afd;` +
  `color:#ffffff;border-radius:4px;text-decoration:none;font-weight:500;font-size:14px">${label}</a></p>`;
export const small = (html: string) => `<p style="font-size:12px;line-height:18px;color:#50617a">${html}</p>`;

async function sendConfirmation(ctx: MutationCtx, sub: { _id: any; email: string; confirmToken: string; unsubToken: string }) {
  if (!sendingEnabled()) {
    console.log("newsletter: sending not configured, confirmation not sent");
    return;
  }
  const link = `${backendUrl()}/newsletter/confirm?token=${sub.confirmToken}`;
  const site = siteUrl().replace(/^https?:\/\//, "");
  const emailId = await resend.sendEmail(ctx, {
    from: process.env.NEWSLETTER_FROM!,
    to: sub.email,
    subject: "Confirm your subscription to AI Fault Line",
    html: shell(
      `<p style="font-size:22px;line-height:28px;font-weight:300;margin:0 0 12px">One click to confirm</p>` +
      `<p>Someone (hopefully you) asked for the weekly AI Fault Line email from ` +
      `<a href="${siteUrl()}/" style="color:#533afd">${site}</a>: five papers, five news stories ` +
      `and five sources from the week, every Sunday or Monday.</p>` +
      button(link, "Confirm my subscription") +
      small("If this wasn't you, ignore this email and nothing will be sent."),
    ),
    text:
      `Someone (hopefully you) asked for the weekly AI Fault Line email from ${site}.\n\n` +
      `Confirm: ${link}\n\nIf this wasn't you, ignore this email and nothing will be sent.\n`,
    headers: listHeaders(sub.unsubToken),
  });
  await ctx.db.insert("deliveries", {
    issueWeek: "confirm", subscriberId: sub._id, emailId, kind: "confirm",
  });
}

// Returns the same answer whatever the address's state, so the form can't be
// used to find out who is subscribed.
export const subscribe = internalMutation({
  args: { email: v.string(), client: v.string() },
  handler: async (ctx, { email, client }) => {
    const addr = email.trim().toLowerCase();
    if (addr.length > 254 || !EMAIL_RX.test(addr)) return { ok: false, error: "invalid_email" };
    // per-client only when the request carried a client address; otherwise every
    // visitor would share one bucket
    if (client !== "unknown") {
      const perClient = await limiter.limit(ctx, "subscribeByClient", { key: client });
      if (!perClient.ok) return { ok: false, error: "rate_limited" };
    }
    const global = await limiter.limit(ctx, "subscribeGlobal");
    if (!global.ok) return { ok: false, error: "rate_limited" };

    const now = Date.now();
    const existing = await ctx.db.query("subscribers")
      .withIndex("by_email", (q) => q.eq("email", addr)).unique();
    if (existing?.status === "confirmed") return { ok: true };
    if (existing && (existing.status === "bounced" || existing.status === "complained")) {
      return { ok: true }; // never re-mail an address that bounced or complained
    }
    if (existing) {
      const again = await limiter.limit(ctx, "resendConfirm", { key: addr });
      if (!again.ok) return { ok: true };
      const fresh = { ...existing, status: "pending" as const, confirmToken: token(), lastConfirmSentAt: now };
      await ctx.db.patch(existing._id, {
        status: fresh.status, confirmToken: fresh.confirmToken, lastConfirmSentAt: now,
      });
      await sendConfirmation(ctx, fresh);
      return { ok: true };
    }
    const doc = {
      email: addr, status: "pending" as const, confirmToken: token(), unsubToken: token(),
      createdAt: now, lastConfirmSentAt: now,
    };
    const id = await ctx.db.insert("subscribers", doc);
    await sendConfirmation(ctx, { _id: id, ...doc });
    return { ok: true };
  },
});

export const confirm = internalMutation({
  args: { token: v.string() },
  handler: async (ctx, { token: t }) => {
    if (!t) return false;
    const sub = await ctx.db.query("subscribers")
      .withIndex("by_confirmToken", (q) => q.eq("confirmToken", t)).unique();
    if (!sub || sub.status === "bounced" || sub.status === "complained") return false;
    if (sub.status !== "confirmed") {
      await ctx.db.patch(sub._id, { status: "confirmed", confirmedAt: Date.now() });
    }
    return true;
  },
});

export const unsubscribe = internalMutation({
  args: { token: v.string() },
  handler: async (ctx, { token: t }) => {
    if (!t) return false;
    const sub = await ctx.db.query("subscribers")
      .withIndex("by_unsubToken", (q) => q.eq("unsubToken", t)).unique();
    if (!sub) return false;
    if (sub.status === "pending" || sub.status === "confirmed") {
      await ctx.db.patch(sub._id, { status: "unsubscribed", unsubscribedAt: Date.now() });
    }
    return true;
  },
});

export const upsertIssue = internalMutation({
  args: {
    week: v.string(), subject: v.string(), html: v.string(), text: v.string(),
    webUrl: v.optional(v.string()),
  },
  handler: async (ctx, args) => {
    if (!/^\d{4}-W\d{2}$/.test(args.week)) throw new Error("week must look like 2026-W43");
    if (!args.html.includes("{{unsubscribe_url}}") || !args.text.includes("{{unsubscribe_url}}")) {
      throw new Error("issue html and text must both contain {{unsubscribe_url}}");
    }
    const now = Date.now();
    const existing = await ctx.db.query("issues")
      .withIndex("by_week", (q) => q.eq("week", args.week)).unique();
    if (existing && existing.status !== "draft") return { status: existing.status, changed: false };
    if (existing) {
      await ctx.db.patch(existing._id, { ...args, updatedAt: now });
      return { status: "draft", changed: true };
    }
    await ctx.db.insert("issues", { ...args, status: "draft", createdAt: now, updatedAt: now });
    await trackServer(ctx, "newsletter", await anonId("issue", args.week), [{
      activity: "drafted_newsletter_issue", features: { week: args.week } }]);
    return { status: "draft", changed: true };
  },
});

// The approval step. Only the review page's POST (week token) and
// POST /newsletter/issues/send (bearer secret) call it.
export const approveIssue = internalMutation({
  args: { week: v.string(), via: v.optional(v.string()) },
  handler: async (ctx, { week, via }) => {
    if (!sendingEnabled()) throw new Error("sending is not configured (RESEND_API_KEY, NEWSLETTER_FROM)");
    const issue = await ctx.db.query("issues").withIndex("by_week", (q) => q.eq("week", week)).unique();
    if (!issue) throw new Error(`no issue for ${week}`);
    if (issue.status !== "draft") return { status: issue.status, recipients: issue.recipients ?? 0 };
    await ctx.db.patch(issue._id, { status: "sending", approvedAt: Date.now(), recipients: 0 });
    await ctx.scheduler.runAfter(0, internal.newsletter.sendBatch, { week, cursor: null });
    await trackServer(ctx, "newsletter", await anonId("issue", week), [{
      activity: "approved_newsletter_issue", features: { week, via: via ?? "api" } }]);
    return { status: "sending" };
  },
});

export const sendBatch = internalMutation({
  args: { week: v.string(), cursor: v.union(v.string(), v.null()) },
  handler: async (ctx, { week, cursor }) => {
    const issue = await ctx.db.query("issues").withIndex("by_week", (q) => q.eq("week", week)).unique();
    if (!issue || issue.status !== "sending") return;
    const page = await ctx.db.query("subscribers")
      .withIndex("by_status", (q) => q.eq("status", "confirmed"))
      .paginate({ numItems: BATCH, cursor });
    let sent = 0;
    for (const sub of page.page) {
      const done = await ctx.db.query("deliveries")
        .withIndex("by_issue_subscriber", (q) => q.eq("issueWeek", week).eq("subscriberId", sub._id))
        .first();
      if (done) continue;
      const u = unsubUrl(sub.unsubToken);
      let emailId;
      try {
        emailId = await resend.sendEmail(ctx, {
          from: process.env.NEWSLETTER_FROM!,
          to: sub.email,
          subject: issue.subject,
          html: issue.html.replaceAll("{{unsubscribe_url}}", u),
          text: issue.text.replaceAll("{{unsubscribe_url}}", u),
          replyTo: replyTo(),
          headers: listHeaders(sub.unsubToken),
          idempotencyKey: `issue:${week}:${sub._id}`,
        });
      } catch (e) {
        // one bad address (or test mode refusing a real one) must not stall the issue
        console.error(`newsletter: could not enqueue ${week} for ${sub._id}`, e);
        continue;
      }
      await ctx.db.insert("deliveries", { issueWeek: week, subscriberId: sub._id, emailId, kind: "issue" });
      sent++;
    }
    const recipients = (issue.recipients ?? 0) + sent;
    await ctx.db.patch(issue._id, { recipients });
    if (page.isDone) {
      await ctx.db.patch(issue._id, { status: "sent", sentAt: Date.now() });
      await trackServer(ctx, "newsletter", await anonId("issue", week), [{
        activity: "sent_newsletter_issue", features: { week, recipients } }]);
    } else {
      await ctx.scheduler.runAfter(0, internal.newsletter.sendBatch, { week, cursor: page.continueCursor });
    }
  },
});

const EVENT_ACTIVITY: Record<string, string> = {
  "email.delivered": "delivered_newsletter",
  "email.opened": "opened_newsletter",
  "email.clicked": "clicked_newsletter_link",
  "email.bounced": "bounced_newsletter",
  "email.complained": "complained_newsletter",
  "email.sent": "sent_newsletter_email",
  "email.delivery_delayed": "delayed_newsletter_email",
  "email.failed": "failed_newsletter_email",
};

export const handleEmailEvent = internalMutation({
  args: vOnEmailEventArgs,
  handler: async (ctx, { id, event }) => {
    const delivery = await ctx.db.query("deliveries")
      .withIndex("by_emailId", (q) => q.eq("emailId", id)).first();
    if (!delivery) return;
    const status =
      event.type === "email.bounced" ? "bounced" :
      event.type === "email.complained" ? "complained" : null;
    if (status) await ctx.db.patch(delivery.subscriberId, { status });
    const activity = EVENT_ACTIVITY[event.type];
    if (!activity) return;
    const features: Record<string, unknown> = { week: delivery.issueWeek, email_kind: delivery.kind };
    let link = "";
    if (event.type === "email.clicked") {
      // the unsubscribe link carries the subscriber's token: log only that it was it
      const href = String((event.data as any).click?.link || "");
      link = href.includes("/newsletter/unsubscribe") ? "unsubscribe" : href.split("?")[0].slice(0, 300);
      features.target = link;
    }
    await trackServer(ctx, "subscriber", await subjectId(delivery.subscriberId), [{ activity, features, link }]);
  },
});

export const cleanupResend = internalMutation({
  args: {},
  handler: async (ctx) => {
    const DAY = 24 * 60 * 60 * 1000;
    await ctx.scheduler.runAfter(0, components.resend.lib.cleanupOldEmails, { olderThan: 30 * DAY });
    await ctx.scheduler.runAfter(0, components.resend.lib.cleanupAbandonedEmails, { olderThan: 60 * DAY });
  },
});

// ---------------------------------------------------------------- owner review

/** Sunday evening: mail the owner this week's draft with a link to approve it. */
export const notifyOwner = internalMutation({
  args: { week: v.optional(v.string()), force: v.optional(v.boolean()) },
  handler: async (ctx, { week, force }) => {
    const owner = process.env.NEWSLETTER_OWNER_EMAIL;
    if (!owner || !sendingEnabled()) return { notified: false, reason: "NEWSLETTER_OWNER_EMAIL or sending not configured" };
    const w = week ?? isoWeek();
    const issue = await ctx.db.query("issues").withIndex("by_week", (q) => q.eq("week", w)).unique();
    if (!issue || issue.status !== "draft") return { notified: false, reason: `no draft for ${w}` };
    if (issue.notifiedAt && !force) return { notified: false, reason: "already notified" };
    let confirmed = 0;
    for await (const _ of ctx.db.query("subscribers").withIndex("by_status", (q) => q.eq("status", "confirmed"))) confirmed++;
    const newReplies = (await ctx.db.query("replies").withIndex("by_receivedAt").order("desc").take(50))
      .filter((r) => !r.seenAt).length;
    const url = await reviewUrl(w);
    const note =
      `<p style="font-size:22px;line-height:28px;font-weight:300;margin:0 0 12px">This week's issue is ready</p>` +
      `<p>“${esc(issue.subject)}” goes to <b>${confirmed}</b> confirmed subscriber${confirmed === 1 ? "" : "s"} ` +
      `once you approve it. Nothing is sent until then.` +
      (newReplies ? ` There ${newReplies === 1 ? "is 1 new reply" : `are ${newReplies} new replies`} on the review page.` : "") +
      `</p>` + button(url, "Review and send") +
      small("The link works only for this week's issue. The draft below updates with every daily run until you send it.");
    await resend.sendEmail(ctx, {
      from: process.env.NEWSLETTER_FROM!,
      to: owner,
      subject: `Review: ${issue.subject}`,
      html: shell(note) + `<hr style="border:none;border-top:1px solid #e5edf5;margin:0">` +
        issue.html.replaceAll("{{unsubscribe_url}}", "#"),
      text: `This week's issue is ready (${confirmed} confirmed subscribers). Review and send: ${url}\n\n` +
        issue.text.replaceAll("{{unsubscribe_url}}", "#"),
    });
    await ctx.db.patch(issue._id, { notifiedAt: Date.now() });
    await trackServer(ctx, "newsletter", await anonId("issue", w), [{
      activity: "sent_newsletter_review", features: { week: w, confirmed, unseen_replies: newReplies } }]);
    return { notified: true, week: w };
  },
});

export const reviewData = internalQuery({
  args: { week: v.string() },
  handler: async (ctx, { week }) => {
    const issue = await ctx.db.query("issues").withIndex("by_week", (q) => q.eq("week", week)).unique();
    let confirmed = 0;
    for await (const _ of ctx.db.query("subscribers").withIndex("by_status", (q) => q.eq("status", "confirmed"))) confirmed++;
    const replies = (await ctx.db.query("replies").withIndex("by_receivedAt").order("desc").take(30))
      .map((r) => ({ id: r._id, from: r.from, fromName: r.fromName ?? "", subject: r.subject,
        snippet: r.snippet ?? r.text ?? "", issueWeek: r.issueWeek ?? "", receivedAt: r.receivedAt,
        seen: Boolean(r.seenAt) }));
    return {
      issue: issue && { week: issue.week, subject: issue.subject, html: issue.html, status: issue.status,
        updatedAt: issue.updatedAt, recipients: issue.recipients ?? 0, sentAt: issue.sentAt ?? null },
      confirmed, sendingConfigured: sendingEnabled(),
      testMode: process.env.RESEND_TEST_MODE !== "false", replies,
    };
  },
});

export const markRepliesSeen = internalMutation({
  args: { ids: v.array(v.id("replies")) },
  handler: async (ctx, { ids }) => {
    const now = Date.now();
    for (const id of ids) {
      const r = await ctx.db.get(id);
      if (r && !r.seenAt) await ctx.db.patch(id, { seenAt: now });
    }
  },
});

// ---------------------------------------------------------------- replies

export const addressOf = (s: string) => (s.match(/<([^>]+)>/)?.[1] ?? s).trim().toLowerCase();
export const nameOf = (s: string) => s.match(/^\s*"?([^"<]+?)"?\s*</)?.[1]?.trim();

/** The addresses replies arrive at: the sender and the reply-to. */
function replyAddresses() {
  return [process.env.NEWSLETTER_FROM, process.env.NEWSLETTER_REPLY_TO]
    .filter(Boolean).map((s) => addressOf(s!));
}

/** One inbound email from the Resend webhook (inbox.email.received or email.received). */
export const recordReply = internalMutation({
  args: {
    resendEmailId: v.string(), source: v.union(v.literal("inbox"), v.literal("inbound")),
    inboxId: v.optional(v.string()), threadId: v.optional(v.string()),
    from: v.string(), to: v.array(v.string()), subject: v.string(),
    messageId: v.optional(v.string()),
  },
  handler: async (ctx, a) => {
    const ours = replyAddresses();
    const to = a.to.map(addressOf);
    // the Resend account receives for other domains too: keep only mail to our addresses
    // (an inbox event is already scoped to an inbox; check it anyway when we know ours)
    if (ours.length && !to.some((t) => ours.includes(t) || ours.some((o) => o.split("@")[1] === t.split("@")[1]))) {
      return { stored: false, reason: "not addressed to the newsletter" };
    }
    const dupe = await ctx.db.query("replies")
      .withIndex("by_resendEmailId", (q) => q.eq("resendEmailId", a.resendEmailId)).first();
    if (dupe) return { stored: false, reason: "duplicate" };
    const from = addressOf(a.from);
    const sub = await ctx.db.query("subscribers").withIndex("by_email", (q) => q.eq("email", from)).unique();
    let issueWeek: string | undefined;
    if (sub) {
      const last = (await ctx.db.query("deliveries").withIndex("by_subscriber", (q) => q.eq("subscriberId", sub._id))
        .order("desc").take(20)).find((d) => d.kind === "issue");
      issueWeek = last?.issueWeek;
    }
    const id = await ctx.db.insert("replies", {
      ...a, from, fromName: nameOf(a.from), to, subscriberId: sub?._id, issueWeek, receivedAt: Date.now(),
    });
    await ctx.scheduler.runAfter(0, internal.newsletter.fetchReplyBody, { id });
    await trackServer(ctx, "subscriber", sub ? await subjectId(sub._id) : await anonId("sender", from), [{
      activity: "replied_newsletter",
      features: { week: issueWeek ?? "", subscriber: Boolean(sub), source: a.source } }]);
    return { stored: true };
  },
});

/** Strip the quoted issue under a reply ("On … wrote:", "> …"). */
function newPart(text: string) {
  const lines = text.replace(/\r/g, "").split("\n");
  const out: string[] = [];
  for (const line of lines) {
    if (/^\s*>/.test(line) || /^On .+wrote:\s*$/.test(line) || /^-{2,}\s*Original Message/i.test(line)
      || /^Op .+schreef.*:\s*$/.test(line) || /^From: /.test(line)) break;
    out.push(line);
  }
  return out.join("\n").trim().slice(0, 2000);
}

const htmlToText = (h: string) => h
  .replace(/<(style|script)[\s\S]*?<\/\1>/gi, "")
  .replace(/<br\s*\/?>|<\/p>|<\/div>/gi, "\n").replace(/<[^>]+>/g, "")
  .replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
  .replace(/\n{3,}/g, "\n\n").trim();

export const fetchReplyBody = internalAction({
  args: { id: v.id("replies") },
  handler: async (ctx, { id }) => {
    const r = await ctx.runQuery(internal.newsletter.getReply, { id });
    const key = process.env.RESEND_API_KEY;
    if (!r || !key) return;
    const urls = [
      r.inboxId && r.threadId &&
        `https://api.resend.com/inboxes/${r.inboxId}/threads/${r.threadId}/emails/${r.resendEmailId}`,
      `https://api.resend.com/emails/receiving/${r.resendEmailId}`,
    ].filter(Boolean) as string[];
    for (const url of urls) {
      const res = await fetch(url, { headers: { Authorization: `Bearer ${key}` } });
      if (!res.ok) continue;
      const d: any = await res.json();
      const text = String(d.text || (d.html ? htmlToText(String(d.html)) : "")).slice(0, 20000);
      if (!text) continue;
      await ctx.runMutation(internal.newsletter.setReplyBody, { id, text, snippet: newPart(text) });
      await ctx.runMutation(internal.newsletter.notifyReply, { id });
      return;
    }
    console.warn(`newsletter: no body for reply ${r.resendEmailId}`);
    await ctx.runMutation(internal.newsletter.notifyReply, { id });
  },
});

export const getReply = internalQuery({
  args: { id: v.id("replies") },
  handler: (ctx, { id }) => ctx.db.get(id),
});

export const setReplyBody = internalMutation({
  args: { id: v.id("replies"), text: v.string(), snippet: v.string() },
  handler: async (ctx, { id, text, snippet }) => {
    await ctx.db.patch(id, { text, snippet });
    const r = await ctx.db.get(id);
    // the reply's size and shape, never its text or address
    await trackServer(ctx, "subscriber", r?.subscriberId ? await subjectId(r.subscriberId) : await anonId("sender", r?.from ?? ""), [{
      activity: "read_newsletter_reply",
      features: { week: r?.issueWeek ?? "", subscriber: Boolean(r?.subscriberId),
        chars: snippet.length, words: snippet.split(/\s+/).filter(Boolean).length } }]);
  },
});

/** Email the owner each reply as it arrives (Reply-To the sender, so answering
 * from the notification reaches the reader). Once per reply. */
export const notifyReply = internalMutation({
  args: { id: v.id("replies") },
  handler: async (ctx, { id }) => {
    const owner = process.env.NEWSLETTER_OWNER_EMAIL;
    const r = await ctx.db.get(id);
    if (!owner || !sendingEnabled() || !r || r.notifiedAt) return;
    const who = r.fromName ? `${r.fromName} <${r.from}>` : r.from;
    const body = r.snippet || r.text || "(no text could be read; see the inbox in Resend)";
    const week = isoWeek();
    await resend.sendEmail(ctx, {
      from: process.env.NEWSLETTER_FROM!,
      to: owner,
      replyTo: [r.from],
      subject: `Reply from ${r.fromName || r.from}: ${r.subject}`.slice(0, 200),
      html: shell(
        `<p style="font-size:12px;line-height:16px;color:#50617a;margin:0 0 4px">` +
        `${esc(r.subscriberId ? "Subscriber" : "Not a subscriber")}` +
        `${r.issueWeek ? ` · reply to the ${esc(r.issueWeek)} issue` : ""}</p>` +
        `<p style="margin:0 0 12px"><b>${esc(who)}</b></p>` +
        `<div style="white-space:pre-wrap;border-top:1px solid #e5edf5;padding:12px 0">${esc(body)}</div>` +
        small(`Reply to this email to answer ${esc(r.from)} directly from your own address. ` +
          `The full thread is in the briefing@ inbox in Resend; all replies are on ` +
          `<a href="${await reviewUrl(week)}" style="color:#50617a">this week's review page</a>.`),
      ),
      text: `${who}${r.issueWeek ? ` (reply to ${r.issueWeek})` : ""}\n\n${body}\n\nAll replies: ${await reviewUrl(week)}\n`,
    });
    await ctx.db.patch(id, { notifiedAt: Date.now() });
    await trackServer(ctx, "newsletter", await anonId("reply", id), [{
      activity: "forwarded_newsletter_reply", features: { week: r.issueWeek ?? "", subscriber: Boolean(r.subscriberId) } }]);
  },
});

/** For the owner and the daily routine: replies, newest first (addresses included; secret route only). */
export const listReplies = internalQuery({
  args: { limit: v.optional(v.number()) },
  handler: async (ctx, { limit }) =>
    (await ctx.db.query("replies").withIndex("by_receivedAt").order("desc").take(Math.min(limit ?? 50, 200)))
      .map((r) => ({ from: r.from, fromName: r.fromName ?? null, subject: r.subject, snippet: r.snippet ?? null,
        issueWeek: r.issueWeek ?? null, subscriber: Boolean(r.subscriberId),
        receivedAt: new Date(r.receivedAt).toISOString(), seen: Boolean(r.seenAt) })),
});

// For the routine's status check: counts only, never addresses.
export const overview = internalQuery({
  args: {},
  handler: async (ctx) => {
    const counts: Record<string, number> = {};
    for await (const s of ctx.db.query("subscribers")) counts[s.status] = (counts[s.status] ?? 0) + 1;
    const issues = (await ctx.db.query("issues").order("desc").take(5)).map((i) => ({
      week: i.week, subject: i.subject, status: i.status, recipients: i.recipients ?? 0,
      webUrl: i.webUrl ?? null, notified: Boolean(i.notifiedAt),
    }));
    const recent = await ctx.db.query("replies").withIndex("by_receivedAt").order("desc").take(200);
    return {
      sending_configured: sendingEnabled(), test_mode: process.env.RESEND_TEST_MODE !== "false",
      owner_review: Boolean(process.env.NEWSLETTER_OWNER_EMAIL),
      subscribers: counts, issues,
      replies: { recent: recent.length, unseen: recent.filter((r) => !r.seenAt).length },
    };
  },
});
