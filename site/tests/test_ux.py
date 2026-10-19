"""Regression checks for generated pages, public payloads and Quarto integration.
Run after `python3 site/build.py`: python3 -m unittest discover -s site/tests -v
"""
import base64
import gzip
import importlib.util
import json
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote,urlsplit
SITE=Path(__file__).resolve().parents[1]
ROOT=SITE.parent
sys.path.insert(0,str(SITE))
import ux
from wrap_paper import wrap

class Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='a' and a.get('href'):self.links.append(a['href'])

class SiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home=(ROOT/'_site/index.html').read_text()
        encoded=re.search(r'<script id="ux-data"[^>]*>(.*?)</script>',cls.home,re.S)[1]
        cls.records=json.loads(gzip.decompress(base64.b64decode(encoded)))
    def test_every_content_page_gets_shared_shell(self):
        pages=list((ROOT/'_site').rglob('*.html'));count=0
        for p in pages:
            text=p.read_text()
            if 'http-equiv="refresh"' in text:continue
            count+=1
            with self.subTest(page=str(p.relative_to(ROOT/'_site'))):
                self.assertEqual(text.count('<main id="main"'),1)
                self.assertIn('id="ux-data"',text)
                self.assertIn('id="ux-script"',text)
                self.assertIn('Skip to content',text)
                self.assertIn('aria-label="Search the guide"',text)
        self.assertGreater(count,350)
    def test_no_private_fields_in_preview_or_search_payload(self):
        denied={'score','scores','decision','appraisal','subscribers','email'}
        def check(value):
            if isinstance(value,dict):
                self.assertFalse(denied.intersection(value))
                for v in value.values():check(v)
            elif isinstance(value,list):
                for v in value:check(v)
        check(self.records)
        for route in ("research", "news"):
            self.assertNotIn('"sc":',(ROOT/"_site"/route/"index.html").read_text())
    def test_paper_payload_matches_published_pages(self):
        papers=[r for r in self.records if r['kind']=='paper']
        self.assertEqual(len(papers),len(list((ROOT/'_site/research/p').glob('*/index.html'))))
        for r in papers:self.assertTrue((ROOT/'_site'/r['path']/'index.html').exists())
    def test_claim_denominators_and_unknown_exclusion(self):
        authors=[r for r in self.records if r['kind']=='author']
        for c in [r for r in self.records if r['kind']=='claim']:
            counts=dict.fromkeys(('agree','mixed','disagree'),0)
            for a in authors:
                s=next(s for s in a['positions'] if s['claim']==c['id'])
                key=s['value'].removeprefix('lean_')
                if key in counts:counts[key]+=1
            self.assertEqual(counts,c['counts'])
            self.assertLessEqual(sum(counts.values()),len(authors))
    def test_local_links_on_all_generated_pages_resolve(self):
        missing=[]
        for page in (ROOT/'_site').rglob('*.html'):
            parser=Links();parser.feed(page.read_text())
            for href in parser.links:
                u=urlsplit(href)
                if u.scheme or u.netloc or not u.path or u.path.startswith('/'):continue
                target=page.parent/unquote(u.path)
                if not target.exists():missing.append((str(page.relative_to(ROOT/'_site')),href))
        self.assertEqual(missing,[])
    def test_quarto_wrapper_keeps_article_and_shared_ui(self):
        shell='<main id="main">placeholder</main><script id="ux-data">data</script>'
        manuscript='<main id="quarto-document-content"><h1>Paper</h1><p>Evidence</p><img src="data:image/png;base64,a"></main>'
        result=wrap(shell,manuscript)
        self.assertIn('Evidence',result);self.assertIn('data:image/png',result)
        self.assertIn('ux-data',result);self.assertNotIn('placeholder',result)
        with self.assertRaises(ValueError):wrap(shell,'<p>Broken render</p>')
    def test_charts_and_search_remain_present(self):
        for text in ('ux-search','ux-question','Exact claims, counts and coverage','40% less time','29.79% less time','not a pooled average','not confidence intervals'):
            self.assertIn(text,self.home)
        self.assertTrue((ROOT/'_site/search/index.html').exists())
    def test_network_mobile_css_is_not_lost(self):
        text=(ROOT/'_site/authors/network/index.html').read_text()
        self.assertIn('.net-stage canvas',text)
        self.assertIn('net-viewport',text)
        self.assertRegex(text,r'\.net-viewport \.net-card\s*\{\s*position:\s*static')
        self.assertIn('.au-grid',text)

if __name__=='__main__':unittest.main()
