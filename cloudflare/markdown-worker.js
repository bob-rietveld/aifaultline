// Markdown for agents on aifaultline.com (Cloudflare Worker, route aifaultline.com/*).
//
// A request whose Accept header asks for text/markdown gets the page's
// markdown copy, which every build writes beside the page as index.md
// (site/agent_md.py). Everything else passes through to the Render origin
// untouched, so browsers keep getting HTML. A fetch to the Worker's own
// hostname goes to the origin, not back into the Worker.
const SIGNAL = "search=yes, ai-input=yes, ai-train=no"; // same as robots.txt

function wantsMarkdown(request) {
  const accept = (request.headers.get("Accept") || "").toLowerCase();
  return /(^|,)\s*text\/markdown/.test(accept);
}

export default {
  async fetch(request) {
    const url = new URL(request.url);
    const isPage = !/\.[a-z0-9]+$/i.test(url.pathname) || url.pathname.endsWith("/index.html");
    if ((request.method === "GET" || request.method === "HEAD") && isPage && wantsMarkdown(request)) {
      const dir = url.pathname.replace(/index\.html$/, "").replace(/\/?$/, "/");
      const md = await fetch(new URL(dir + "index.md", url.origin), { cf: { cacheTtl: 300 } });
      if (md.ok) {
        const body = await md.text();
        return new Response(request.method === "HEAD" ? null : body, {
          headers: {
            "Content-Type": "text/markdown; charset=utf-8",
            "Vary": "Accept",
            "Cache-Control": "public, max-age=300",
            "Content-Signal": SIGNAL,
            "x-markdown-tokens": String(Math.ceil(body.length / 4)), // rough estimate
            "Link": `<${url.origin}${dir}>; rel="canonical"`,
          },
        });
      }
    }
    const res = await fetch(request);
    const type = res.headers.get("Content-Type") || "";
    if (!type.startsWith("text/html")) return res;
    const out = new Response(res.body, res);
    out.headers.append("Vary", "Accept");
    return out;
  },
};
