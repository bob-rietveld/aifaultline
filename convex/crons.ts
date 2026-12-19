// Scheduled jobs. The downloads are also rebuilt after every sync
// (/sync/finish); this daily run keeps them fresh on days without one.
import { cronJobs } from "convex/server";
import { internal } from "./_generated/api";

const crons = cronJobs();

// 06:00 UTC, after the daily routine's 04:52 UTC run has synced
crons.daily("refresh downloads", { hourUTC: 6, minuteUTC: 0 }, internal.exports.refresh, {});

// 06:30 UTC: redeploy the site from the stores, in case the daily run's own
// `store.py rebuild` didn't happen (no-op until RENDER_DEPLOY_HOOK_URL is set)
crons.daily("rebuild site", { hourUTC: 6, minuteUTC: 30 }, internal.store.rebuildSite, {});

// 06:15 UTC: embed records for Ask the guide that the sync's own run missed
crons.daily("ask embeddings", { hourUTC: 6, minuteUTC: 15 }, internal.ask.embedPending, {});

// 07:00 UTC: the owner's daily stats email for yesterday (stats.ts), after the
// daily run and the 06:30 rebuild. Off with DAILY_STATS=0.
crons.daily("daily stats email", { hourUTC: 7, minuteUTC: 0 }, internal.stats.send, {});

// Sunday 17:00 UTC: mail the owner this week's newsletter draft with the
// review-and-send link (no-op without NEWSLETTER_OWNER_EMAIL). Nothing is sent
// to subscribers until the owner presses Send.
crons.weekly("newsletter review", { dayOfWeek: "sunday", hourUTC: 17, minuteUTC: 0 },
  internal.newsletter.notifyOwner, {});

// Monday 05:00 UTC: drop the Resend component's finalized email records after
// 30 days (opens and clicks have long arrived by then; our `deliveries` table
// keeps who got which issue)
crons.weekly("resend cleanup", { dayOfWeek: "monday", hourUTC: 5, minuteUTC: 0 },
  internal.newsletter.cleanupResend, {});

export default crons;
