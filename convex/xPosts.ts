// Daily drafts for X (Twitter), mailed to the owner (Bob, 2026-11-28).
//
// scripts/x_posts.py drafts up to two posts from the day's /today/ edition
// (the lead paper and the paper that reaches a different answer) after every
// deploy of main and sends them to POST /x/drafts. The first time a day's
// drafts arrive they are stored in the private `xDrafts` table and mailed to
// NEWSLETTER_OWNER_EMAIL, each with a "Post on X" button: an X intent link
// (x.com/intent/post?text=…) that opens X with the text filled in. The owner
// edits it if he likes and presses Post there. Nothing here talks to the X
// API or holds X credentials, so nothing is ever posted without that press.
// Later deploys the same day change nothing (one email a day).
//
// Off with the Convex env X_DRAFTS=0. Needs the newsletter's RESEND_API_KEY,
// NEWSLETTER_FROM and NEWSLETTER_OWNER_EMAIL.
// Activity (PostHog, no addresses): drafted_x_posts.
import { v } from "convex/values";
import { internalMutation } from "./_generated/server";
import { anonId, trackServer } from "./analytics";
import { button, esc, resend, sendingEnabled, shell, small } from "./newsletter";

export const vDraft = v.object({
  slot: v.string(),        // "lead" | "counter"
  key: v.string(),         // the paper's key
  title: v.string(),
  text: v.string(),        // the post, link included
  url: v.string(),         // the paper's page on the guide
});

export const intentUrl = (text: string) =>
  `https://x.com/intent/post?text=${encodeURIComponent(text)}`;

const LABEL: Record<string, string> = {
  lead: "Today's lead paper",
  counter: "Same question, a different answer",
};

const fmtDay = (d: string) =>
  new Date(`${d}T12:00:00Z`).toLocaleDateString("en-GB",
    { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

export function emailHtml(date: string, drafts: { slot: string; title: string; text: string; url: string }[]) {
  const posts = drafts.map((d) =>
    `<div style="border-top:1px solid #e5edf5;padding:16px 0 0;margin:16px 0 0">` +
    `<p style="font-size:12px;line-height:18px;color:#50617a;text-transform:uppercase;letter-spacing:.04em;margin:0 0 8px">` +
    `${esc(LABEL[d.slot] ?? d.slot)}</p>` +
    `<p style="white-space:pre-wrap;margin:0 0 4px">${esc(d.text)}</p>` +
    button(intentUrl(d.text), "Post on X") +
    small(`About: <a href="${esc(d.url)}" style="color:#50617a">${esc(d.title)}</a>`) +
    `</div>`).join("");
  return shell(
    `<p style="font-size:22px;line-height:28px;font-weight:300;margin:0 0 12px">Posts for X, ${fmtDay(date)}</p>` +
    `<p>Drafted from today's edition. “Post on X” opens X with the text filled in, ` +
    `in the account you are signed in to there. Edit it if you like; nothing is posted until you press Post.</p>` +
    posts,
  );
}

export function emailText(date: string, drafts: { slot: string; text: string }[]) {
  return `Posts for X, ${fmtDay(date)}. Nothing is posted until you press Post on X.\n\n` +
    drafts.map((d) => `${LABEL[d.slot] ?? d.slot}\n\n${d.text}\n\nPost on X: ${intentUrl(d.text)}\n`).join("\n");
}

export const saveDrafts = internalMutation({
  args: { date: v.string(), drafts: v.array(vDraft) },
  handler: async (ctx, { date, drafts }) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error("date must look like 2026-11-28");
    if (!drafts.length || drafts.length > 3) throw new Error("send 1 to 3 drafts");
    for (const d of drafts) {
      if (!/^https:\/\//.test(d.url) || !d.text.includes(d.url)) throw new Error("each draft must link its page");
    }
    if (process.env.X_DRAFTS === "0") return { mailed: false, reason: "X_DRAFTS=0" };
    const existing = await ctx.db.query("xDrafts").withIndex("by_date", (q) => q.eq("date", date)).unique();
    if (existing?.mailedAt) return { mailed: false, reason: "already mailed today" };
    const now = Date.now();
    const id = existing
      ? (await ctx.db.patch(existing._id, { drafts, updatedAt: now }), existing._id)
      : await ctx.db.insert("xDrafts", { date, drafts, createdAt: now, updatedAt: now });
    const owner = process.env.NEWSLETTER_OWNER_EMAIL;
    if (!owner || !sendingEnabled()) {
      return { mailed: false, reason: "NEWSLETTER_OWNER_EMAIL or sending not configured" };
    }
    await resend.sendEmail(ctx, {
      from: process.env.NEWSLETTER_FROM!,
      to: owner,
      subject: `Posts for X: ${drafts[0].title.slice(0, 80)}`,
      html: emailHtml(date, drafts),
      text: emailText(date, drafts),
    });
    await ctx.db.patch(id, { mailedAt: now });
    await trackServer(ctx, "owner", await anonId("x", date), [{
      activity: "drafted_x_posts", features: { date, drafts: drafts.length } }]);
    return { mailed: true, date, drafts: drafts.length };
  },
});
