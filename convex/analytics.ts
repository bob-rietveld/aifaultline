// Server-side activity tracking for the API, the MCP server and the newsletter,
// sent to PostHog's capture API in the same Activity Schema shape as the site's
// browser events (site/build.py: ANALYTICS_JS): {entity, activity, ts,
// feature_json, link, ...features}. Callers are anonymous: the distinct id is
// a daily-rotating hash of IP and user agent, never stored or sent in the clear.
// Without POSTHOG_KEY on the deployment, nothing is scheduled or sent.
import { v } from "convex/values";
import { internal } from "./_generated/api";
import { internalAction, type ActionCtx } from "./_generated/server";

const host = () => (process.env.POSTHOG_HOST || "https://eu.i.posthog.com").replace(/\/$/, "");

// event properties start with "$", which Convex values can't carry, so the
// batch travels to the action as a JSON string
export const capture = internalAction({
  args: { batch: v.string() },
  handler: async (_ctx, { batch }) => {
    const key = process.env.POSTHOG_KEY;
    if (!key) return;
    const r = await fetch(`${host()}/batch/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ api_key: key, batch: JSON.parse(batch) }),
    });
    if (!r.ok) console.warn(`posthog capture: HTTP ${r.status}`);
  },
});

export async function callerId(req: Request) {
  const ip = req.headers.get("CF-Connecting-IP") ||
    req.headers.get("X-Forwarded-For")?.split(",")[0].trim() || "";
  const day = new Date().toISOString().slice(0, 10);
  const data = new TextEncoder().encode(`${day}|${ip}|${req.headers.get("User-Agent") || ""}`);
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
  return "anon-" + Array.from(hash.slice(0, 12), (b) => b.toString(16).padStart(2, "0")).join("");
}

const cut = (s: unknown, n: number) => (s == null ? "" : String(s).slice(0, n));

export type Activity = { activity: string; features?: Record<string, unknown>; link?: string };

/** Log one or more activities for this request; never throws, never delays much. */
export async function track(ctx: ActionCtx, req: Request, entity: string, activities: Activity[]) {
  if (!process.env.POSTHOG_KEY || !activities.length) return;
  try {
    const id = await callerId(req);
    const ts = new Date().toISOString();
    const common = {
      entity,
      anonymous_customer_id: id,
      origin: req.headers.get("Origin") || "",
      user_agent: cut(req.headers.get("User-Agent"), 200),
      $lib: "activity-schema-convex",
      $process_person_profile: false,
    };
    const batch = activities.map(({ activity, features = {}, link }) => ({
      event: activity,
      distinct_id: id,
      timestamp: ts,
      properties: {
        ...features,
        ...common,
        activity,
        ts,
        feature_json: features,
        link: link ?? req.url,
      },
    }));
    await ctx.scheduler.runAfter(0, internal.analytics.capture, { batch: JSON.stringify(batch) });
  } catch (e) {
    console.warn("analytics: could not schedule capture", e);
  }
}

/** A stable anonymous id for a record (a subscriber, an issue): never the email. */
export async function anonId(prefix: string, value: string) {
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value)));
  return `${prefix}-` + Array.from(hash.slice(0, 12), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Log activities that have no HTTP request behind them (newsletter sends,
 * Resend webhooks, replies), from a mutation or an action. */
export async function trackServer(
  ctx: { scheduler: { runAfter: (ms: number, fn: any, args: any) => Promise<any> } },
  entity: string, distinctId: string, activities: Activity[],
) {
  if (!process.env.POSTHOG_KEY || !activities.length) return;
  try {
    const ts = new Date().toISOString();
    const batch = activities.map(({ activity, features = {}, link }) => ({
      event: activity,
      distinct_id: distinctId,
      timestamp: ts,
      properties: {
        ...features, entity, anonymous_customer_id: distinctId, activity, ts,
        feature_json: features, link: link ?? "",
        $lib: "activity-schema-convex", $process_person_profile: false,
      },
    }));
    await ctx.scheduler.runAfter(0, internal.analytics.capture, { batch: JSON.stringify(batch) });
  } catch (e) {
    console.warn("analytics: could not schedule capture", e);
  }
}

/** Activities for an MCP JSON-RPC request (single or batch). */
export function mcpActivities(body: unknown): Activity[] {
  const msgs = Array.isArray(body) ? body : body ? [body] : [];
  return msgs.filter((m: any) => m && typeof m.method === "string").map((m: any) => {
    const p = m.params || {};
    if (m.method === "tools/call") {
      return {
        activity: "called_mcp_tool",
        features: { tool: cut(p.name, 60), arguments: cut(JSON.stringify(p.arguments ?? {}), 300) },
      };
    }
    if (m.method === "initialize") {
      return {
        activity: "connected_mcp_client",
        features: {
          client_name: cut(p.clientInfo?.name, 80),
          client_version: cut(p.clientInfo?.version, 40),
          protocol_version: cut(p.protocolVersion, 20),
        },
      };
    }
    return { activity: "sent_mcp_request", features: { method: cut(m.method, 60) } };
  });
}

/** One requested_api activity for a public /api route, with its query and outcome. */
export async function apiActivity(req: Request, res: Response): Promise<Activity> {
  const u = new URL(req.url);
  const parts = u.pathname.replace(/\/$/, "").split("/");   // ["", "api", "papers", "<id>"]
  const endpoint = parts.length > 3 ? `/${parts[1]}/${parts[2]}/:id` : u.pathname;
  const features: Record<string, unknown> = { endpoint, status: res.status };
  if (parts.length > 3) features.id = cut(decodeURIComponent(parts.slice(3).join("/")), 200);
  for (const [k, val] of u.searchParams) features[`param_${k}`] = cut(val, 200);
  if (u.pathname === "/api/search" && res.ok) {
    const d: any = await res.clone().json().catch(() => null);
    features.result_count = d?.results?.length ?? null;
  }
  if (u.pathname === "/api/lookup" && res.ok) {
    const d: any = await res.clone().json().catch(() => null);
    features.on_site = d?.on_site ?? null;
  }
  if (u.pathname === "/api/route" && res.ok) {
    const d: any = await res.clone().json().catch(() => null);
    Object.assign(features, { route: d?.route ?? null, routed_by: d?.by ?? null, route_ms: d?.ms ?? null,
      filters: d?.filters ? cut(JSON.stringify(d.filters), 200) : null });
  }
  return { activity: "requested_api", features };
}
