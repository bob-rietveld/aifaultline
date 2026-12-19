// A read-only MCP server over the published content, served at POST /mcp
// (streamable HTTP transport, stateless, JSON responses only). The tools wrap
// the same public queries as /api, so agents see exactly what the site shows.
import { api } from "./_generated/api";
import type { ActionCtx } from "./_generated/server";
import { PostHogMCP } from "@posthog/mcp";

// PostHog MCP Analytics: a $mcp_tool_call event per tool call (plus handshakes and
// tool listings), anonymous, to the project whose token is in POSTHOG_MCP_TOKEN.
// Without that env var nothing changes. One client per isolate, flushed at the end
// of every request (handleMcp), since an HTTP action has no shutdown hook.
let mcpAnalytics: PostHogMCP | null | undefined;
function analytics(): PostHogMCP | null {
  if (mcpAnalytics === undefined) {
    const token = process.env.POSTHOG_MCP_TOKEN;
    mcpAnalytics = token
      ? new PostHogMCP(token, {
        host: process.env.POSTHOG_MCP_HOST || "https://eu.i.posthog.com",
        flushInterval: 0,
      })
      : null;
  }
  return mcpAnalytics;
}

const PROTOCOL_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"];

const INSTRUCTIONS =
  "AI Fault Line is a neutral, evidence-cited field guide to the debate on AI's " +
  "economic impact around the wemustactnow.ai open letter. It is neutral on the debate " +
  "itself and opinionated only about curation: every paper, news item and profile here " +
  "passed an editorial publish gate. Summaries, explainers, claim notes and researcher " +
  "bios are AI-written and labeled as such; researcher positions are documented " +
  "positions with citations, never characterizations. When you quote this content, keep " +
  "the source links and say it is AI-written where the record's `labels` say so, and " +
  "report stance counts together with their denominator.";

const str = (description: string) => ({ type: "string", description });
const int = (description: string) => ({ type: "integer", description, minimum: 1, maximum: 50 });

const TOOLS = [
  {
    name: "search",
    description:
      "Full-text search across the field guide's published papers, news and podcast " +
      "episodes, researcher profiles, the five debate claims, the text of every site page " +
      "(why experts disagree, Essentials, source pages, researcher pages) and the AI economic " +
      "indicators. Returns short results with a type, id, title, url and snippet; fetch details " +
      "with get_paper, get_author, get_claim, get_page or get_indicator.",
    inputSchema: {
      type: "object",
      properties: {
        query: str("Words to search for, e.g. 'generative AI productivity call centers'"),
        types: {
          type: "array",
          items: { type: "string", enum: ["paper", "news", "author", "claim", "page", "indicator"] },
          description: "Restrict to these result types (default: all)",
        },
        limit: int("Maximum results (default 10)"),
        question: {
          type: "string", enum: ["productivity", "jobs", "inequality", "regulation", "pace"],
          description: "Only papers, news and debates on this debate question",
        },
      },
      required: ["query"],
    },
  },
  {
    name: "lookup",
    description:
      "Check whether a link, DOI, arXiv id or exact title is on the field guide. Returns the " +
      "published paper or news item it matches (with its page link), or on_site: false with a " +
      "few similar published items. Links are compared without scheme, www, tracking " +
      "parameters or trailing slash; DOI and arXiv links match whatever page they point at.",
    inputSchema: {
      type: "object",
      properties: { query: str("A URL, DOI (10.x/...), arXiv id or the item's title") },
      required: ["query"],
    },
  },
  {
    name: "get_paper",
    description:
      "One research paper by id (its key from search) or site slug: bibliographic data, " +
      "abstract, AI-written summary and structured explainer when available.",
    inputSchema: { type: "object", properties: { id: str("Paper key or slug") }, required: ["id"] },
  },
  {
    name: "get_author",
    description:
      "One researcher profile: role, documented-facts-only bio with sources, links, notable " +
      "works, and their documented positions on the debate claims with evidence.",
    inputSchema: { type: "object", properties: { id: str("Author id, e.g. 'daron-acemoglu'") }, required: ["id"] },
  },
  {
    name: "list_claims",
    description:
      "The five fixed debate claims (productivity, jobs, inequality, regulation, pace) with " +
      "how many coded researchers agree, are mixed or disagree.",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "get_claim",
    description:
      "One debate claim: its statement, the state-of-the-debate note (summary, the case for, " +
      "the case against, open questions, sources) and the coded researchers' positions.",
    inputSchema: {
      type: "object",
      properties: {
        id: { type: "string", enum: ["productivity", "jobs", "inequality", "regulation", "pace"] },
      },
      required: ["id"],
    },
  },
  {
    name: "list_recent_news",
    description: "The most recent published news articles and podcast episodes, newest first.",
    inputSchema: {
      type: "object",
      properties: {
        kind: { type: "string", enum: ["article", "podcast"] },
        topic: str("Optional news topic filter"),
        region: str("Optional region filter, e.g. 'US' or 'EU'"),
        limit: int("Maximum items (default 10)"),
      },
    },
  },
  {
    name: "get_page",
    description:
      "The full text of one page of the site, as markdown: a question page (/debate/jobs/: short " +
      "answer, why they disagree, who says what, what to read), Essentials (/essentials/inequality/), " +
      "a researcher or author page (/authors/<id>/), a source page (/sources/<slug>/), the indicator " +
      "dashboards (/indicators/canaries/) or the network (/authors/network/).",
    inputSchema: { type: "object", properties: { path: str("Site path, e.g. '/debate/jobs/'") }, required: ["path"] },
  },
  {
    name: "list_indicators",
    description:
      "The AI economic indicators for the Netherlands (NL), the EU and the US, after the Stanford " +
      "Digital Economy Lab's AI Economic Indicators: published series (kind 'series', latest value), the " +
      "canary lines (kind 'canary': employment of young workers by AI exposure, late 2022 = 100) and the " +
      "transformation test per indicator (kind 'evidence'). Official statistics, not a measured effect of AI.",
    inputSchema: {
      type: "object",
      properties: {
        region: str("NL, EU, US, or another European country code; omit for all"),
        kind: { type: "string", enum: ["series", "canary", "evidence"] },
      },
    },
  },
  {
    name: "get_indicator",
    description: "One indicator by id (from list_indicators or search) with every observation.",
    inputSchema: { type: "object", properties: { id: str("Indicator id, e.g. 'NL.canary_tier.Y15-24.high'") }, required: ["id"] },
  },
  {
    name: "get_letter",
    description: "The wemustactnow.ai open letter: verbatim text and a labeled AI summary.",
    inputSchema: { type: "object", properties: {} },
  },
];

