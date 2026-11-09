// Links out of a newsletter email (Bob, 2026-11-01: newsletters as a paper
// and news source). Pure functions, no Convex imports, so
// site/tests/test_source_links.cjs can run them without a deployment.
//
// A newsletter body holds three kinds of links: the ones the editor recommends
// (what we want), the newsletter's own furniture (unsubscribe, preferences,
// share, view in browser, social profiles, app stores), and click trackers
// wrapped around both. extractLinks() reads them with their anchor text,
// isFurniture() drops the furniture by text and URL *before* anything is
// followed (so an unsubscribe link is never opened), unwrapParam() unwraps
// trackers that carry the target in a query parameter, and isTracker() names
// the hosts whose target only a redirect reveals (sources.ts follows those).

export type Link = { url: string; text: string };

const ENT: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", "#39": "'" };
export const decodeEntities = (s: string) =>
  s.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+\d*);/gi, (m, e) => {
    const k = e.toLowerCase();
    if (k in ENT) return ENT[k];
    if (k.startsWith("#x")) return String.fromCodePoint(parseInt(k.slice(2), 16));
    if (k.startsWith("#")) return String.fromCodePoint(parseInt(k.slice(1), 10));
    return m;
  });

const clean = (s: string) => decodeEntities(s.replace(/<[^>]+>/g, " ")).replace(/\s+/g, " ").trim();

/** Every http(s) link in the HTML (with its anchor text, or the image's alt),
 * then any bare URL in the plain text the HTML did not already carry. */
