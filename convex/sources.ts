// Newsletters as a source (Bob, 2026-11-01): the project subscribes to
// newsletters with sources@aifaultline.com, a Resend inbox of its own, so
// newsletter mail never mixes with replies to our own briefing@ issue.
//
// /resend-webhook (http.ts) hands every email addressed to SOURCES_ADDRESS to
// recordSourceMail, which dedupes it in the private `sourceMails` table and
// schedules readSourceMail. That action fetches the body from Resend, pulls
// the links out (sourceLinks.ts), drops the newsletter's own furniture before
// anything is opened, follows click trackers to their targets, and appends one
// row per email to the pipeline store `research/data/inbox_mails.jsonl`:
//
//   {mail_id, received, from, newsletter, subject, kind: "issue"|"confirmation",
//    links: [{url, text}], confirm_links, text (first 6000 chars, for context)}
//
// Nothing is published from here. The daily run lists the links no one has
// judged yet (research/scripts/inbox.py --pending), the session keeps those
// that are papers, reports or articles on one of the five debate questions,
// and inbox.py --merge sends papers through the `newsletters` reference list
// (found_via "newsletters") and articles into the news store; both scope
// screens (Claude and Jev) then decide, like any collector find.
//
// Subscription confirmations are not clicked blindly: the owner gets an email
// with the confirm link, unless the sender's domain is listed in the Convex
// env SOURCES_AUTOCONFIRM (comma-separated, e.g. "substack.com,beehiiv.com"),
// in which case the link is opened once with a GET.
import { v } from "convex/values";
import { internal } from "./_generated/api";
import { internalAction, internalMutation, internalQuery } from "./_generated/server";
import { addressOf, esc, nameOf, resend, sendingEnabled, shell, small } from "./newsletter";
import { confirmation, extractLinks, isFurniture, isTracker, newsletterName, tidy, unwrapParam, type Link } from "./sourceLinks";

export const MAILS_STORE = "research/data/inbox_mails.jsonl";
const MAX_LINKS = 80;

export const sourcesAddress = () => addressOf(process.env.SOURCES_ADDRESS || "sources@aifaultline.com");
export const isSourceMail = (to: string[]) => to.map(addressOf).includes(sourcesAddress());

export const recordSourceMail = internalMutation({
  args: {
    resendEmailId: v.string(), inboxId: v.optional(v.string()), threadId: v.optional(v.string()),
    from: v.string(), subject: v.string(),
  },
  handler: async (ctx, a) => {
    const dupe = await ctx.db.query("sourceMails")
      .withIndex("by_resendEmailId", (q) => q.eq("resendEmailId", a.resendEmailId)).first();
    if (dupe) return { stored: false, reason: "duplicate" };
    const id = await ctx.db.insert("sourceMails", {
      ...a, from: addressOf(a.from), fromName: nameOf(a.from), status: "new", receivedAt: Date.now(),
    });
    await ctx.scheduler.runAfter(0, internal.sources.readSourceMail, { id });
    return { stored: true };
  },
});

export const getMail = internalQuery({
  args: { id: v.id("sourceMails") },
  handler: (ctx, { id }) => ctx.db.get(id),
});

export const setStatus = internalMutation({
  args: {
    id: v.id("sourceMails"), status: v.union(v.literal("read"), v.literal("no_body")),
    kind: v.optional(v.union(v.literal("issue"), v.literal("confirmation"))),
    links: v.optional(v.number()), confirmed: v.optional(v.boolean()),
  },
  handler: async (ctx, { id, ...patch }) => { await ctx.db.patch(id, patch); },
});

