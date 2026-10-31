"""Shared UX layer: search, reading panel and charts.

The page carries no content payload: ux.js reads the published records from
the Convex API (`API`, the backend URL) at runtime. RECORDS stays build-side,
for author links and the charts."""
import html
import json
import re
import unicodedata
from pathlib import Path
HERE = Path(__file__).parent
RECORDS = []
CLAIMS = []
EVIDENCE = []
TOTAL = 0
API = ""

def configure(papers, news, graph, people, stances, notes, explainers, slugs, refs, evidence, questions, api=""):
    global RECORDS, CLAIMS, EVIDENCE, TOTAL, API
    records = []
    nodes = (graph or {}).get('nodes', [])
    TOTAL = len(nodes)
    by_name = {normalize_name(n['name']): n['id'] for n in nodes}
    def source(r):
        p = refs.get(r.get('paper_key')) or r.get('paper') or r
        return {'title': p.get('title') or p.get('quote') or 'Supporting source', 'url': p.get('url') or '', 'date': p.get('date') or ''}
    for p in papers:
        ex = explainers.get(p['key']) or {}
        records.append({'kind':'paper','id':p['key'],'title':p.get('title') or '', 'path':'research/p/'+slugs[p['key']]+'/', 'url':p.get('url') or '',
          'by':', '.join(a.get('name','') for a in p.get('authors') or []),
          'authors':[by_name[normalize_name(a['name'])] for a in p.get('authors') or [] if normalize_name(a.get('name','')) in by_name],
          'date':p.get('date') or '', 'venue':p.get('venue') or p.get('source') or '', 'summary':p.get('summary') or '',
          'abstract':p.get('abstract') or '', 'theme':p.get('theme') or '',
          'explainer':{k:ex.get(k) or '' for k in ('question','approach','findings','limitations','method_type')}})
    for n in nodes:
        aid=n['id']; bio=people.get(aid) or {}; positions=[]
        for claim, question in questions.items():
            s=stances.get((aid,claim)) or {}
            positions.append({'claim':claim,'question':question,'value':s.get('stance') or 'unknown','rationale':s.get('rationale') or '', 'sources':[source(r) for r in s.get('evidence') or []]})
        records.append({'kind':'author','id':aid,'title':n['name'],'path':'authors/'+aid+'/' if aid in people else 'authors/network/#map='+aid,
          'summary':re.sub(r'\[([^]]+)\]\([^)]+\)', r'\1', bio.get('bio_md') or '').replace('**', ''), 'by':bio.get('role_line') or n.get('inst') or '', 'positions':positions,'sources':[source(r) for r in bio.get('sources') or []]})
    CLAIMS=[]
    for claim,question in questions.items():
        counts=dict.fromkeys(('agree','mixed','disagree'),0)
        for n in nodes:
            key=(stances.get((n['id'],claim)) or {}).get('stance','').removeprefix('lean_')
            if key in counts: counts[key]+=1
        row={'kind':'claim','id':claim,'title':question,'path':'debate/'+claim+'/', 'summary':(notes.get(claim) or {}).get('summary_md') or '', 'counts':counts,'claim':(graph or {}).get('claims',{}).get(claim,question)}
        CLAIMS.append(row);records.append(row)
    for n in news:
        records.append({'kind':'news','id':n['key'],'title':n.get('title') or '', 'url':n.get('url') or '', 'summary':n.get('summary') or '', 'by':n.get('outlet') or '', 'date':n.get('date') or ''})
    RECORDS=records;EVIDENCE=evidence;API=api

def scripts(root):
    return '<script id="ux-data" type="application/json" data-root="'+html.escape(root,quote=True)+'" data-api="'+html.escape(API,quote=True)+'"></script><script id="ux-script">'+(HERE/'ux.js').read_text()+'</script>'

