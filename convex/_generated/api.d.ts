/* eslint-disable */
/**
 * Generated `api` utility.
 *
 * THIS CODE IS AUTOMATICALLY GENERATED.
 *
 * To regenerate, run `npx convex dev`.
 * @module
 */

import type * as analytics from "../analytics.js";
import type * as argumentList from "../argumentList.js";
import type * as ask from "../ask.js";
import type * as askEval from "../askEval.js";
import type * as clairic from "../clairic.js";
import type * as content from "../content.js";
import type * as crons from "../crons.js";
import type * as exports from "../exports.js";
import type * as feeds from "../feeds.js";
import type * as http from "../http.js";
import type * as jev from "../jev.js";
import type * as jevCoding from "../jevCoding.js";
import type * as lookup from "../lookup.js";
import type * as mcp from "../mcp.js";
import type * as newsletter from "../newsletter.js";
import type * as paperMap from "../paperMap.js";
import type * as route from "../route.js";
import type * as share from "../share.js";
import type * as sourceLinks from "../sourceLinks.js";
import type * as sources from "../sources.js";
import type * as stats from "../stats.js";
import type * as store from "../store.js";
import type * as sync from "../sync.js";
import type * as xPosts from "../xPosts.js";

import type {
  ApiFromModules,
  FilterApi,
  FunctionReference,
} from "convex/server";

declare const fullApi: ApiFromModules<{
  analytics: typeof analytics;
  argumentList: typeof argumentList;
  ask: typeof ask;
  askEval: typeof askEval;
  clairic: typeof clairic;
  content: typeof content;
  crons: typeof crons;
  exports: typeof exports;
  feeds: typeof feeds;
  http: typeof http;
  jev: typeof jev;
  jevCoding: typeof jevCoding;
  lookup: typeof lookup;
  mcp: typeof mcp;
  newsletter: typeof newsletter;
  paperMap: typeof paperMap;
  route: typeof route;
  share: typeof share;
  sourceLinks: typeof sourceLinks;
  sources: typeof sources;
  stats: typeof stats;
  store: typeof store;
  sync: typeof sync;
  xPosts: typeof xPosts;
}>;

/**
 * A utility for referencing Convex functions in your app's public API.
 *
 * Usage:
 * ```js
 * const myFunctionReference = api.myModule.myFunction;
 * ```
 */
export declare const api: FilterApi<
  typeof fullApi,
  FunctionReference<any, "public">
>;

/**
 * A utility for referencing Convex functions in your app's internal API.
 *
 * Usage:
 * ```js
 * const myFunctionReference = internal.myModule.myFunction;
 * ```
 */
export declare const internal: FilterApi<
  typeof fullApi,
  FunctionReference<any, "internal">
>;

export declare const components: {
  resend: import("@convex-dev/resend/_generated/component.js").ComponentApi<"resend">;
  rateLimiter: import("@convex-dev/rate-limiter/_generated/component.js").ComponentApi<"rateLimiter">;
  jevex: import("@mbilskilets/jevex/_generated/component.js").ComponentApi<"jevex">;
  agent: import("@convex-dev/agent/_generated/component.js").ComponentApi<"agent">;
};
