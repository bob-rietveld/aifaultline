// Share a page by email (2026-11-08, Bob: "share a link from an article
// through a copy of the link or send by email ... use resend for the email").
//
// The site's share row (site/build.py: share_html) posts {to, path, name} to
// POST /api/share. Only published paper pages (/research/p/<slug>/) and the
// debate question pages (/debate/<q>/) can be shared, and the email is built
// here from our own record: the visitor picks the recipient and may give a
// first name, nothing else, so the form can't be used to mail arbitrary text
// or links from our domain.
//
// Abuse limits: a hidden honeypot field (in http.ts), per client 5 an hour,
// per recipient 3 a day (keyed by a hash of the address, never the address),
// 200 a day overall; addresses that bounced or complained about the newsletter
// are never mailed. Nothing about the share is stored besides what the Resend
// component keeps to deliver it (cleaned after 30 days, newsletter.ts).
// Activity: shared_link {method: "email"} from the browser, sent_share_email
// from http.ts (ok / error only, no addresses).
import { v } from "convex/values";
import { RateLimiter, DAY, HOUR } from "@convex-dev/rate-limiter";
import { components } from "./_generated/api";
import { internalMutation } from "./_generated/server";
import { button, esc, resend, sendingEnabled, shell, siteUrl, small } from "./newsletter";

const limiter = new RateLimiter(components.rateLimiter, {
  shareByClient: { kind: "token bucket", rate: 5, period: HOUR, capacity: 5 },
  shareByRecipient: { kind: "fixed window", rate: 3, period: DAY },
  shareGlobal: { kind: "fixed window", rate: 200, period: DAY },
});

const EMAIL_RX = /^[^\s@<>()",;:]+@[^\s@<>()",;:]+\.[a-z]{2,}$/i;

/** A sender's first name: letters, spaces, hyphens and apostrophes, at most 40. */
export function cleanName(s: string) {
  const n = s.normalize("NFC").replace(/[^\p{L}\p{M} '\-]/gu, "").replace(/\s+/g, " ").trim();
  return n.slice(0, 40).trim();
}

/** The page a share path points at, as {kind, id}, or null. */
export function parsePath(path: string): { kind: "paper" | "question"; id: string } | null {
  let p = path;
  try {
    p = new URL(path, "https://x.invalid").pathname;
  } catch {
    return null;
  }
  let m = p.match(/^\/research\/p\/([a-z0-9][a-z0-9-]{0,200})\/?$/);
  if (m) return { kind: "paper", id: m[1] };
  m = p.match(/^\/debate\/([a-z]{2,30})\/?$/);
  if (m) return { kind: "question", id: m[1] };
  return null;
}

const clip = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1).replace(/\s+\S*$/, "") + "…" : s);

export const send = internalMutation({
  args: { to: v.string(), path: v.string(), name: v.string(), client: v.string(), recipientKey: v.string() },
  handler: async (ctx, { to, path, name, client, recipientKey }) => {
    const addr = to.trim().toLowerCase();
    if (addr.length > 254 || !EMAIL_RX.test(addr)) return { ok: false, error: "invalid_email" };
    const target = parsePath(path);
    if (!target) return { ok: false, error: "not_shareable" };

    let title = "";
    let blurb = "";
    let what = "";
    let href = "";
    if (target.kind === "paper") {
      const d = await ctx.db.query("papers").withIndex("by_slug", (q) => q.eq("slug", target.id)).first();
      if (!d || !d.published) return { ok: false, error: "not_shareable" };
      title = d.title;
      blurb = String(d.data?.summary || d.data?.abstract || "");
      what = "a paper";
      href = `${siteUrl()}/research/p/${d.slug}/`;
    } else {
      const d = await ctx.db.query("claims").withIndex("by_claim", (q) => q.eq("claim", target.id)).unique();
      if (!d || !d.published) return { ok: false, error: "not_shareable" };
      title = d.title;
      blurb = String(d.data?.statement || "");
      what = "a question from the debate";
      href = `${siteUrl()}/debate/${d.claim}/`;
    }
    if (!sendingEnabled()) return { ok: false, error: "unavailable" };

    if (client !== "unknown") {
      const c = await limiter.limit(ctx, "shareByClient", { key: client });
      if (!c.ok) return { ok: false, error: "rate_limited" };
    }
    const r = await limiter.limit(ctx, "shareByRecipient", { key: recipientKey });
    if (!r.ok) return { ok: false, error: "rate_limited" };
    const g = await limiter.limit(ctx, "shareGlobal");
    if (!g.ok) return { ok: false, error: "rate_limited" };

    // never mail an address that bounced or complained about our email;
    // answer as if it worked so the form can't probe the subscriber list
    const sub = await ctx.db.query("subscribers").withIndex("by_email", (q) => q.eq("email", addr)).unique();
    if (sub && (sub.status === "bounced" || sub.status === "complained")) return { ok: true, kind: target.kind };

    const who = cleanName(name);
    const sender = who ? esc(who) : "Someone";
    const site = siteUrl().replace(/^https?:\/\//, "");
    const short = clip(blurb.replace(/\s+/g, " ").trim(), 320);
    await resend.sendEmail(ctx, {
      from: process.env.NEWSLETTER_FROM!,
      to: addr,
      subject: `${who || "Someone"} shared ${what} with you: ${clip(title, 90)}`,
      html: shell(
        `<p style="margin:0 0 16px">${sender} thought you would like to read ${what} on ` +
        `<a href="${siteUrl()}/" style="color:#533afd">${site}</a>, a field guide to the debate ` +
        `on AI's economic impact.</p>` +
        `<p style="font-size:22px;line-height:28px;font-weight:300;margin:0 0 12px">${esc(title)}</p>` +
        (short ? `<p style="color:#50617a;margin:0">${esc(short)}</p>` : "") +
        button(href, "Read it on AI Fault Line") +
        small("You got this email because someone entered your address on our site. We don't keep it " +
          "and won't email you again unless you sign up for the weekly briefing yourself."),
      ),
      text:
        `${who || "Someone"} thought you would like to read ${what} on ${site}, a field guide to the ` +
        `debate on AI's economic impact.\n\n${title}\n` + (short ? `\n${short}\n` : "") +
        `\nRead it: ${href}\n\nYou got this email because someone entered your address on our site. ` +
        `We don't keep it and won't email you again unless you sign up for the weekly briefing yourself.\n`,
    });
    return { ok: true, kind: target.kind };
  },
});
