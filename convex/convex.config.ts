import { defineApp } from "convex/server";
import resend from "@convex-dev/resend/convex.config.js";
import rateLimiter from "@convex-dev/rate-limiter/convex.config.js";
import jevex from "@mbilskilets/jevex/convex.config";
import agent from "@convex-dev/agent/convex.config";

const app = defineApp();
app.use(resend);
app.use(rateLimiter);
// Jev (TypeSafe) through the Convex AI Gateway: no API key, billed on the
// Convex account (Bob's choice, 2026-10-20). See convex/jev.ts.
app.use(jevex, { env: { JEV_PROVIDER: "convex" } });
// Ask the guide (convex/ask.ts): threads and messages for follow-up questions
app.use(agent);
export default app;
