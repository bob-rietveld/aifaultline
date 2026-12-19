"""Generate real question pages with a small, offline set of published records."""
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SITE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE))
sys.path.insert(0, str(SITE.parent / "content/scripts"))
import build


class QuestionOverviewTests(unittest.TestCase):
    def pages(self, notes=None, stances=None, papers=(), **kwargs):
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, "OUT", Path(tmp)), \
                patch.object(build.datastore, "_backend", build.datastore.FileBackend(Path(tmp))), \
                patch.object(build, "BACKEND_URL", ""):
            graph = {"stats": {"nodes": 400}, "claims": {"jobs": "Net job losses"}}
            build.build_debate(notes or {}, stances or {}, graph, papers,
                               {p["key"]: p for p in papers}, [],
                               {p["key"]: p["key"] for p in papers}, **kwargs)
            return {c: (Path(tmp) / "debate" / c / "index.html").read_text()
                    for c in build.CLAIMS_ORDER}

    def test_positions_include_leaning_but_exclude_unknown(self):
        values = ["agree", "lean_agree", "mixed", "lean_disagree", "disagree", "disagree", "unknown"]
        stances = {(str(i), "jobs"): {"stance": value} for i, value in enumerate(values)}
        page = self.pages(stances=stances)["jobs"]
        plot = page.split('class="position-plot"')[1].split('</ul>')[0]
        self.assertEqual(re.findall(r'<strong>(\d+)</strong>', plot), ["2", "1", "3"])
        self.assertEqual(re.findall(r'--at:([\d.]+%)', plot), ["66.667%", "33.333%", "100.000%"])
        self.assertIn("6 of 400 researchers", page)
        self.assertIn('href="#researchers"', page)
        self.assertIn('id="researchers"', page)
        self.assertIn("Net job losses", page)

    def test_zero_and_unknown_are_different(self):
        pages = self.pages(stances={("one", "jobs"): {"stance": "mixed"}})
        self.assertEqual(pages["jobs"].count('--at:0.000%'), 2)
        for claim, page in pages.items():
            self.assertIn('What studies find', page)
            self.assertNotIn('href="#key-studies"', page)
            self.assertIn('href="#read"', page)
            if claim != "jobs":
                self.assertNotIn('class="position-plot"', page)
                self.assertIn("No researcher positions documented", page)
            nav = re.search(r'<nav class="ux-jumps".*?</nav>', page, re.S)[0]
            for target in re.findall(r'href="#([^"]+)"', nav):
                self.assertIn(f'id="{target}"', page)

    def test_curated_papers_and_fallback_citations(self):
        papers = [{"key": str(y), "title": f"Work & wages in {y}: Full title", "date": str(y)}
                  for y in [2016, 2023, 2025]]
        notes = {"jobs": {"summary_md": "Original answer.", "sources": [
            {"paper_key": "2023"}, {"paper_key": "not-published"}]}}
        page = self.pages(notes, papers=papers, essentials={"jobs": ("Full list", papers)},
                          crux_notes={"jobs": {"spread": "Jobs & tasks."}},
                          assumptions={"screens": {}, "coded": {}})["jobs"]
        self.assertIn("Jobs &amp; tasks.", page)
        self.assertIn("Original answer.", page)
        self.assertIn('href="#key-studies"', page)
        studies = page.split('id="key-studies">')[1].split("</section>")[0]
        self.assertEqual(re.findall(r'research/p/(\d+)/', studies), ["2025", "2016"])
        self.assertIn('aria-label="Work &amp; wages in 2025: Full title"', studies)
        fallback = self.pages(notes, papers=papers)["jobs"].split('id="key-studies">')[1].split("</section>")[0]
        self.assertIn('research/p/2023/', fallback)
        self.assertNotIn('not-published', fallback)

    def test_essentials_build_feeds_question_page(self):
        paper = {"key": "study", "title": "Work and employment", "date": "2025"}
        picks = {"papers": [{"key": paper["key"]}]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, "OUT", Path(tmp)), \
                patch.object(build.datastore, "_backend", build.datastore.FileBackend(Path(tmp))):
            ctx = build.essentials_ctx([paper], {"study": "study"}, {}, {}, {}, {}, {"study": paper}, [])
            blocks = build.build_essentials({"all": picks, "jobs": picks}, ctx)
            standalone = (Path(tmp) / "essentials/jobs/index.html").read_text()
        page = self.pages(papers=[paper], essentials=blocks)["jobs"]
        for html in (standalone, page):
            self.assertIn("min(100%, 300px)", html)
            self.assertIn("Work and employment", html)
        self.assertIn('id="key-studies"', page)
        self.assertIn('<h3>People &amp; sources</h3>', page)

    def test_mobile_menu_and_map_skip_link_follow_keyboard_order(self):
        nav = build.nav_html("debate/jobs", "../..")
        self.assertLess(nav.index('aria-controls="site-menu"'), nav.index('id="site-menu"'))
        points = [{"key": str(i), "group": i % 2, "x": i * 50, "y": i * 60}
                  for i in range(12)]
        papers = {p["key"]: {"title": "Study " + p["key"]} for p in points}
        section = build.research_map.section("jobs", points, {}, papers, lambda p: "paper/",
                                             {}, None, len(papers), "")
        self.assertIn('href="../../research/?question=jobs"', section)
        self.assertLess(section.index('href="#map-areas"'), section.index('<svg'))
        self.assertLess(section.index('</svg>'), section.index('id="map-areas" tabindex="-1"'))

    def test_argument_sample_keeps_the_full_library_link(self):
        papers = [{"key": str(i), "title": f"Study {i}"} for i in range(5)]
        coded = {p["key"]: [{"argument": "bottlenecks", "quote": "A constraint."}]
                 for p in papers}
        section = build.main_arguments.section(
            "productivity", build.arguments_mod.ARGUMENTS["productivity"], coded, papers,
            lambda p: "paper/" + p["key"], "")
        self.assertEqual(section.count('<blockquote>'), 3)
        self.assertIn('question=productivity&amp;argument=bottlenecks', section)
        self.assertIn('All 5 papers in the research library', section)
