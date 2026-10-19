// Weekly newsletter on the Resend component.
//
// Subscribers are private: no public query reads this table, nothing exports
// it. Signup is double opt-in; every email carries a one-click unsubscribe.
// An issue is assembled as a draft (POST /newsletter/issues) and goes out only
// when someone calls the approve route (POST /newsletter/issues/send) — a sent
// email can't be recalled, so sending is never a side effect of a sync.
//
// Needs, on the Convex deployment: RESEND_API_KEY, NEWSLETTER_FROM
// ("AI & the Economy <briefing@your-domain>"), RESEND_WEBHOOK_SECRET for
// bounce handling, and RESEND_TEST_MODE=false to mail real addresses.
import { v } from "convex/values";
import { Resend, vOnEmailEventArgs } from "@convex-dev/resend";
import { RateLimiter, HOUR, MINUTE } from "@convex-dev/rate-limiter";
import { components, internal } from "./_generated/api";
import { internalMutation, internalQuery, type MutationCtx } from "./_generated/server";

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

const backendUrl = () => (process.env.CONVEX_SITE_URL || "").replace(/\/$/, "");
const siteUrl = () =>
  (process.env.SITE_URL || "https://bob-rietveld.github.io/wemustactnow").replace(/\/$/, "");
const sendingEnabled = () => Boolean(process.env.RESEND_API_KEY && process.env.NEWSLETTER_FROM);

function token() {
  const b = new Uint8Array(24);
  crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

const unsubUrl = (t: string) => `${backendUrl()}/newsletter/unsubscribe?token=${t}`;

function listHeaders(unsubToken: string) {
  return [
    { name: "List-Unsubscribe", value: `<${unsubUrl(unsubToken)}>` },
    { name: "List-Unsubscribe-Post", value: "List-Unsubscribe=One-Click" },
  ];
}

async function sendConfirmation(ctx: MutationCtx, sub: { _id: any; email: string; confirmToken: string; unsubToken: string }) {
  if (!sendingEnabled()) {
    console.log("newsletter: sending not configured, confirmation not sent");
    return;
  }
  const link = `${backendUrl()}/newsletter/confirm?token=${sub.confirmToken}`;
  const emailId = await resend.sendEmail(ctx, {
    from: process.env.NEWSLETTER_FROM!,
    to: sub.email,
    subject: "Confirm your subscription to AI & the Economy",
    html:
      `<p>Someone (hopefully you) asked to receive the weekly AI &amp; the Economy briefing ` +
      `from <a href="${siteUrl()}/">${siteUrl().replace(/^https?:\/\//, "")}</a>.</p>` +
      `<p><a href="${link}">Confirm your subscription</a></p>` +
      `<p>If this wasn't you, ignore this email and nothing will be sent.</p>`,
    text:
      `Someone (hopefully you) asked to receive the weekly AI & the Economy briefing.\n\n` +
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
    return { status: "draft", changed: true };
  },
});

// The approval step. Only POST /newsletter/issues/send (bearer secret) calls it.
export const approveIssue = internalMutation({
  args: { week: v.string() },
  handler: async (ctx, { week }) => {
    if (!sendingEnabled()) throw new Error("sending is not configured (RESEND_API_KEY, NEWSLETTER_FROM)");
    const issue = await ctx.db.query("issues").withIndex("by_week", (q) => q.eq("week", week)).unique();
    if (!issue) throw new Error(`no issue for ${week}`);
    if (issue.status !== "draft") return { status: issue.status };
    await ctx.db.patch(issue._id, { status: "sending", approvedAt: Date.now(), recipients: 0 });
    await ctx.scheduler.runAfter(0, internal.newsletter.sendBatch, { week, cursor: null });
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
    await ctx.db.patch(issue._id, { recipients: (issue.recipients ?? 0) + sent });
    if (page.isDone) {
      await ctx.db.patch(issue._id, { status: "sent", sentAt: Date.now() });
    } else {
      await ctx.scheduler.runAfter(0, internal.newsletter.sendBatch, { week, cursor: page.continueCursor });
    }
  },
});

export const handleEmailEvent = internalMutation({
  args: vOnEmailEventArgs,
  handler: async (ctx, { id, event }) => {
    const status =
      event.type === "email.bounced" ? "bounced" :
      event.type === "email.complained" ? "complained" : null;
    if (!status) return;
    const delivery = await ctx.db.query("deliveries")
      .withIndex("by_emailId", (q) => q.eq("emailId", id)).first();
    if (delivery) await ctx.db.patch(delivery.subscriberId, { status });
  },
});

// For the routine's status check: counts only, never addresses.
export const overview = internalQuery({
  args: {},
  handler: async (ctx) => {
    const counts: Record<string, number> = {};
    for await (const s of ctx.db.query("subscribers")) counts[s.status] = (counts[s.status] ?? 0) + 1;
    const issues = (await ctx.db.query("issues").order("desc").take(5)).map((i) => ({
      week: i.week, subject: i.subject, status: i.status, recipients: i.recipients ?? 0,
      webUrl: i.webUrl ?? null,
    }));
    return { sending_configured: sendingEnabled(), subscribers: counts, issues };
  },
});
