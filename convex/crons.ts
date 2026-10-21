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

export default crons;
