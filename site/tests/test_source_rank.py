"""Source standing: public journal rankings place each paper's venue."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "scripts"))
os.environ.setdefault("STORE_DIR", str(Path(tempfile.gettempdir()) / "guide-test-empty"))
import source_rank as sr

RANKS = sr.load_ranks([
    {"kind": "journal", "rank": 31, "name": "Economic Policy, CEPR, CESifo, Sciences Po;CES;MSH"},
    {"kind": "journal", "rank": 198, "name": "Applied Economics, Taylor & Francis Journals"},
    {"kind": "journal", "rank": 600, "name": "Sustainability, MDPI"},
    {"kind": "series", "rank": 6, "name": "CEPR Discussion Papers, Centre for Economic Policy Research"},
    {"kind": "series", "rank": 57, "name": "Working Paper Series, Federal Reserve Bank of San Francisco"},
])


def tier(venue, source="openalex", **kw):
    return sr.standing({"venue": venue, "source": source, **kw}, RANKS)[0]


class SourceRankTests(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual(tier("The Quarterly Journal of Economics"), "top")
        self.assertEqual(tier("Science"), "top")
        self.assertEqual(tier("American Economic Journal Macroeconomics"), "leading")
        self.assertEqual(tier("Economic Policy"), "leading")          # RePEc rank 31
        self.assertEqual(tier("Applied Economics"), "ranked")         # RePEc rank 198
        self.assertEqual(tier("Sustainability"), "unranked")          # RePEc rank 600
        self.assertEqual(tier("Journal of Universal Science Research"), "unranked")
        self.assertEqual(tier("CEPR Discussion Papers"), "series")
        self.assertEqual(tier("NBER Working Papers", source="nber"), "series")
        self.assertEqual(tier("IMF Working Paper WP/25/67", source="manual"), "series")
        self.assertEqual(tier("arXiv", source="arxiv"), "preprint")
        self.assertEqual(tier("Zenodo (CERN European Organization for Nuclear Research)"), "preprint")
        self.assertEqual(tier("Routledge eBooks"), "report")
        self.assertEqual(tier("McKinsey Global Institute", source="manual"), "report")
        self.assertEqual(tier("Google DeepMind", source="manual"), "lab")
        self.assertEqual(tier("Anthropic (AI lab research)", source="lab", lab="Anthropic"), "lab")
        self.assertEqual(tier("Federal Reserve Board (institute research)", source="lab",
                              lab="Federal Reserve Board"), "series")
        self.assertEqual(tier(None), "unknown")

    def test_generic_series_titles_do_not_match(self):
        # "Working Paper Series, <Fed>" must not make every "Working paper" a top series
        self.assertNotIn("working paper series", RANKS["series"])
        self.assertEqual(tier("Working paper (Stanford GSB)", source="manual"), "series")  # by name
        self.assertEqual(tier("Working paper", source="manual"), "report")

    def test_frozen_tiers(self):
        self.assertEqual(sr.TIER_IDS, ["top", "leading", "series", "ranked", "lab", "report",
                                       "preprint", "unranked", "unknown"])
        for _, label, note in sr.TIERS:
            self.assertTrue(label and note)
            for word in ("best", "worst", "low quality", "predatory"):
                self.assertNotIn(word, note.lower())


if __name__ == "__main__":
    unittest.main()
