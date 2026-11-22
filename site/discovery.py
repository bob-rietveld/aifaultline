"""Shared, published-only collection browser. No curation scores leave the build."""
import html
import json
from pathlib import Path

LABELS = {"productivity": "Productivity", "jobs": "Jobs", "inequality": "Inequality",
          "regulation": "Regulation", "pace": "Pace"}


def question_control():
    return ('<label class="discovery-field">Question<select id="question">'
            '<option value="">All five questions</option>' + ''.join(
                f'<option value="{key}">{label}</option>' for key, label in LABELS.items())
            + '</select></label>')


def argument_control(arguments):
    """The Argument filter (the main arguments on a question, coded per paper)."""
    if not arguments:
        return ""
    return ('<label class="discovery-field">Argument<select id="argument">'
            '<option value="">All arguments</option>' + ''.join(
                f'<option value="{html.escape(a, quote=True)}" data-question="{q}">{html.escape(label)}</option>'
                for q, a, label in arguments) + '</select></label>')


def browser(records, kind, list_js, arguments=None):
    paper = kind == "paper"
    intro = ('Find a study, understand its findings, and follow the evidence.' if paper else
             'Follow the latest coverage and podcasts on the five questions.')
    options = [('standing', 'Source'), ('theme', 'Theme'), ('source', 'Publisher')] if paper else [
        ('source', 'Publisher'), ('region', 'Region'), ('kind', 'Format')]
    filters = ''.join(f'<label class="discovery-field">{label}<select id="{key}">'
                      f'<option value="">All {label.lower()}s</option></select></label>'
                      for key, label in options)
    payload = json.dumps({'kind': kind, 'records': records}, ensure_ascii=False).replace('<', '\\u003c')
    return f'''<h1>{'Research' if paper else 'News'}</h1>
<p class="sub">{intro} <a href="../index.html#h-questions">Start with a question</a>.</p>
<div class="controls discovery-controls">
<label class="discovery-field discovery-query">Search {'research' if paper else 'news'}
<input type="search" id="q" placeholder="{'Title, author or keyword' if paper else 'Title, publisher or keyword'}"></label>
{question_control()}{argument_control(arguments)}{filters}
<label class="discovery-field">Sort<select id="sort" data-default="{'collection' if paper else 'newest'}">{'<option value="collection">Key papers first</option>' if paper else ''}<option value="newest">Newest first</option>
{'<option value="standing">Top sources first</option><option value="cites">Most cited</option>' if paper else '<option value="collection">Collection order</option>'}</select></label>
{'<label class="chk"><input type="checkbox" id="savedonly"> Saved papers</label>' if paper else ''}
</div>
<p id="question-context" class="small muted">Question filters use documented topic tags; they do not imply agreement with a claim.</p>
<p id="count" class="count-line" role="status" tabindex="-1"></p>
{'<section id="comparison" class="comparison" hidden aria-label="Compare selected papers"></section>' if paper else ''}
<div id="list"></div><nav id="pager" class="pager" aria-label="Pages of {'papers' if paper else 'news'}"></nav>
<p class="small muted discovery-note">Summaries are <a href="../about/">AI-written and evidence-cited</a>. {'Saved papers stay in this browser.' if paper else ''} Collection order follows the guide’s curation, not keyword relevance{', with papers from top sources first (<a href="../about/#source-ranking">how sources are ranked</a>)' if paper else ''}.</p>
<script id="data" type="application/json">{payload}</script>
<script>{list_js}</script><script>{Path(__file__).with_name('discovery-rules.js').read_text()}</script><script>{Path(__file__).with_name('discovery.js').read_text()}</script>'''