export function extractLinks(html: string, text: string): Link[] {
  const out: Link[] = [];
  const seen = new Set<string>();
  const add = (url: string, t: string) => {
    url = decodeEntities(url.trim()).replace(/[).,;:!?\]>'"]+$/, "");
    if (!/^https?:\/\//i.test(url) || seen.has(url)) return;
    seen.add(url);
    out.push({ url, text: t.slice(0, 300) });
  };
  const body = (html || "").replace(/<(style|script|head)[\s\S]*?<\/\1>/gi, "");
  const rx = /<a\b[^>]*?\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))[^>]*>([\s\S]*?)<\/a>/gi;
  for (const m of body.matchAll(rx)) {
    const inner = m[4] || "";
    const alt = inner.match(/\balt\s*=\s*["']([^"']*)["']/i)?.[1] ?? "";
    add(m[1] ?? m[2] ?? m[3] ?? "", clean(inner) || clean(alt));
  }
  for (const m of (text || "").matchAll(/https?:\/\/[^\s<>()"']+/gi)) add(m[0], "");
  return out;
}

const SOCIAL = /(^|\.)(twitter\.com|x\.com|facebook\.com|fb\.com|instagram\.com|linkedin\.com|tiktok\.com|threads\.net|bsky\.app|mastodon\.social|youtube\.com\/@|apps\.apple\.com|play\.google\.com|itunes\.apple\.com|wa\.me|t\.me|reddit\.com\/submit|pinterest\.com)$/i;
// unmistakable furniture wherever it sits in a short label
const FURNITURE_TEXT = /\b(unsubscribe|opt[ -]?out|manage (your )?(subscription|preferences|email)|update (your )?(preferences|profile|email)|email preferences|view (it |this )?(in|on) (your |the )?(browser|web)|view online|web version|read (it |this )?(in|on) (the )?(app|browser|web)|open in app|get the app|download the app|forward (this|to a friend)|refer a friend|leave a comment|privacy policy|terms of (service|use)|contact us|start writing|powered by|follow (us|me)|address book|whitelist)\b/i;
// one-word buttons, only when they are the whole label ("Share", "Like now")
const FURNITURE_WORD = /^\W*(share|share this( post| email)?|like|comment|comments|reply|restack|tweet|subscribe|subscribe now|upgrade|upgrade to paid|pledge|donate|sponsor|advertise|sign up|sign in|log ?in|terms|privacy|preferences|confirm|verify)\W*$/i;
const FURNITURE_URL = /(unsubscribe|\/unsub|opt[-_]?out|list-manage\.com\/(profile|unsubscribe|vcard|about)|\/preferences|\/manage|\/account|\/settings|\/subscribe\b|\/signup|\/sign-up|\/login|\/sign-in|\/app-link|\/share\b|[?&]action=share|[?&]action=(like|restack|comment)|\/comments\b|\/comment\/|mailto:|tel:|\/privacy|\/terms|\/vcard|substack\.com\/(app|refer|signup)|\/refer\b|\/survey\/|\/archive\b|\/listen\b|\/gift\b|\/perks\b|\/api\/v1\/|\/p\/top-posts\b|[?&]embedding_publication_id=|substack\.com\/(@|profile\/)|open\.substack\.com\/(pub|users)\/|masterclass\.com\/[a-z]*substack|\.(png|jpe?g|gif|svg|webp|ico)(\?|$))/i;
// image and asset hosts (Substack's CDN paths end in an encoded URL, not an extension)
const ASSET_HOST = /(^|\.)(substackcdn\.com|bucketeer-[\w-]+\.s3\.amazonaws\.com|beehiiv-images-production\.s3\.amazonaws\.com|media\.beehiiv\.com|cdn\.mcauto-images-production\.sendgrid\.net|gravatar\.com)$/i;

/** The newsletter's own links, judged on what is visible before following anything. */
export function isFurniture(l: Link): boolean {
  let u: URL;
  try { u = new URL(l.url); } catch { return true; }
  const host = u.hostname.toLowerCase().replace(/^www\./, "");
  if (SOCIAL.test(host) || SOCIAL.test(host + u.pathname.replace(/\/$/, ""))) return true;
  if (FURNITURE_URL.test(l.url) || ASSET_HOST.test(host)) return true;
  // a site's home page is never a paper or an article (the newsletter's own, mostly)
  if (u.pathname.replace(/\/+$/, "") === "" && !u.search) return true;
  // short furniture labels ("Share", "Unsubscribe here"); a long headline that
  // merely contains "comment" or "share" is a real link
  const t = l.text.trim();
  if (t && ((t.length <= 80 && FURNITURE_TEXT.test(t)) || FURNITURE_WORD.test(t))) return true;
  return false;
}

/** A tracker that carries its target in a query parameter (Google, Outlook
 * safelinks, many ESPs): the target, unwrapped as deep as it goes. */
export function unwrapParam(url: string): string {
  for (let i = 0; i < 4; i++) {
    let u: URL;
    try { u = new URL(url); } catch { return url; }
    let next = "";
    for (const k of ["url", "u", "q", "target", "redirect", "redirect_url", "redirect_uri", "dest", "destination", "link", "to", "r"]) {
      const val = u.searchParams.get(k);
      if (val && /^https?:\/\//i.test(val)) { next = val; break; }
      if (val && /^https?%3a/i.test(val)) { next = decodeURIComponent(val); break; }
    }
    if (!next) return url;
    url = next;
  }
  return url;
}

const TRACKER_HOSTS = /(^|\.)(list-manage\.com|mailchi\.mp|ct\.sendgrid\.net|sendgrid\.net|mandrillapp\.com|beehiiv\.com|convertkit-mail\d*\.com|ck\.page|kit-mail\d*\.com|mailerlite\.com|mlsend\.com|mailgun\.org|hubspotlinks\.com|hs-sites\.com|hubspotemail\.net|sparkpostmail\.com|cmail\d+\.com|createsend\d*\.com|exacttarget\.com|rs6\.net|mjt\.lu|klclick\d*\.com|t\.co|bit\.ly|lnkd\.in|buff\.ly|ow\.ly|tinyurl\.com|aweber\.com|getrevue\.co|email\.mg\..+|links\..+|click\..+|clicks\..+|track\..+|tracking\..+|trk\..+|email\..+|e\..+|go\..+|l\..+)$/i;

/** Hosts (or Substack's /redirect/ path) whose target only a redirect reveals. */
export function isTracker(url: string): boolean {
  let u: URL;
  try { u = new URL(url); } catch { return false; }
  const host = u.hostname.toLowerCase();
  if (/(^|\.)substack\.com$/.test(host) && /^\/redirect\//.test(u.pathname)) return true;
  if (/^\/(ss\/c|c|r|l|click|track|redirect|t)\//i.test(u.pathname) && /(beehiiv|mail|email|link|click|track)/i.test(host)) return true;
  return TRACKER_HOSTS.test(host);
}

const DROP_PARAMS = /^(utm_.*|fbclid|gclid|mc_cid|mc_eid|ref|ref_src|source|s|share|via|r|_hsenc|_hsmi|mkt_tok|publication_id|post_id|isfreemail|triedredirect|token|j)$/i;

/** The target with tracking parameters removed (a stable form to store). */
export function tidy(url: string): string {
  try {
    const u = new URL(url);
    for (const k of [...u.searchParams.keys()]) if (DROP_PARAMS.test(k)) u.searchParams.delete(k);
    u.hash = "";
    return u.toString();
  } catch {
    return url;
  }
}

/** Is this a subscription-confirmation email, and which links confirm it? */
export function confirmation(subject: string, text: string, links: Link[]): { is: boolean; links: string[] } {
  const ask = /(confirm|verify|activate|complete) (your |the )?(subscription|email|sign[ -]?up|address)|double opt[- ]?in|confirm (that )?you want|please confirm|bevestig/i;
  if (!ask.test(subject) && !ask.test(text.slice(0, 3000))) return { is: false, links: [] };
  const ok = links.filter((l) => /\b(confirm|verify|activate|yes,? (subscribe|sign me up)|bevestig)/i.test(l.text)
    || /(confirm|verify|activate|opt[-_]?in)/i.test(l.url.replace(/^https?:\/\/[^/]+/, "")))
    .filter((l) => !/unsubscribe|opt[-_]?out/i.test(l.url + " " + l.text));
  return { is: ok.length > 0, links: ok.map((l) => l.url).slice(0, 3) };
}

const PLATFORMS = /(^|\.)(substack\.com|beehiiv\.com|mail\.beehiiv\.com|ghost\.io|buttondown\.email|buttondown\.com|convertkit\.com|kit\.com|mailerlite\.com|mailchimp\.com|mcsv\.net)$/i;

/** A name for the newsletter: the sender's display name, or for a platform
 * address without one (aisnakeoil@substack.com) the account, never "substack.com". */
export function newsletterName(fromName: string | undefined, from: string): string {
  const name = (fromName || "").trim();
  if (name) return name;
  const [local, domain = ""] = from.split("@");
  if (PLATFORMS.test(domain) && local && !/^(no-?reply|hello|info|newsletter|team|mail)$/i.test(local)) return local;
  return domain || from;
}
