"""Daily X post drafts from the /today/ edition (Bob, 2026-11-28)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site"))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("STORE_DIR", str(Path(tempfile.gettempdir()) / "guide-test-empty"))
import x_posts


def paper(key, summary):
    return {"key": key, "title": f"Paper {key}", "summary": summary}


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.papers = [paper("doi:10.1/a", "A trial gave some workers AI. Their output rose 14%."),
                       paper("doi:10.1/b", "x" * 400), paper("doi:10.1/c", "")]
        self.stances = {"doi:10.1/a": {"stances": {"productivity": {"stance": "supports"}}}}
        self.qs = {("paper", "doi:10.1/a"): ["productivity"]}

    def test_lead_and_counter(self):
        ed = {"date": "2026-11-28", "lead": "doi:10.1/a", "counter": "doi:10.1/b"}
        drafts = x_posts.drafts_for(ed, self.papers, self.stances, self.qs)
        self.assertEqual([d["slot"] for d in drafts], ["lead", "counter"])
        lead = drafts[0]["text"]
        self.assertTrue(lead.startswith("Will AI actually boost productivity and growth? New research:"))
        self.assertIn("Their output rose 14%.", lead)           # whole sentences while they fit
        self.assertTrue(lead.endswith("/research/p/doi-10-1-a/"))
        for d in drafts:
            self.assertLessEqual(x_posts.x_length(d["text"]), x_posts.LIMIT)
            self.assertIn(d["url"], d["text"])
        self.assertIn("…", drafts[1]["text"])                  # an over-long summary is clipped

    def test_title_without_summary_and_no_lead(self):
        ed = {"lead": "doi:10.1/c"}
        d = x_posts.drafts_for(ed, self.papers, {}, {})[0]
        self.assertTrue(d["text"].startswith("New research:\n\nPaper doi:10.1/c"))
        self.assertEqual(x_posts.drafts_for({"lead": None}, self.papers, {}, {}), [])

    def test_links_count_as_23(self):
        self.assertEqual(x_posts.x_length("a https://example.org/" + "p" * 100), 2 + 23)


if __name__ == "__main__":
    unittest.main()