def search_html(hero=False,quiet=False):
    intro=('<div class="ux-eyebrow">A guide to AI &amp; the economy</div><h1>Understand what AI is changing.<br>Follow the evidence.</h1><p class="sub">A research guide to AI’s impact on jobs, productivity and inequality. Explore the studies, understand researchers’ perspectives, and see where the evidence is still unsettled.</p>') if hero else ''
    # quiet: the calm home hero leaves out the suggestions and help line
    extra='' if quiet else '<div class="ux-suggestions">Try <button type="button" data-query="jobs">Jobs</button><button type="button" data-query="productivity">Productivity</button><button type="button" data-query="Acemoglu">Acemoglu</button></div><p class="small muted" id="ux-search-help">Search the published papers, news, researchers and five debates in this guide. Summaries are AI-written and link to their sources.</p>'
    root='.' if hero else '..'
    return f'''<section class="ux-hero">{intro}<form class="ux-search" role="search" data-canonical action="{root}/search/"><label for="ux-query">What would you like to understand?</label><div class="ux-search-field"><input id="ux-query" name="q" type="search" placeholder="Topic, paper or researcher" {'aria-describedby="ux-search-help"' if not quiet else ''} autocomplete="off"><button type="submit">Search</button></div></form>{extra}{'' if quiet else f'<p class="hero-paths"><a href="{root}/index.html#h-questions">Start with a question</a><a href="{root}/research/">Browse all research</a></p>'}</section><section id="ux-results" hidden aria-label="Search results"></section>'''

def charts(root='.',claim=None):
    """Evidence figures (productivity only): observed task results and model
    projections. Documented positions are shown by build.stance_bar instead."""
    esc=html.escape
    if claim and claim!='productivity':return ''
    bars=[]
    for r in EVIDENCE:
        if r.get('study_id') not in ('noy2023','bono2024a'):continue
        v=float(r['effect_pct'])
        bars.append(f'<div class="ux-study"><a href="{esc(r["url"],quote=True)}">{esc(r["authors_short"])}, {r["year"]}</a><div class="ux-chart-track"><span class="ux-estimate" style="width:{v/60*100}%"></span></div><p class="small"><strong>{v:.3g}% less time</strong> · {esc(r["setting"])} · {esc(r["publication_status"])}</p></div>')
    out=f'<figure class="ux-chart"><figcaption><h3>Less time on selected tasks</h3></figcaption><p>Reported reduction in completion time, on a scale of 0 to 60%.</p>{"".join(bars)}<p class="small muted">Two examples, not a pooled average. Tasks, tools and participants differ; these results do not measure whole-economy productivity. <a href="{root}/data/evidence_table.csv">Source: coded evidence table</a></p></figure>'
    forecasts=[]
    for r in EVIDENCE:
        if not r.get('macro_pp_low'):continue
        low,high=float(r['macro_pp_low']),float(r['macro_pp_high']);value=f'{low:g}' if low==high else f'{low:g} to {high:g}'
        measure='total factor productivity, annualized from a ten-year estimate' if r['study_id']=='acemoglu2024' else 'labor productivity'
        forecasts.append(f'<div class="ux-study"><a href="{esc(r["url"],quote=True)}">{esc(r["authors_short"])}, {r["year"]}</a><div class="ux-chart-track"><span class="ux-range" style="left:{low/1.5*98}%;width:{max(.5,(high-low)/1.5*98)}%"></span></div><p class="small"><strong>{value} percentage points a year</strong> · {esc(r["setting"])} · {measure}</p></div>')
    return out+f'<figure class="ux-chart"><figcaption><h3>Economy-wide forecasts depend on assumptions</h3></figcaption><p>Extra annual productivity growth, on a scale of 0 to 1.5 percentage points.</p>{"".join(forecasts)}<p class="small muted">Three coded estimates, not the full forecast literature. Ranges describe scenarios, not confidence intervals. Geographies and horizons differ; total factor productivity and labor productivity are distinct measures. <a href="{root}/data/evidence_table.csv">Source values and methodology</a></p></figure>'


def normalize_name(value):
    return ''.join(c for c in unicodedata.normalize('NFD', value).casefold() if not unicodedata.combining(c))

def author_path(name):
    match = next((r for r in RECORDS if r['kind'] == 'author' and normalize_name(r['title']) == normalize_name(name)), None)
    return match['path'] if match else ''