async function callTool(ctx: ActionCtx, name: string, a: any): Promise<unknown> {
  const limit = typeof a?.limit === "number" ? a.limit : 10;
  switch (name) {
    case "search":
      if (typeof a?.query !== "string" || !a.query.trim()) throw new ToolError("query is required");
      return await ctx.runQuery(api.content.search, { q: a.query,
        types: Array.isArray(a.types) && a.types.length ? a.types : ["paper", "news", "author", "claim", "page", "indicator"],
        limit, question: typeof a?.question === "string" ? a.question : undefined });
    case "lookup":
      if (typeof a?.query !== "string" || !a.query.trim()) throw new ToolError("query is required");
      return await ctx.runQuery(api.lookup.lookup, { q: a.query });
    case "get_paper":
      return await found(ctx.runQuery(api.content.getPaper, { id: String(a?.id ?? "") }), "paper");
    case "get_author":
      return await found(ctx.runQuery(api.content.getAuthor, { id: String(a?.id ?? "") }), "author");
    case "list_claims":
      return await ctx.runQuery(api.content.listClaims, {});
    case "get_claim":
      return await found(ctx.runQuery(api.content.getClaim, { id: String(a?.id ?? "") }), "claim");
    case "list_recent_news":
      return await ctx.runQuery(api.content.recentNews, {
        limit, kind: a?.kind, topic: a?.topic, region: a?.region,
      });
    case "get_page":
      return await found(ctx.runQuery(api.content.getSitePage, { path: String(a?.path ?? "") }), "page");
    case "list_indicators":
      return await ctx.runQuery(api.content.listIndicators, {
        region: typeof a?.region === "string" && a.region ? a.region : undefined,
        kind: typeof a?.kind === "string" && a.kind ? a.kind : undefined,
      });
    case "get_indicator":
      return await found(ctx.runQuery(api.content.getIndicator, { id: String(a?.id ?? "") }), "indicator");
    case "get_letter":
      return await found(ctx.runQuery(api.content.getPage, { name: "letter" }), "letter");
    default:
      throw new RpcError(-32602, `Unknown tool: ${name}`);
  }
}

class ToolError extends Error {}
class RpcError extends Error {
  constructor(public code: number, message: string) {
    super(message);
  }
}

