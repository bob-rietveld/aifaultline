// Scheduled jobs. The downloads are also rebuilt after every sync
// (/sync/finish); this daily run keeps them fresh on days without one.
import { cronJobs } from "convex/server";
import { internal } from "./_generated/api";

const crons = cronJobs();

// 06:00 UTC, after the daily routine's 04:52 UTC run has synced
crons.daily("refresh downloads", { hourUTC: 6, minuteUTC: 0 }, internal.exports.refresh, {});

export default crons;
