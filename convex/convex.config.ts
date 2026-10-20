import { defineApp } from "convex/server";
import resend from "@convex-dev/resend/convex.config.js";
import rateLimiter from "@convex-dev/rate-limiter/convex.config.js";
import jevex from "@mbilskilets/jevex/convex.config";

const app = defineApp();
app.use(resend);
app.use(rateLimiter);
// Jev (TypeSafe) through the Convex AI Gateway: no API key, billed on the
// Convex account (Bob's choice, 2026-10-20). See convex/jev.ts.
app.use(jevex, { env: { JEV_PROVIDER: "convex" } });
export default app;