/** Follow a click tracker to its target (redirects only, never the page body). */
async function resolve(url: string): Promise<string> {
  url = unwrapParam(url);
  for (let hop = 0; hop < 6 && isTracker(url); hop++) {
    let res: Response;
    try {
      res = await fetch(url, { method: "GET", redirect: "manual", headers: { "User-Agent": "AI Fault Line link reader" } });
    } catch {
      return url;
    }
    const loc = res.headers.get("location");
    if (!loc || res.status < 300 || res.status >= 400) {
      // some trackers answer 200 with a meta refresh
      if (res.ok && (res.headers.get("content-type") || "").includes("html")) {
        const body = (await res.text()).slice(0, 20000);
        const m = body.match(/http-equiv=["']?refresh["']?[^>]*content=["'][^"']*url=([^"'>]+)/i)
          || body.match(/window\.location(?:\.href)?\s*=\s*["']([^"']+)["']/i);
        if (m) { url = unwrapParam(new URL(m[1], url).toString()); continue; }
      }
      return url;
    }
    url = unwrapParam(new URL(loc, url).toString());
  }
  return url;
}

const htmlToText = (h: string) => h
  .replace(/<(style|script|head)[\s\S]*?<\/\1>/gi, "")
  .replace(/<br\s*\/?>|<\/p>|<\/div>|<\/tr>|<\/h\d>|<\/li>/gi, "\n").replace(/<[^>]+>/g, " ")
  .replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
  .replace(/&#39;|&rsquo;/g, "'").replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n\n").trim();

export const readSourceMail = internalAction({
  args: { id: v.id("sourceMails") },
  handler: async (ctx, { id }) => {
    const m = await ctx.runQuery(internal.sources.getMail, { id });
    const key = process.env.RESEND_API_KEY;
    if (!m || !key) return;
    const urls = [
      m.inboxId && m.threadId &&
        `https://api.resend.com/inboxes/${m.inboxId}/threads/${m.threadId}/emails/${m.resendEmailId}`,
      `https://api.resend.com/emails/receiving/${m.resendEmailId}`,
    ].filter(Boolean) as string[];
    let html = "", text = "";
    for (const url of urls) {
      const res = await fetch(url, { headers: { Authorization: `Bearer ${key}` } });
      if (!res.ok) continue;
      const d: any = await res.json();
      html = String(d.html || "");
      text = String(d.text || "") || htmlToText(html);
      if (html || text) break;
    }
    if (!html && !text) {
      console.warn(`sources: no body for ${m.resendEmailId}`);
      await ctx.runMutation(internal.sources.setStatus, { id, status: "no_body" });
      return;
    }
    const all = extractLinks(html, text);
    const conf = confirmation(m.subject, text, all);
    const newsletter = newsletterName(m.fromName, m.from);
    const senderHost = (m.from.split("@")[1] || "").toLowerCase();

    // furniture goes before anything is opened; then trackers are followed and
    // the targets checked again (a tracker can hide an unsubscribe link)
    const links: Link[] = [];
    const seen = new Set<string>();
    if (!conf.is) {
      for (const l of all.filter((l) => !isFurniture(l)).slice(0, MAX_LINKS)) {
        const url = tidy(await resolve(l.url));
        const target = { url, text: l.text };
        if (seen.has(url) || isFurniture(target)) continue;
        // the newsletter's own home page is not a recommendation
        try {
          const u = new URL(url);
          if (u.pathname.replace(/\/$/, "") === "" && senderHost.endsWith(u.hostname.replace(/^www\./, ""))) continue;
        } catch { continue; }
        seen.add(url);
        links.push(target);
      }
    }

    let confirmed = false;
    if (conf.is) {
      const allow = (process.env.SOURCES_AUTOCONFIRM || "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
      const trusted = allow.some((d) => senderHost === d || senderHost.endsWith("." + d));
      if (trusted) {
        for (const link of conf.links) {
          try {
            const res = await fetch(link, { redirect: "follow", headers: { "User-Agent": "AI Fault Line" } });
            if (res.ok) { confirmed = true; break; }
          } catch { /* try the next */ }
        }
      }
      if (!confirmed) {
        await ctx.runMutation(internal.sources.notifyConfirm, {
          newsletter, from: m.from, subject: m.subject, links: conf.links,
        });
      }
    }

    const row = {
      mail_id: m.resendEmailId,
      received: new Date(m.receivedAt).toISOString(),
      from: m.from, newsletter, subject: m.subject,
      kind: conf.is ? "confirmation" : "issue",
      links, confirm_links: conf.links, confirmed,
      text: text.slice(0, 6000),
    };
    await ctx.runMutation(internal.store.appendRows, {
      store: MAILS_STORE, rows: [{ hash: `mail:${m.resendEmailId}`, json: JSON.stringify(row) }],
    });
    await ctx.runMutation(internal.sources.setStatus, {
      id, status: "read", kind: row.kind as "issue" | "confirmation", links: links.length, confirmed,
    });
  },
});

/** Email the owner a newsletter's confirm link (one click finishes the subscription). */
export const notifyConfirm = internalMutation({
  args: { newsletter: v.string(), from: v.string(), subject: v.string(), links: v.array(v.string()) },
  handler: async (ctx, a) => {
    const owner = process.env.NEWSLETTER_OWNER_EMAIL;
    if (!owner || !sendingEnabled()) return;
    const items = a.links.map((l) =>
      `<p style="margin:0 0 8px;word-break:break-all"><a href="${esc(l)}" style="color:#533afd">${esc(l)}</a></p>`).join("");
    await resend.sendEmail(ctx, {
      from: process.env.NEWSLETTER_FROM!,
      to: owner,
      subject: `Confirm the ${a.newsletter} subscription for sources@`.slice(0, 200),
      html: shell(
        `<p style="margin:0 0 12px"><b>${esc(a.newsletter)}</b> (${esc(a.from)}) asks to confirm the ` +
        `subscription of ${esc(sourcesAddress())}.</p>` +
        `<p style="margin:0 0 12px;color:#50617a">${esc(a.subject)}</p>` + items +
        small(`Open the link if you subscribed us to this newsletter; ignore this email otherwise. ` +
          `Its issues will then be read for links on the five debate questions.`),
      ),
      text: `${a.newsletter} (${a.from}) asks to confirm the subscription of ${sourcesAddress()}.\n\n` +
        `${a.subject}\n\n${a.links.join("\n")}\n\nOpen the link if you subscribed us; ignore this email otherwise.\n`,
    });
  },
});
