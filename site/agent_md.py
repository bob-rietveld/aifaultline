"""Markdown for agents: a plain markdown copy of every page's main content.

`site/build.py: build_robots_and_sitemap` writes `index.md` next to each
listed `index.html` and links it from the page head
(`<link rel="alternate" type="text/markdown">`). The Cloudflare Worker in
`cloudflare/markdown-worker.js` serves it for requests that send
`Accept: text/markdown`; browsers keep getting HTML. Stdlib only.
"""
import html
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

SKIP = {"script", "style", "noscript", "form", "button", "input", "select",
        "textarea", "template", "nav", "dialog", "iframe", "canvas"}
BLOCK = {"p", "div", "section", "article", "figure", "figcaption", "header",
         "footer", "aside", "main", "ul", "ol", "table", "blockquote", "dl",
         "dd", "dt", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "hr", "details"}
VOID = {"br", "hr", "img", "input", "meta", "link", "source", "wbr", "area", "col"}


class _Md(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.out = []          # finished blocks
        self.buf = []          # inline text of the current block
        self.skip = 0          # depth inside skipped elements
        self.lists = []        # stack of [kind, counter]
        self.links = []        # stack of hrefs (None when not a link)
        self.table = None      # list of rows, each a list of cell strings
        self.cell = None
        self.quote = 0
        self.pre = False
        self.in_li = 0
        self.block_link = False  # the open link wraps block content (a card)
        self.ems = []          # per <em>/<i>: whether it wrote a * marker

    # -- helpers
    def _text(self):
        t = "".join(self.buf)
        self.buf = []
        if self.pre:
            return t.strip("\n")
        t = re.sub(r"[ \t\r\f\v]*\n[ \t\r\f\v]*", "\n", t)
        t = re.sub(r"[ \t\r\f\v]+", " ", t)
        return "\n".join(line.strip() for line in t.split("\n")).strip()

    def _flush(self, prefix=""):
        t = self._text()
        if not t:
            return
        if self.quote:
            t = "\n".join("> " + line for line in t.split("\n"))
        self.out.append(prefix + t)

    # -- parser hooks
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.skip:
            if tag not in VOID:
                self.skip += 1
            return
        if tag in SKIP or "hidden" in a or a.get("aria-hidden") == "true":
            if tag not in VOID:
                self.skip = 1
            return
        if tag == "svg":  # charts: keep only their accessible description
            label = a.get("aria-label")
            self.skip = 1
            if label:
                self._flush()
                self.out.append(f"[Chart: {label.strip()}]")
            return
        if self.table is not None:
            if tag == "tr":
                self.table.append([])
            elif tag in ("td", "th"):
                self.cell = []
                self.buf = self.cell
            elif tag == "a":
                self.links.append(a.get("href"))
                self.buf.append("[")
            elif tag == "br":
                self.buf.append(" ")
            return
        if tag in ("ul", "ol") and self.in_li:
            self._emit_li()
        elif tag == "li":
            self._flush()
            self.in_li += 1
        elif tag in BLOCK and (self.in_li or self.links):
            self.buf.append(" ")
            if self.links:
                self.block_link = True
        elif tag in BLOCK:
            self._flush()
        if tag == "table":
            self.table = []
        elif tag in ("ul", "ol"):
            self.lists.append([tag, 0])
        elif tag == "li":
            if self.lists:
                self.lists[-1][1] += 1
        elif tag == "blockquote":
            self.quote += 1
        elif tag == "pre":
            self.pre = True
        elif tag == "hr":
            self.out.append("---")
        elif tag == "br":
            self.buf.append("\n")
        elif tag == "a":
            self.links.append(a.get("href"))
            self.buf.append("[")
        elif tag in ("strong", "b"):
            self.buf.append("**")
        elif tag in ("em", "i"):
            self.ems.append(not a.get("class"))
            if self.ems[-1]:
                self.buf.append("*")
        elif tag == "span" and self.buf and not self.buf[-1][-1:].isspace():
            self.buf.append(" ")
        elif tag == "code" and not self.pre:
            self.buf.append("`")
        elif tag == "img" and a.get("alt"):
            self.buf.append(a["alt"])

    def _emit_li(self):
        depth = max(len(self.lists) - 1, 0)
        kind, n = self.lists[-1] if self.lists else ("ul", 0)
        t = self._text()
        if t:
            mark = f"{n}." if kind == "ol" else "-"
            self.out.append("  " * depth + mark + " " + re.sub(r"\s+", " ", t))

    def handle_endtag(self, tag):
        if self.skip:
            if tag not in VOID:
                self.skip -= 1
            return
        if self.table is not None:
            if tag in ("td", "th") and self.cell is not None:
                cell = re.sub(r"\s+", " ", "".join(self.cell)).strip().replace("|", "\\|")
                if self.table:
                    self.table[-1].append(cell)
                self.cell = None
                self.buf = []
            elif tag == "a":
                self._close_link()
            elif tag == "table":
                self._emit_table()
            return
        if tag == "a":
            self._close_link()
            if self.block_link and not self.links:
                self.block_link = False
                if not self.in_li:
                    self._flush()
        elif tag in ("strong", "b"):
            self.buf.append("**")
        elif tag in ("em", "i"):
            if self.ems and self.ems.pop():
                if self.buf and self.buf[-1] == "*":
                    self.buf.pop()  # empty
                else:
                    self.buf.append("*")
        elif tag == "code" and not self.pre:
            self.buf.append("`")
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._flush("#" * int(tag[1]) + " ")
        elif tag == "li":
            self._emit_li()
            self.in_li = max(self.in_li - 1, 0)
        elif tag in ("ul", "ol"):
            self._flush()
            if self.lists:
                self.lists.pop()
        elif tag == "blockquote":
            self._flush()
            self.quote = max(self.quote - 1, 0)
        elif tag == "pre":
            t = self._text()
            self.pre = False
            if t:
                self.out.append("```\n" + t + "\n```")
        elif tag in BLOCK and (self.in_li or self.links):
            self.buf.append(" ")
        elif tag in BLOCK:
            self._flush()

    def _close_link(self):
        href = self.links.pop() if self.links else None
        text = "".join(self.buf)
        start = text.rfind("[")
        inner = re.sub(r"\s+", " ", text[start + 1:]).strip() if start >= 0 else ""
        if start < 0:
            return
        joined = text[:start]
        if href and inner and not href.startswith(("javascript:", "#")):
            joined += f"[{inner}]({urljoin(self.base, href)})"
        else:
            joined += inner
        self.buf[:] = [joined]
        if self.cell is not None:
            self.cell = self.buf

    def _emit_table(self):
        rows = [r for r in (self.table or []) if any(c for c in r)]
        self.table = None
        if not rows:
            return
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
        lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
        self.out.append("\n".join(lines))

    def handle_data(self, data):
        if self.skip:
            return
        self.buf.append(data)

    def result(self):
        self._flush()
        text = "\n\n".join(b for b in self.out if b.strip())
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = text.replace("index.html#", "#").replace("/index.html)", "/)")
        return text.strip() + "\n"


def _meta(page, name):
    m = re.search(rf'<meta name="{name}" content="([^"]*)"', page)
    return html.unescape(m.group(1)) if m else ""


def page_markdown(page, url):
    """Markdown for one built page: front matter, then its <main> content."""
    i, j = page.find("<main"), page.rfind("</main>")
    body = page[i:j] if i >= 0 and j > i else page
    p = _Md(url)
    p.feed(body)
    p.close()
    title = re.search(r"<title>(.*?)</title>", page, re.S)
    title = html.unescape(title.group(1).strip()) if title else ""
    desc = _meta(page, "description")
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    front = f'---\ntitle: "{esc(title)}"\nurl: {url}\n'
    if desc:
        front += f'description: "{esc(desc)}"\n'
    return front + "---\n\n" + p.result()


MD_LINK = '<link rel="alternate" type="text/markdown" href="index.md">'


def write_page(index_html, url):
    """Write index.md beside one built index.html and link it from its head."""
    page = index_html.read_text(encoding="utf-8")
    md = page_markdown(page, url)
    index_html.with_name("index.md").write_text(md, encoding="utf-8")
    if MD_LINK not in page and "</title>" in page:  # pages omit </head>
        index_html.write_text(page.replace("</title>", "</title>\n" + MD_LINK, 1), encoding="utf-8")
    return md


if __name__ == "__main__":  # re-run for one page a later build step rewrote (/paper/)
    import os
    import sys
    from pathlib import Path
    site = (os.environ.get("SITE_URL", "").strip().rstrip("/") or "https://aifaultline.com")
    if not site.startswith(("http://", "https://")):
        site = "https://" + site
    out = Path(sys.argv[1])  # e.g. _site
    for rel in sys.argv[2:]:  # e.g. paper
        write_page(out / rel / "index.html", f"{site}/{rel.strip('/')}/")
