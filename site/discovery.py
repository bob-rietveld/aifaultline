"""One list pattern for research, news and researchers (design brief, 2026-10-24).

Every row is server-rendered HTML, so a list reads completely with JavaScript
off. discovery.js only filters (a search box and a Question select) and pages
the rows 20 at a time. No curation scores leave the build: rows carry only
their published text, the questions they bear on and, for search, a few
extra words (authors, affiliation).
"""
import html
import re
from pathlib import Path

LABELS = {"productivity": "Productivity", "jobs": "Jobs", "inequality": "Inequality",
          "regulation": "Rules", "pace": "Pace"}

esc = html.escape


def question_control():
    return ('<label class="field">Question<select id="question" name="question">'
            '<option value="">All questions</option>' + ''.join(
                f'<option value="{key}">{label}</option>' for key, label in LABELS.items())
            + '</select></label>')


_ABBREV = re.compile(r"(?:\b(?:[A-Z]\.){1,3}|\b(?:e\.g|i\.e|et al|vs|Dr|Mr|Ms|Mrs|No|Fig|Inc|Co|St))\.?$")


def first_sentence(text):
    """The first sentence of plain text, not split after initials or
    common abbreviations ("U.S.", "e.g.", "et al.")."""
    text = re.sub(r"\s+", " ", text or "").strip()
    for m in re.finditer(r"[.!?](?=[\"'”’)]?\s+[A-Z\"“(])", text):
        head = text[:m.end()]
        if _ABBREV.search(head):
            continue
        return head.rstrip()
    return text


def plain(text):
    """Markdown-light text → plain: links keep their words, emphasis goes."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text or "")
    return re.sub(r"[*_`]", "", text)


def summary_sentence(text, limit=160, source=""):
    """One plain sentence of at most `limit` characters for a list row. Ends at
    the sentence when it fits, else at the last clause or word that does (with
    an ellipsis), never mid-word. "<Outlet> reports that X" becomes "X" only
    when the subject is the row's own outlet, so nothing is misattributed."""
    s = first_sentence(plain(text))
    if source:
        m = re.match(r"(?:The\s+)?(.{2,40}?)\s+reports\s+that\s+(.+)$", s)
        if m and m.group(1).casefold().removeprefix("the ") == source.casefold().removeprefix("the "):
            s = m.group(2)[:1].upper() + m.group(2)[1:]
    if len(s) <= limit:
        return s
    cut = s[:limit - 1]
    clause = max(cut.rfind(", "), cut.rfind("; "), cut.rfind(" — "), cut.rfind(": "))
    if clause >= limit // 2:
        return cut[:clause].rstrip(" ,;:—") + "…"
    return cut[:cut.rfind(" ")].rstrip(" ,;:—") + "…"


# Acronyms that keep their case when an all-caps title is shown in Title Case.
ACRONYMS = {"AI", "US", "USA", "UK", "EU", "OECD", "GDP", "IMF", "ILO", "NBER", "CEO", "IT", "ICT",
            "LLM", "GPT", "TFP", "R&D", "G7", "G20", "UN", "WEF", "MIT", "AGI", "STEM", "HR"}
SMALL = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to", "vs", "with"}


def display_title(title):
    """All-caps titles (some sources shout) in Title Case; acronyms keep their case."""
    letters = [c for c in title if c.isalpha()]
    if len(letters) < 8 or any(c.islower() for c in letters):
        return title
    words = []
    for i, w in enumerate(title.split(" ")):
        first = not i or words[-1].endswith((":", "?", "—"))
        core = re.sub(r"[^\w&]", "", w).upper()
        if core in ACRONYMS:
            words.append(w)
        elif core.endswith("S") and core[:-1] in ACRONYMS:  # LLMS -> LLMs
            words.append(w[:-1] + "s")
        elif not first and w.lower() in SMALL:
            words.append(w.lower())
        else:
            words.append(w[:1] + w[1:].lower())
    return " ".join(words)


def row(title, href, summary="", meta="", questions=(), search="", external=False):
    """One ruled row: a title link, one plain sentence and one grey meta line."""
    attrs = f' data-q="{esc(" ".join(questions))}"' if questions else ""
    if search:
        attrs += f' data-s="{esc(search)}"'
    rel = ' rel="noopener"' if external else ""
    title = display_title(title)
    t = f'<a class="t" href="{esc(href)}"{rel}>{esc(title)}</a>' if href else f'<span class="t">{esc(title)}</span>'
    return (f'<li{attrs}>{t}' + (f'<p class="s">{esc(summary)}</p>' if summary else "")
            + (f'<p class="meta">{esc(meta)}</p>' if meta else "") + "</li>")


def list_page(h1, lead, rows, noun, verb="matches", placeholder="", prev="Newer", next_="Older"):
    """h1, one lead sentence, a search box and the Question select, the rows,
    and an empty state that points back to the five questions."""
    tries = ", ".join(f'<a href="../debate/{k}/">{v.lower()}</a>' for k, v in LABELS.items())
    return f'''<h1>{esc(h1)}</h1>
<p class="lead">{lead}</p>
<form class="list-controls" role="search" action="./" hidden>
<label class="field grow">Search {esc(noun)}<input type="search" id="q" name="q" placeholder="{esc(placeholder)}" autocomplete="off"></label>
{question_control()}
</form>
<ul class="rows" id="list" data-prev="{esc(prev)}" data-next="{esc(next_)}" data-none="No {esc(noun)} {verb}">{"".join(rows)}</ul>
<p id="empty" hidden><span id="echo"></span> Try one of the five questions: {tries}.</p>
<nav class="pager" id="pager" aria-label="Pages"></nav>
<script>{Path(__file__).with_name('discovery.js').read_text()}</script>'''
