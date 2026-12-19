"""Regression checks for generated pages, the API-backed UX shell and Quarto integration.
Run after `python3 site/build.py`: python3 -m unittest discover -s site/tests -v
"""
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
    def test_robots_and_sitemap(self):
        import xml.etree.ElementTree as ET
        robots=(ROOT/'_site/robots.txt').read_text()
        self.assertIn('User-agent: *',robots);self.assertIn('Allow: /',robots)
        self.assertEqual(robots.count('Content-Signal: search=yes, ai-input=yes, ai-train=no'),robots.count('Allow: /'))
        for bot in ('GPTBot','OAI-SearchBot','ClaudeBot','Claude-Web','Google-Extended'):
            self.assertIn(f'User-agent: {bot}\n',robots)
        sm=re.search(r'^Sitemap: (\S+)/sitemap\.xml$',robots,re.M)
        self.assertTrue(sm)
        site=sm.group(1)
        ns='{http://www.sitemaps.org/schemas/sitemap/0.9}'
        locs=[e.text for e in ET.parse(ROOT/'_site/sitemap.xml').getroot().iter(ns+'loc')]
        self.assertIn(site+'/',locs);self.assertIn(site+'/research/',locs)
        self.assertEqual(len(locs),len(set(locs)))
        for loc in locs:  # every entry is a real page, never a redirect or held stub
            page=ROOT/'_site'/unquote(loc[len(site)+1:])/'index.html'
            with self.subTest(loc=loc):
                self.assertTrue(page.exists())
                self.assertNotIn('http-equiv="refresh"',page.read_text()[:4000])
        self.assertNotIn(site+'/start/',locs)
    def test_markdown_copy_of_every_listed_page(self):
        import xml.etree.ElementTree as ET
        ns='{http://www.sitemaps.org/schemas/sitemap/0.9}'
        locs=[e.text for e in ET.parse(ROOT/'_site/sitemap.xml').getroot().iter(ns+'loc')]
        site=locs[0].split('/',3)[:3];site='/'.join(site)
        for loc in locs:
            d=ROOT/'_site'/unquote(loc[len(site)+1:])
            with self.subTest(loc=loc):
                md=(d/'index.md').read_text()
                self.assertTrue(md.startswith('---\ntitle: "'))
                self.assertIn(f'url: {loc}\n',md)
                self.assertNotIn('<script',md);self.assertNotIn('<svg',md)
                self.assertIn('type="text/markdown" href="index.md"',(d/'index.html').read_text())
        jobs=(ROOT/'_site/debate/jobs/index.md').read_text()
        self.assertIn('# Will AI destroy more jobs than it creates?',jobs)
        self.assertIn('|---|',jobs)  # tables survive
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
        self.assertGreater(count,200)  # ~240 since the debate-scope gate (2026-10-20)
    def test_pages_carry_no_content_payload(self):
        # search and previews read the Convex API; pages hold only the config tag
        tag=re.search(r'<script id="ux-data"[^>]*>(.*?)</script>',self.home,re.S)
        self.assertEqual(tag[1],'')
        self.assertIn('data-api="',tag[0])
        for route in ("research", "news"):
            self.assertNotIn('"sc":',(ROOT/"_site"/route/"index.html").read_text())
        self.assertLess(len(self.home.encode()),200_000)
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
    def test_home_keeps_search_and_questions(self):
        # calm home (Bob, 2026-10-20): search, the five questions, latest; no evidence charts
        for text in ('ux-search','claim-row','stance-bar','home-sec'):
            self.assertIn(text,self.home)
        self.assertEqual(self.home.count('class="claim-row"'),5)
        self.assertNotIn('<figure class="ux-chart"',self.home)
        self.assertTrue((ROOT/'_site/search/index.html').exists())
    def test_nothing_is_folded_away(self):
        # content is always visible: no <details> fold-outs, long lists are paged
        folded=[str(p.relative_to(ROOT/'_site')) for p in (ROOT/'_site').rglob('*.html')
                if '<details' in p.read_text() and p.parent.name!='paper']
        self.assertEqual(folded,[])
        for route in ('research','news'):
            text=(ROOT/'_site'/route/'index.html').read_text()
            self.assertIn('id="pager"',text);self.assertNotIn('Show more',text)
    def test_network_mobile_css_is_not_lost(self):
        text=(ROOT/'_site/authors/network/index.html').read_text()
        self.assertIn('.net-stage canvas',text)
        self.assertIn('net-viewport',text)
        self.assertRegex(text,r'\.net-viewport \.net-card\s*\{\s*position:\s*static')
        self.assertIn('.au-grid',text)
    def test_ask_box_is_hidden_until_the_backend_enables_it(self):
        # Ask the guide (convex/ask.ts): on /search/ and every question page, hidden by
        # default so the pages read the same while ASK_ENABLED is off or without JS
        search=(ROOT/'_site/search/index.html').read_text()
        if 'data-api=""' in search:self.skipTest('built without a backend')
        self.assertRegex(search,r'<section class="ask" id="ask" hidden[^>]*data-page="search"')
        self.assertIn('data-ask-modes="sf" hidden',search)
        self.assertNotIn('data-mode="ask"',search)  # one box: the route note switches, no mode buttons
        for claim in ('productivity','jobs','inequality','regulation','pace'):
            text=(ROOT/'_site/debate'/claim/'index.html').read_text()
            self.assertRegex(text,r'<section class="ask" id="ask" hidden[^>]*data-page="'+claim+'"')
            self.assertIn('/api/ask/status',text)
        # answers can carry tables and charts drawn from the sources' own numbers
        self.assertIn("figure(f, tag)",search)
        self.assertIn('.ask .ask-chart',search)

    def test_synced_paper_numbers_carry_their_quote(self):
        # convex_sync.point_fields: Ask the guide's tables and charts only show these
        sys.path.insert(0,str(ROOT/'scripts'))
        try:import convex_sync
        except SystemExit:self.skipTest('no data store configured')
        import build
        papers=build.load_jsonl(ROOT/'research'/'data'/'papers.jsonl')
        pts=[x for v in convex_sync.point_fields(papers).values() for x in v]
        if not pts:self.skipTest('no data points yet')
        for x in pts:
            self.assertTrue(x['quote'] and isinstance(x['value'],(int,float)) and x['unit'] and x['label'])
            self.assertNotIn('score',x)

if __name__=='__main__':unittest.main()
