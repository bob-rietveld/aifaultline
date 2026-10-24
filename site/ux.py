"""Shared UX layer: the page config tag and ux.js.

The page carries no content payload: ux.js reads the published records from
the Convex API (`API`, the backend URL) at runtime. RECORDS stays build-side,
for author links."""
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
        records.append({'kind':'author','id':aid,'title':n['name'],'path':'authors/'+aid+'/' if aid in people else '',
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

def normalize_name(value):
    return ''.join(c for c in unicodedata.normalize('NFD', value).casefold() if not unicodedata.combining(c))

def author_path(name):
    match = next((r for r in RECORDS if r['kind'] == 'author' and normalize_name(r['title']) == normalize_name(name)), None)
    return match['path'] if match else ''
