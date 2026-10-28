"""Regression checks for generated pages and the API-backed UX shell.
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

class Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='a' and a.get('href'):self.links.append(a['href'])

class SiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home=(ROOT/'_site/index.html').read_text()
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
    def test_home_is_the_five_questions(self):
        # design brief (2026-10-24): one h1, one lead, one filled button, five
        # numbered questions with their denominator, at most 3 + 3 added items
        h=self.home
        self.assertIn('<h1>What will AI do to jobs, pay and growth?</h1>',h)
        self.assertEqual(h.count('class="btn primary"'),1)
        qs=re.search(r'<ol class="questions".*?</ol>',h,re.S)[0]
        self.assertEqual(qs.count('<li>'),5)
        self.assertEqual(qs.count('class="stance-bar"'),5)
        self.assertEqual(len(re.findall(r'\d+ of the \d+ researchers we follow have a position',qs)),5)
        self.assertIn('A curated group of researchers, not a survey.',h)
        added=h[h.index('<h2>Added recently</h2>'):]
        added=re.search(r'<ul class="rows">.*?</ul>',added,re.S)[0]
        self.assertLessEqual(added.count('<li'),4)
        self.assertEqual(added.count('added '),added.count('<li'))
        for gone in ('ux-search','ux-hero','home-sec','class="label"','<figure'):self.assertNotIn(gone,h)
        self.assertLess(len(h.encode()),50_000)
        self.assertTrue((ROOT/'_site/search/index.html').exists())
    def test_lists_share_one_row_pattern(self):
        # research, news and researchers: a search box and a Question select only,
        # server-rendered rows (readable without JS), no pipeline counts
        for route in ('research','news','authors'):
            text=(ROOT/'_site'/route/'index.html').read_text()
            with self.subTest(route=route):
                form=re.search(r'<form class="list-controls".*?</form>',text,re.S)[0]
                self.assertEqual(re.findall(r'<(?:input|select)[^>]*id="(\w+)"',form),['q','question'])
                rows=re.search(r'<ul class="rows" id="list".*?</ul>',text,re.S)[0]
                self.assertGreater(rows.count('<li'),20)
                for s in re.findall(r'<p class="s">(.*?)</p>',rows):
                    self.assertLessEqual(len(__import__('html').unescape(s)),160)
                ui=re.sub(r'<ul class="rows".*?</ul>','',text,flags=re.S)
                for gone in (' of 201','of 5 positions','id="sort"','Publisher','Theme','Region','"score"','question-link'):
                    self.assertNotIn(gone,ui)
                self.assertNotIn('data-score',rows)
        self.assertIn('Podcast · ',(ROOT/'_site/news/index.html').read_text())
    def test_css_scale(self):
        # four type sizes and two weights; 12px only for chart ticks in SVG
        css=re.search(r'<style id="site-style">(.*?)</style>',self.home,re.S)[1]
        self.assertEqual(set(re.findall(r'font-size:\s*(\d+)px',css)),{'14','16','22','32'})
        self.assertTrue(set(re.findall(r'font-weight:\s*(\d+)',css))<={'400','600'})
        css=re.sub(r'/\*.*?\*/','',css,flags=re.S)
        for gone in ('--ink-3','--pill','box-shadow','gradient(','text-transform'):self.assertNotIn(gone,css)
    def test_nothing_is_folded_away(self):
        # content is always visible: no <details> fold-outs, long lists are paged
        folded=[str(p.relative_to(ROOT/'_site')) for p in (ROOT/'_site').rglob('*.html')
                if '<details' in p.read_text()]
        self.assertEqual(folded,[])
        for route in ('research','news'):
            text=(ROOT/'_site'/route/'index.html').read_text()
            self.assertIn('id="pager"',text);self.assertNotIn('Show more',text)
    def test_removed_sections_redirect(self):
        # cut on 2026-10-24 (design brief): every old URL is a redirect stub, never a 404,
        # including each per-source page an earlier deploy may still serve
        site=ROOT/'_site'
        for old,new in (('sources','research/'),('sources/rss','about/'),('data','about/'),
                        ('data/api','about/'),('agents','about/'),
                        ('paper','debate/productivity/'),('network','authors/'),('debate','')):
            with self.subTest(old=old):
                text=(site/old/'index.html').read_text()
                self.assertIn('http-equiv="refresh"',text)
                self.assertIn('url='+'../'*(old.count('/')+1)+new+'"',text)
        stubs=[p for p in (site/'sources').glob('*/index.html') if p.parent.name!='rss']
        self.assertGreater(len(stubs),50)
        for p in stubs:self.assertIn('url=../../research/"',p.read_text())
        self.assertTrue((site/'data/evidence_table.csv').exists())
    def test_header_and_footer(self):
        nav=re.search(r'<nav class="site-nav">.*?</nav>',self.home,re.S)[0]
        self.assertEqual(re.findall(r'class="item[^"]*"[^>]*>([^<]+)<',nav),
                         ['Questions','Research','News','Researchers','About'])
        self.assertIn('class="nav-search"',nav)
        # keyboard order: the Menu toggle comes before the links it opens
        self.assertLess(nav.index('class="nav-toggle"'),nav.index('id="site-menu"'))
        for gone in ('subnav','has-sub','theme-btn','__toggleTheme'):self.assertNotIn(gone,self.home)
        # four columns (Bob, 2026-10-28): the five questions, explore, data, subscribe
        foot=re.search(r'<footer>.*?</footer>',self.home,re.S)[0]
        self.assertEqual(re.findall(r'<h2>([^<]+)</h2>',foot),
                         ['The five questions','Explore','Data','Subscribe'])
        self.assertEqual(foot.count('href="./debate/'),5)
        self.assertIn('href="./authors/network/"',foot)
        for gone in ('/data/"','/sources/','score'):self.assertNotIn(gone,foot)
    def test_cut_features_are_gone(self):
        for route in ('index.html','research/index.html','news/index.html','search/index.html'):
            text=(ROOT/'_site'/route).read_text()
            with self.subTest(page=route):
                for gone in ('Quick read','data-preview','savedonly','data-compare','headline groups','ux-panel'):
                    self.assertNotIn(gone,text)
    def test_ask_box_is_hidden_until_the_backend_enables_it(self):
        # Ask the guide (convex/ask.ts): only on /search/ (2026-10-24), hidden by
        # default so the page reads the same while ASK_ENABLED is off or without JS
        search=(ROOT/'_site/search/index.html').read_text()
        if 'data-api=""' in search:self.skipTest('built without a backend')
        self.assertRegex(search,r'<section class="ask" id="ask" hidden[^>]*data-page="search"')
        # one plain field under the search box, answered inline (no modes, no overlay)
        self.assertIn('<form class="ask-form">',search)
        self.assertIn('Ask a question',search)
        for gone in ('data-ask-modes','data-mode=','name="t"'):self.assertNotIn(gone,search)
        self.assertEqual(search.count('class="btn primary"'),0)
        for claim in ('productivity','jobs','inequality','regulation','pace'):
            text=(ROOT/'_site/debate'/claim/'index.html').read_text()
            self.assertNotIn('class="ask"',text)
            self.assertNotIn('/api/ask/status',text)
        # answers can carry tables and charts drawn from the sources' own numbers
        self.assertIn("figure(f, tag)",search)
        self.assertIn('.ask .ask-chart',search)

    def test_question_pages_follow_the_brief(self):
        # design brief section 3: answer and positions first, each side with its
        # papers, one chart titled by a finding, a few researchers, the way on
        for i,claim in enumerate(('productivity','jobs','inequality','regulation','pace')):
            text=(ROOT/'_site/debate'/claim/'index.html').read_text()
            with self.subTest(claim=claim):
                main=text[text.index('<main'):text.index('</main>')]
                self.assertLessEqual(len(text.encode()),100_000)
                self.assertLessEqual(main.count('<h2'),7)
                self.assertLessEqual(main.count('<a '),60)  # the footer's links don't count
                self.assertIn('>All five questions</a>',main)
                h2s=re.findall(r'<h2[^>]*>(.*?)</h2>',main,re.S)
                self.assertTrue(h2s[0].startswith('The short answer'))
                for h in ('Why some researchers agree','Where they disagree','Researchers'):
                    self.assertTrue(any(x.startswith(h) for x in h2s),h)
                # the positions bar sits right under the short answer
                first=main[:main.index('<h2',main.index('The short answer')+10)]
                self.assertIn('class="stance-bar"',first)
                self.assertRegex(first,r'\d+ of the \d+ researchers we follow have a published position')
                self.assertLessEqual(main.count('<svg'),1)
                self.assertLessEqual(main.count('class="vp-figure"'),1)
                for side in ('Why some researchers agree','Where they disagree'):
                    sec=main[main.index(side):];sec=sec[:sec.index('<h2',10)]
                    n=sec.count('<li')
                    self.assertLessEqual(n,3)
                    if n<3:self.assertRegex(sec,r'Only \d stud|not found a study')
                for gone in ('claim, as coded','ux-jumps','Explore the research','Follow the news',
                             'Start with the cited research','data-cited-sources','Where the papers point',
                             'source-numbers','more in','Hover or tap','class="paper"','living paper',
                             'class="ask"'):
                    self.assertNotIn(gone,main)
                self.assertIn(f'research/?question={claim}',main)
                self.assertIn('Next question' if i<4 else 'Previous question',main)

    def test_paper_pages_follow_the_brief(self):
        pages=list((ROOT/'_site/research/p').glob('*/index.html'))
        pages=[p for p in pages if 'http-equiv="refresh"' not in p.read_text()]
        self.assertGreater(len(pages),100)
        for p in pages[:60]:
            text=p.read_text();main=text[text.index('<main'):text.index('</main>')]
            with self.subTest(page=p.parent.name):
                self.assertLessEqual(text.count('class="btn primary"'),1)
                for gone in ('seed institution','part of why this paper','Citations in context','More on this topic',
                             'svg-chart','About this publication','<svg'):
                    self.assertNotIn(gone,main)
                self.assertIn('class="back"',main)
        # the related question comes from the paper's own screens, never its theme
        sys.path.insert(0,str(SITE))
        import build
        qs=build.item_questions()
        for p in pages:
            text=p.read_text()
            m=re.search(r'<p class="back"><a href="\.\./\.\./\.\./debate/(\w+)/"',text)
            if m:
                keys=[k for (kind,k),v in qs.items() if kind=='paper' and v and v[0]==m[1]]
                self.assertTrue(keys)
                break

    def test_profiles_follow_the_brief(self):
        pages=[p for p in (ROOT/'_site/authors').glob('*/index.html')
               if p.parent.name not in ('network','page') and 'http-equiv="refresh"' not in p.read_text()]
        self.assertGreater(len(pages),20)
        for p in pages:
            text=p.read_text();main=text[text.index('<main'):text.index('</main>')]
            with self.subTest(page=p.parent.name):
                self.assertIn('Where they stand',main)
                stand=main[main.index('Where they stand'):]
                stand=re.search(r'<ul class="rows">(.*?)</ul>',stand,re.S)[1]
                self.assertEqual(stand.count('<li>'),5)
                for gone in ('Writes with','works in the co-authorship map','citations across them',
                             'unknown</span>','Heard on'):
                    self.assertNotIn(gone,main)
                self.assertIn('>All researchers</a>',main)
                sel=re.search(r'<h2>Selected work</h2><ul class="rows">(.*?)</ul>',main,re.S)
                if sel:self.assertLessEqual(sel[1].count('<li'),5)

    def test_network_is_a_view_of_the_researchers(self):
        # the co-authorship map is back as Researchers > Network (Bob, 2026-10-28)
        site=ROOT/'_site'
        people=(site/'authors/index.html').read_text()
        net=(site/'authors/network/index.html').read_text()
        self.assertNotIn('http-equiv="refresh"',net)
        for text,on in ((people,'People'),(net,'Network')):
            tabs=re.search(r'<nav class="au-tabs".*?</nav>',text,re.S)[0]
            self.assertEqual(re.findall(r'>(People|Network)</a>',tabs),['People','Network'])
            self.assertIn(f'aria-current="page">{on}</a>',tabs)
        self.assertIn('<canvas id="cv">',net)
        self.assertIn('<h1>Researchers</h1>',net)
        graph=json.loads(re.search(r'<script id="graph" type="application/json">(.*?)</script>',net,re.S)[1])
        self.assertGreater(len(graph['nodes']),100)
        self.assertNotIn('"score"',net)
        linked=sum('../network/#map=' in p.read_text() for p in (site/'authors').glob('*/index.html'))
        self.assertGreater(linked,20)

    def test_published_text_is_clean(self):
        # data hygiene (review, 2026-10-24): no double-escaped entities, no
        # outlet names as raw domains or in the wrong case, no Google News
        # redirect links in the lists
        bad=[]
        for page in (ROOT/'_site').rglob('*.html'):
            text=page.read_text();name=str(page.relative_to(ROOT/'_site'))
            if '&amp;amp;' in text:bad.append((name,'&amp;amp;'))
            for meta in re.findall(r'<p class="meta">(.*?)</p>',text):
                if re.search(r'\bBbc\b|\.(?:org|com)(?: ·|$)',meta):bad.append((name,meta))
        for route in ('index.html','news/index.html'):
            if 'news.google.com' in (ROOT/'_site'/route).read_text():bad.append((route,'news.google.com'))
        self.assertEqual(bad,[])
    def test_lists_page_without_javascript(self):
        for route in ('research','news'):
            text=(ROOT/'_site'/route/'index.html').read_text()
            with self.subTest(route=route):
                self.assertIn('nth-child(n+21){display:none}',text)
                self.assertIn('<a href="page/2/">Older</a>',text)
                two=(ROOT/'_site'/route/'page/2/index.html').read_text()
                rows=re.search(r'<ul class="rows">(.*?)</ul>',two,re.S)[1]
                self.assertEqual(rows.count('<li'),20)
                self.assertIn('>Newer</a>',two)
    def test_about_is_prose_and_honest_about_where_data_lives(self):
        text=(ROOT/'_site/about/index.html').read_text()
        main=text[text.index('<main'):text.index('</main>')]
        self.assertIn('<h1>About this guide</h1>',main)
        self.assertNotIn('public git history',main)
        self.assertIn('The letter',main)
        self.assertIn('What it says, in plain language',main)
        self.assertIn('read for whether it bears on one of the five questions',re.sub(r'\s+',' ',main))
        for gone in ('<table','<figure','class="btn primary"'):self.assertNotIn(gone,main)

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