async function found<T>(p: Promise<T | null>, what: string): Promise<T> {
  const r = await p;
  if (r === null) throw new ToolError(`No published ${what} with that id`);
  return r;
}

async function handleOne(ctx: ActionCtx, msg: any, req: Request): Promise<object | null> {
  const id = msg?.id;
  const isNotification = id === undefined || id === null;
  const ok = (result: unknown) => ({ jsonrpc: "2.0", id, result });
  const fail = (code: number, message: string) => ({ jsonrpc: "2.0", id: id ?? null, error: { code, message } });
  if (msg?.jsonrpc !== "2.0" || typeof msg?.method !== "string") {
    return fail(-32600, "Invalid request");
  }
  const ph = analytics();
  const clientUserAgent = req.headers.get("User-Agent") || undefined;
  try {
    switch (msg.method) {
      case "initialize": {
        const asked = msg.params?.protocolVersion;
        const protocolVersion = PROTOCOL_VERSIONS.includes(asked) ? asked : PROTOCOL_VERSIONS[0];
        ph?.captureInitialize({
          clientName: msg.params?.clientInfo?.name, clientVersion: msg.params?.clientInfo?.version,
          protocolVersion, clientUserAgent,
        });
        return ok({
          protocolVersion,
          capabilities: { tools: { listChanged: false } },
          serverInfo: { name: "ai-fault-line", title: "AI Fault Line field guide", version: "1.0.0" },
          instructions: INSTRUCTIONS,
        });
      }
      case "ping":
        return isNotification ? null : ok({});
      case "tools/list": {
        if (!ph) return ok({ tools: TOOLS });
        const tools = ph.prepareToolList(TOOLS);
        ph.captureToolsList({ toolNames: tools.map((t) => t.name), clientUserAgent });
        return ok({ tools });
      }
      case "tools/call": {
        const name = msg.params?.name;
        const requestMeta = msg.params?._meta;
        const tool = TOOLS.find((t) => t.name === name);
        const prepared = ph?.prepareToolCall(name, msg.params?.arguments ?? {}, {
          originalTool: tool && { inputSchema: tool.inputSchema }, requestMeta,
          headers: { "user-agent": clientUserAgent },
        });
        const args = prepared ? prepared.args ?? {} : msg.params?.arguments ?? {};
        const start = Date.now();
        const done = (reply: { isError: boolean; [k: string]: unknown }, error?: unknown) => {
          if (!ph || !prepared) return reply;
          const r = ph.prepareToolResult(reply, prepared);
          ph.captureToolCall({
            toolName: name, requestMeta, intent: prepared.intent, intentSource: prepared.intentSource,
            llmModel: prepared.llmModel, llmModelSource: prepared.llmModelSource,
            parameters: args, response: error ? undefined : r.result, durationMs: Date.now() - start,
            isError: reply.isError, error,
            sessionId: r.sessionId, conversationId: r.conversationId,
            protocolVersion: req.headers.get("MCP-Protocol-Version") || undefined, clientUserAgent,
          });
          return r.result;
        };
        try {
          const result = await callTool(ctx, name, args);
          return ok(done({
            content: [{ type: "text", text: JSON.stringify(result, null, 1) }],
            structuredContent: Array.isArray(result) ? { items: result } : result,
            isError: false,
          }));
        } catch (e) {
          if (e instanceof ToolError) {
            return ok(done({ content: [{ type: "text", text: e.message }], isError: true }));
          }
          if (!(e instanceof RpcError)) done({ isError: true }, e);
          throw e;
        }
      }
      default:
        if (isNotification) return null; // notifications/initialized, cancelled, …
        return fail(-32601, `Method not found: ${msg.method}`);
    }
  } catch (e) {
    if (e instanceof RpcError) return fail(e.code, e.message);
    console.error("mcp error", e);
    return fail(-32603, "Internal error");
  }
}

export async function handleMcp(ctx: ActionCtx, request: Request, cors: Record<string, string>) {
  let body: any;
  try {
    body = await request.json();
  } catch {
    return Response.json({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Parse error" } },
      { status: 400, headers: cors });
  }
  const msgs = Array.isArray(body) ? body : [body];
  const replies = (await Promise.all(msgs.map((m) => handleOne(ctx, m, request)))).filter(Boolean);
  await analytics()?.flush().catch((e) => console.warn("posthog mcp flush", e));
  if (!replies.length) return new Response(null, { status: 202, headers: cors });
  return Response.json(Array.isArray(body) ? replies : replies[0], { headers: cors });
}

export const mcpToolNames = TOOLS.map((t) => t.name);
