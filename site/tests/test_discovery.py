"""Published-data and navigation regressions for the shared collection browser."""
import json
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


class DiscoveryTests(unittest.TestCase):
    def test_published_projection_excludes_private_scores_and_preserves_questions(self):
        paper = {"key": "test", "title": "A study", "score": 97, "source": "arxiv",
                 "authors": [{"name": "A researcher"}], "theme": "Labor & Work"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, "OUT", Path(tmp)), \
                patch.object(build, "item_questions", return_value={("paper", "test"): ["jobs", "pace"]}):
            build.build_research([paper], {"test": "test"})
            page = (Path(tmp) / "research/index.html").read_text()
        payload = json.loads(re.search(r'<script id="data"[^>]*>(.*?)</script>', page, re.S)[1])
        record = payload["records"][0]
        self.assertNotIn("score", record)
        self.assertEqual(record["questions"], ["jobs", "pace"])
        self.assertEqual(record["review"], "Not peer reviewed")
        self.assertEqual(record["href"], "p/test/")

    def test_missing_question_coding_is_not_inferred_from_theme(self):
        paper = {"key": "test", "title": "Uncoded study", "theme": "Labor & Work"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, "OUT", Path(tmp)), \
                patch.object(build, "item_questions", return_value={}):
            build.build_research([paper], {"test": "test"})
            page = (Path(tmp) / "research/index.html").read_text()
        data = json.loads(re.search(r'<script id="data"[^>]*>(.*?)</script>', page, re.S)[1])
        self.assertEqual(data["records"][0]["questions"], [])
        self.assertEqual(data["records"][0]["review"], "Peer-review status not verified")

    def test_embedded_source_text_cannot_terminate_the_script(self):
        import discovery
        page = discovery.browser([{"title": "</script><script>alert(1)</script>"}], "paper", "")
        payload = re.search(r'<script id="data"[^>]*>(.*?)</script>', page, re.S)[1]
        self.assertNotIn("<", payload)
        self.assertEqual(json.loads(payload)["records"][0]["title"], "</script><script>alert(1)</script>")

    def test_publisher_issue_variants_share_one_filter(self):
        for name in ("NBER Working Paper 33777", "NBER Working Papers", "NBER"):
            self.assertEqual(build.source_name(name, venue=True), "NBER")

    def test_chart_table_retains_definition_horizon_quote_and_source(self):
        import viewpoints
        points = [({"key": "p", "title": "Study"}, {
            "label": "Exposed tasks", "unit": "share_pct", "value": 20,
            "region": "US", "horizon": "2025", "quote": "20% < measured"}, "session")]
        table = viewpoints.source_table(points, "..", {"p": "study"})
        for expected in ('scope="col"', 'scope="row"', '20% &lt; measured',
                         'US · 2025', '../research/p/study/', 'Exposed tasks'):
            self.assertIn(expected, table)


if __name__ == "__main__":
    unittest.main()
