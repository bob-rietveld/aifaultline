"""Checks for the research map on question pages: label matching, the merge
validator and the rendered section. Unit tests need no backend:
python3 -m unittest site.tests.test_research_map  (or discover -s site/tests)
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for d in ("scripts", "research/scripts", "site"):
    sys.path.insert(0, str(ROOT / d))
import paper_map  # noqa: E402  (research/scripts)
import research_map  # noqa: E402  (site)

PTS = [{"key": f"k{i}", "x": (i * 73) % 1000, "y": (i * 151) % 1000, "group": i % 3} for i in range(30)]
PAPERS = {p["key"]: {"key": p["key"], "title": f"Paper {p['key']}"} for p in PTS}
TITLES = {k: v["title"] for k, v in PAPERS.items()}
SPEC = {"arguments": {"slow": {"name": "Slow steps", "side": "small", "explain": "x."}}}


class Labels(unittest.TestCase):
    def test_label_follows_its_group_when_renumbered(self):
        mem = sorted(p["key"] for p in PTS if p["group"] == 1)
        rows = [{"question": "jobs", "label": "Old name", "members": mem}]
        moved = [{**p, "group": {0: 2, 1: 0, 2: 1}[p["group"]]} for p in PTS]
        self.assertEqual(paper_map.match("jobs", moved, rows), {0: "Old name"})

    def test_label_lost_when_group_changes_too_much(self):
        rows = [{"question": "jobs", "label": "Old", "members": ["k1", "k4", "zz1", "zz2", "zz3",
                                                                 "zz4", "zz5", "zz6", "zz7", "zz8", "zz9"]}]
        self.assertEqual(paper_map.match("jobs", PTS, rows), {})

    def test_validator(self):
        maps = {"jobs": PTS}
        good = {"question": "jobs", "group": 0, "label": "Job postings", "evidence": ["Paper k0", "Paper k3"]}
        self.assertEqual(paper_map.validate(good, maps, TITLES), [])
        for bad in ({**good, "label": "Leading job studies"}, {**good, "label": "One two three four five six"},
                    {**good, "evidence": ["Paper k0", "Paper k1"]}, {**good, "group": 9},
                    {**good, "label": "<b>x</b>"}):
            self.assertTrue(paper_map.validate(bad, maps, TITLES), bad)


class Section(unittest.TestCase):
    def render(self, pts=PTS, names=None):
        return research_map.section("jobs", pts, names or {0: "Job postings"}, PAPERS,
                                    lambda p: f"/p/{p['key']}/", {"k0": [{"argument": "slow", "quote": "q"}]},
                                    SPEC, 30, "<span>AI-written</span>")

    def test_every_paper_is_a_link_with_its_title(self):
        h = self.render()
        self.assertEqual(h.count('class="rm-dot"'), 30)
        self.assertIn('href="/p/k5/"', h)
        self.assertIn("<title>Paper k5</title>", h)

    def test_names_unnamed_areas_and_says_what_it_is_not(self):
        h = self.render()
        self.assertIn("Job postings", h)
        self.assertIn("Area 2", h)
        self.assertIn("topics, not sides", h)
        self.assertIn("30 of the 30 published papers", h)
        self.assertNotIn("<details", h)

    def test_argument_keys_are_embedded_for_highlighting(self):
        self.assertIn('"slow":{"name":"Slow steps","keys":["k0"]}', self.render())

    def test_too_few_papers_draws_nothing(self):
        self.assertEqual(self.render(pts=PTS[:5]), "")


if __name__ == "__main__":
    unittest.main()
