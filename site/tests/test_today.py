"""Daily edition (/today/): picks, freezing and rendering (Bob, 2026-11-14)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "content" / "scripts"))
os.environ.setdefault("STORE_DIR", str(Path(tempfile.gettempdir()) / "guide-test-empty"))
import build
import daily_summary
import today


def paper(key, day, summary="A summary."):
    return {"key": key, "title": f"Paper {key}", "collected": day, "date": day, "summary": summary,
            "authors": [{"name": "A Researcher"}], "source": "openalex"}


def news(key, day, outlet, title):
    return {"key": key, "title": title, "collected": day, "date": day, "outlet": outlet,
            "url": f"https://example.org/{key}", "summary": "News summary."}


def ctx(papers, articles, rank, qs, stances, scores):
    return {"rank": rank, "news_score": scores, "questions": qs, "stances": stances,
            "order": {p["key"]: i for i, p in enumerate(papers)},
            "outlet": {a["key"]: a["outlet"] for a in articles}}


class PickTests(unittest.TestCase):
    def setUp(self):
        self.papers = [paper("pre", "2026-11-14"), paper("jnl", "2026-11-14"), paper("old", "2026-10-01")]
        self.news = [news("n1", "2026-11-14", "a", "Jobs report shows AI hiring slows"),
                     news("n2", "2026-11-14", "a", "Another story from outlet a"),
                     news("n3", "2026-11-14", "b", "AI hiring slows, jobs report shows"),
                     news("n4", "2026-11-14", "c", "Productivity puzzle persists in Europe"),
                     news("n5", "2026-11-14", "d", "Regulators weigh new AI rules")]
        rank = {"pre": (1, "preprint", -9), "jnl": (1, "top", -1), "old": (0, "top", -5)}
        qs = {("paper", "pre"): ["jobs"], ("paper", "jnl"): ["jobs"], ("paper", "old"): ["jobs"],
              ("news", "n1"): ["jobs"], ("news", "n3"): ["jobs"], ("news", "n4"): ["productivity"],
              ("news", "n5"): ["regulation"], ("news", "n2"): ["jobs"]}
        stances = {"jnl": {"stances": {"jobs": {"stance": "supports"}}},
                   "old": {"stances": {"jobs": {"stance": "contradicts"}}}}
        scores = {"n1": 9, "n2": 8, "n3": 7, "n4": 5, "n5": 4}
        self.ctx = ctx(self.papers, self.news, rank, qs, stances, scores)

    def test_journal_leads_and_old_counter_is_left_out(self):
        e = today.pick("2026-11-14", self.papers, self.news, self.ctx, [])
        self.assertEqual(e["lead"], "jnl")          # top journal before a preprint
        self.assertIsNone(e["counter"])             # "old" disagrees but is not new
        self.assertFalse(e["quiet"])

    def test_counter_comes_from_new_papers(self):
        self.ctx["stances"]["pre"] = {"stances": {"jobs": {"stance": "contradicts"}}}
        e = today.pick("2026-11-14", self.papers, self.news, self.ctx, [])
        self.assertEqual((e["lead"], e["counter"]), ("jnl", "pre"))

    def test_news_one_per_outlet_one_per_story_spread(self):
        e = today.pick("2026-11-14", self.papers, self.news, self.ctx, [])
        self.assertEqual(len(e["news"]), 3)
        self.assertNotIn("n2", e["news"])           # second item from outlet a
        self.assertNotIn("n3", e["news"])           # same story as n1
        self.assertEqual(set(e["news"]), {"n1", "n4", "n5"})

    def test_nothing_featured_twice_and_no_scores_stored(self):
        first = today.pick("2026-11-13", self.papers, self.news, self.ctx, [])
        second = today.pick("2026-11-14", self.papers, self.news, self.ctx, [first])
        for k in ("lead",):
            if first[k]:
                self.assertNotEqual(first[k], second[k])
        self.assertFalse(set(first["news"]) & set(second["news"]))
        self.assertNotIn("score", str(second))

    def test_only_new_items(self):
        # Bob, 2026-11-17: only papers and news from the last 24 hours
        papers = [paper("wk", "2026-11-10"),                                  # dated and added last week
                  dict(paper("fresh", "2026-11-14"), date="2024-01-01"),     # old paper, just added
                  dict(paper("coarse", "2026-11-14"), date="November 2026")]  # no day: not new
        for k in ("wk", "fresh", "coarse"):
            self.ctx["rank"][k] = (0, "top", -1)
        articles = [news("n1", "2026-11-14", "a", "Jobs report shows AI hiring slows"),
                    dict(news("n6", "2026-11-14", "e", "Old story"), date="2026-10-14"),
                    news("n7", "2026-11-13", "f", "Story from yesterday")]
        self.ctx["news_score"].update({"n6": 99, "n7": 1})
        self.ctx["outlet"].update({"n6": "e", "n7": "f"})
        e = today.pick("2026-11-14", papers, articles, self.ctx,
                       [{"date": "2026-11-13", "lead": None, "news": []}])
        self.assertIsNone(e["lead"])
        self.assertEqual(e["news"], ["n1", "n7"])  # fewer than three: no padding

    def test_paper_from_this_week_added_yesterday(self):
        papers = [dict(paper("late", "2026-11-13"), date="2026-11-09")]  # Jev published it a day late
        self.ctx["rank"]["late"] = (0, "top", -1)
        e = today.pick("2026-11-14", papers, self.news, self.ctx, [])
        self.assertEqual(e["lead"], "late")

    def test_newsletters_get_their_own_section(self):
        # Bob, 2026-11-25: a separate Today section for the newsletters
        letters = [dict(news("l1", "2026-11-14", "Letter A", "Why AI gains come late"), source_id="rss:substack-a"),
                   dict(news("l2", "2026-11-14", "Letter A", "Second post from A"), source_id="rss:substack-a"),
                   dict(news("l3", "2026-11-13", "Letter B", "Robots and wages"), source_id="rss:substack-b"),
                   dict(news("l4", "2026-11-10", "Letter C", "Last week's post"), source_id="rss:substack-c")]
        self.ctx["news_score"].update({"l1": 50, "l2": 40, "l3": 30, "l4": 99})
        self.ctx["outlet"].update({a["key"]: a["outlet"] for a in letters})
        e = today.pick("2026-11-14", self.papers, self.news + letters, self.ctx, [])
        self.assertEqual(e["newsletters"], ["l1", "l3"])   # one per newsletter, only new posts
        self.assertFalse(set(e["news"]) & {"l1", "l2", "l3", "l4"})  # never in the news picks
        again = today.pick("2026-11-15", self.papers, self.news + letters, self.ctx, [e])
        self.assertFalse(set(again["newsletters"]) & set(e["newsletters"]))

    def test_later_row_only_adds_missing_fields(self):
        rows = [{"date": "2026-11-14", "lead": "jnl", "news": ["n1"]},
                {"date": "2026-11-14", "lead": "pre", "newsletters": ["l1"], "supplement": True}]
        with patch.object(build, "load_optional_jsonl", lambda path: rows):
            ed = today.load_editions()[0]
        self.assertEqual((ed["lead"], ed["news"], ed["newsletters"]), ("jnl", ["n1"], ["l1"]))


class RenderTests(unittest.TestCase):
    def test_page_and_feed(self):
        p = paper("jnl", "2026-11-14")
        a = news("n1", "2026-11-14", "a", "Jobs report")
        ed = {"date": "2026-11-14", "lead": "jnl", "counter": None, "news": ["n1"],
              "added": {"papers": 4, "news": 20}, "quiet": False}
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, "OUT", Path(tmp)), \
                patch.object(build, "item_questions", lambda: {("paper", "jnl"): ["jobs"]}):
            out = build.build_today([ed], [p], [a], {"jnl": "paper-jnl"}, {}, {})
            html_text = (Path(tmp) / "today/index.html").read_text()
            self.assertTrue((Path(tmp) / "today/2026-11-14/index.html").exists())
            archive = (Path(tmp) / "today/archive/index.html").read_text()
            self.assertIn('href="../2026-11-14/"', archive)
            self.assertIn("Paper jnl", archive)
            self.assertIn("<item>", (Path(tmp) / "today/feed.xml").read_text())
        self.assertEqual(out["edition"], ed)
        self.assertIn("That's today.", html_text)
        self.assertIn("today/archive/", html_text)
        self.assertIn("Paper jnl", html_text)
        self.assertNotIn("<details", html_text)
        self.assertNotIn("score", html_text.split("<main")[1].split("</main>")[0].lower())
        self.assertNotIn("Newsletters", html_text)   # no section without picks

    def test_newsletter_column(self):
        p = paper("jnl", "2026-11-14")
        a = news("n1", "2026-11-14", "a", "Jobs report")
        letter = dict(news("l1", "2026-11-14", "Letter A", "Why AI gains come late"), source_id="rss:substack-a")
        ed = {"date": "2026-11-14", "lead": "jnl", "counter": None, "news": ["n1"], "newsletters": ["l1"]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, "OUT", Path(tmp)), \
                patch.object(build, "item_questions", lambda: {("paper", "jnl"): ["jobs"]}):
            build.build_today([ed], [p], [a, letter], {"jnl": "paper-jnl"}, {}, {})
            html_text = (Path(tmp) / "today/index.html").read_text()
        self.assertIn('<h3 class="today-next">Newsletters</h3>', html_text)
        self.assertIn('data-related="today_newsletter"', html_text)
        self.assertIn("new research, news and newsletters", html_text)
        # Bob, 2026-11-28: newsletters in the left column, below research
        left = html_text.split('<div class="cols today-cols"><div>')[1].split("</div>")[0]
        self.assertLess(left.index("<h3>Research</h3>"), left.index("Newsletters</h3>"))
        self.assertNotIn("<h3>News</h3>", left)
        self.assertIn("<h3>News</h3>", html_text)


class SummaryTests(unittest.TestCase):
    """Summary of the day (Bob, 2026-11-27): grouped, every item cited."""
    items = {"p1": paper("p1", "2026-11-27", "Hiring fell by 29% after adoption."),
             "n1": news("n1", "2026-11-27", "a", "JP Morgan: 24 million jobs at risk")}

    def rec(self, text, items=("p1", "n1"), label="Jobs and hiring"):
        return {"date": "2026-11-27", "groups": [{"label": label, "text": text, "items": list(items)}]}

    def test_valid(self):
        self.assertEqual(daily_summary.validate(self.rec(
            "Hiring fell by 29% in one study [1], and a bank puts 24 million jobs at risk [2]."), self.items), [])

    def test_rejects(self):
        v = daily_summary.validate
        self.assertTrue(v(self.rec("Hiring fell by 35% [1][2]."), self.items))          # number not stated
        self.assertTrue(v(self.rec("Hiring fell by 29% [1]."), self.items))              # n1 never cited
        self.assertTrue(v(self.rec("Hiring fell [1][3] and more [2]."), self.items))     # marker out of range
        self.assertTrue(v(self.rec("A landmark study [1][2]."), self.items))             # ranking word
        self.assertTrue(v(self.rec("See https://x.org [1][2]."), self.items))            # link
        self.assertTrue(v(self.rec("Hiring fell [1].", items=("p1",)), self.items))      # n1 in no group

    def test_pool_skips_items_already_summarised(self):
        ctx = {"order": {}, "news_score": {}}
        ps, ns, left = daily_summary.pool("2026-11-27", [self.items["p1"]], [self.items["n1"]], ctx,
                                          {"2026-11-26": {"groups": [{"items": ["n1"]}]}})
        self.assertEqual(([p["key"] for p in ps], ns, left), (["p1"], [], 0))

    def test_summary_tab(self):
        p, a = self.items["p1"], self.items["n1"]
        ed = {"date": "2026-11-27", "lead": "p1", "counter": None, "news": ["n1"]}
        sm = self.rec("Hiring fell by 29% [1], and a bank puts 24 million jobs at risk [2].")
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, "OUT", Path(tmp)), \
                patch.object(build, "item_questions", lambda: {("paper", "p1"): ["jobs"]}):
            out = build.build_today([ed], [p], [a], {"p1": "paper-p1"}, {}, {}, {"2026-11-27": sm})
            picks = (Path(tmp) / "today/index.html").read_text()
            summary = (Path(tmp) / "today/summary/index.html").read_text()
            self.assertTrue((Path(tmp) / "today/2026-11-27/summary/index.html").exists())
        self.assertTrue(out["summary"])
        self.assertIn('href="../today/summary/"', picks)            # the tab
        self.assertIn('aria-current="page">Summary of the day', summary)
        self.assertIn('<h3>Jobs and hiring</h3>', summary)
        self.assertIn('href="#ref-2"', summary)
        self.assertIn('id="ref-2"', summary)
        self.assertIn("AI-written", summary)
        self.assertNotIn("<details", summary)
        # Bob, 2026-11-28: the text reads in one go, one Sources list at the bottom
        self.assertEqual(summary.count('<ol class="today-refs"'), 1)
        self.assertLess(summary.index("jobs at risk"), summary.index("<h3>Sources</h3>"))
        self.assertLess(summary.index("<h3>Sources</h3>"), summary.index('id="ref-1"'))


if __name__ == "__main__":
    unittest.main()
