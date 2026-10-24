"""Published-data regressions for the shared list (research, news, researchers)."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("STORE_DIR", str(Path(tempfile.gettempdir()) / "guide-test-empty"))
import build
import discovery


def build_list(papers, questions):
    with tempfile.TemporaryDirectory() as tmp, patch.object(build, "OUT", Path(tmp)), \
            patch.object(build, "item_questions", return_value=questions):
        build.build_research(papers, {p["key"]: p["key"] for p in papers})
        return (Path(tmp) / "research/index.html").read_text()


class DiscoveryTests(unittest.TestCase):
    def test_rows_carry_no_scores_and_keep_their_questions(self):
        paper = {"key": "test", "title": "A study", "score": 97, "source": "arxiv",
                 "authors": [{"name": "A researcher"}], "date": "2026-10-16",
                 "summary": "It finds a small effect. Then more."}
        page = build_list([paper], {("paper", "test"): ["jobs", "pace"]})
        row = re.search(r'<ul class="rows" id="list"[^>]*>(.*?)</ul>', page, re.S)[1]
        self.assertNotIn("97", row)
        self.assertIn('data-q="jobs pace"', row)
        self.assertIn('href="p/test/"', row)
        self.assertIn('<p class="s">It finds a small effect.</p>', row)
        self.assertIn('<p class="meta">Preprint · arXiv · 16 Oct 2026</p>', row)

    def test_missing_question_coding_is_not_inferred_from_theme(self):
        page = build_list([{"key": "test", "title": "Uncoded study", "theme": "Labor & Work"}], {})
        self.assertNotIn("data-q=", page)

    def test_newest_first(self):
        papers = [{"key": k, "title": k, "date": d} for k, d in
                  (("old", "2017-01-01"), ("new", "2026-10-01"), ("mid", "2024-05"))]
        page = build_list(papers, {})
        self.assertEqual(re.findall(r'href="p/(\w+)/"', page), ["new", "mid", "old"])

    def test_row_text_is_escaped(self):
        html = discovery.row("</script><b>x</b>", "p/x/", "<i>s</i>", "m")
        self.assertNotIn("<b>", html)
        self.assertNotIn("<i>", html)

    def test_summary_is_one_sentence_within_160(self):
        s = discovery.summary_sentence
        self.assertEqual(s("The U.S. economy grew. Then it fell."), "The U.S. economy grew.")
        long = "Workers " + "in many exposed occupations " * 6 + "saw wages fall, while others gained a lot over the decade."
        out = s(long)
        self.assertLessEqual(len(out), 160)
        self.assertTrue(out.endswith("…"))
        self.assertFalse(re.search(r"\w…$", out.replace(" …", "")) and out[-2] == " ")
        # "<outlet> reports that" goes only when the subject is the row's own outlet
        self.assertEqual(s("The Guardian reports that jobs fell.", source="The Guardian"), "Jobs fell.")
        self.assertEqual(s("OpenAI reports that jobs fell.", source="The Guardian"),
                         "OpenAI reports that jobs fell.")

    def test_publisher_issue_variants_share_one_name(self):
        for name in ("NBER Working Paper 33777", "NBER Working Papers", "NBER"):
            self.assertEqual(build.source_name(name, venue=True), "NBER")

    def test_positions_sentence_uses_the_one_vocabulary(self):
        st = {("a", "productivity"): {"stance": "lean_agree"}, ("a", "jobs"): {"stance": "mixed"},
              ("a", "pace"): {"stance": "disagree"}, ("a", "regulation"): {"stance": "agree"}}
        self.assertEqual(build.positions_sentence("a", st),
                         "Agrees on productivity and rules; it's complicated on jobs; disagrees on pace.")
        self.assertEqual(build.positions_sentence("b", st), "No published position yet.")

    def test_stance_bar_states_its_denominator_in_words(self):
        bar = build.stance_bar({"agree": 2, "mixed": 1}, 400)
        self.assertIn("3 of 400 researchers with a published position", bar)
        self.assertNotIn("coded", bar)

    def test_shouted_titles_are_shown_in_title_case(self):
        self.assertEqual(discovery.display_title("HOW CEOS AND LLMS SEE AI: A SURVEY OF US FIRMS"),
                         "How CEOs and LLMs See AI: A Survey of US Firms")
        self.assertEqual(discovery.display_title("Generative AI at Work"), "Generative AI at Work")

    def test_short_answer_skips_the_restated_question(self):
        md = "Will AI raise productivity? Experiments show gains. The dispute is scale. A third one."
        self.assertEqual(build.short_answer(md), "Experiments show gains. The dispute is scale.")
        self.assertEqual(build.note_words("the least settled claim in our network"),
                         "the least settled question among the researchers we follow")

    def test_chart_title_is_a_finding_from_the_numbers(self):
        import viewpoints
        p = {"key": "k", "authors": []}
        rows = [(2024, p, {"value": v, "unit": "share_pct", "measure": "support"}, None) for v in (60, 70, 80)]
        self.assertEqual(viewpoints.finding("regulation", rows),
                         "Every survey here finds more than half of respondents backing rules for AI")


if __name__ == "__main__":
    unittest.main()
