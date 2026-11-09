"""Checks for /indicators/ (site/indicators.py) and the transformation test
(indicators/scripts/evidence.py). Stdlib only, no store access:
python3 -m unittest site/tests/test_indicators.py
"""
import random
import sys
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]
ROOT = SITE.parent
sys.path.insert(0, str(SITE))
sys.path.insert(0, str(ROOT / "indicators" / "scripts"))
import evidence  # noqa: E402
import indicators  # noqa: E402


def yearly(f, start=1995, end=2025, noise=0.2, seed=1):
    rng = random.Random(seed)
    return {str(y): f(y) + rng.gauss(0, noise) for y in range(start, end + 1)}


class Evidence(unittest.TestCase):
    ind = evidence.BY_ID["gdp_growth"]

    def test_flat_series_is_neutral(self):
        rows = evidence.score_series(self.ind, "NL", yearly(lambda y: 2.0))
        self.assertTrue(rows)
        self.assertIn(rows[-1]["category"], ("neutral", "mild", "contradictory"))
        self.assertTrue(20 < rows[-1]["pct"] < 95 or rows[-1]["category"] != "strong")

    def test_break_upwards_is_strong(self):
        rows = evidence.score_series(self.ind, "NL", yearly(lambda y: 2.0 if y < 2020 else 6.0))
        self.assertEqual(rows[-1]["category"], "strong")

    def test_break_downwards_is_contradictory(self):
        rows = evidence.score_series(self.ind, "NL", yearly(lambda y: 2.0 if y < 2020 else -2.0))
        self.assertEqual(rows[-1]["category"], "contradictory")

    def test_replays(self):
        s = yearly(lambda y: 2.0 + 0.05 * (y - 1995))
        self.assertEqual(evidence.score_series(self.ind, "NL", s), evidence.score_series(self.ind, "NL", s))

    def test_growth12_monthly(self):
        s = {f"{y}-{m:02d}": 100.0 * 1.02 ** (y - 2000) for y in range(2000, 2004) for m in range(1, 13)}
        g = evidence.growth12(s)
        self.assertAlmostEqual(g["2003-06"], 2.0, places=6)

    def test_two_price_indicators_are_marked_missing(self):
        self.assertEqual(sum(1 for i in evidence.INDICATORS if i.get("available") is False), 2)
        self.assertEqual(len(evidence.INDICATORS), 12)


class Pages(unittest.TestCase):
    def test_tiers_split_isco_groups_in_thirds(self):
        exp = [{"isco": f"{g}111", "score": s} for g, s in
               zip("123456789", (0.36, 0.39, 0.35, 0.54, 0.26, 0.16, 0.17, 0.2, 0.15))]
        tiers, _ = indicators.exposure_tiers(exp)
        self.assertEqual(tiers["high"], ["OC4", "OC2", "OC1"])
        self.assertEqual(len(tiers["low"]), 3)

    def test_index_and_rolling(self):
        s = {"2022-Q1": 1, "2022-Q2": 2, "2022-Q3": 3, "2022-Q4": 4, "2023-Q1": 5}
        r = indicators.rolling(s, 4)
        self.assertEqual(r, {"2022-Q4": 2.5, "2023-Q1": 3.5})
        self.assertEqual(indicators.index_to(r, "2022-Q4")["2023-Q1"], 140.0)

    def test_chart_is_inline_svg_with_launch_marker(self):
        svg = indicators.line_panel([{"label": "x", "pts": [(2021.0, 100), (2025.0, 90)]}],
                                    2020, 2026, 80, 110, base=100)
        self.assertTrue(svg.startswith("<svg") and "ChatGPT" in svg and "http" not in svg.replace(
            'xmlns="http', ""))

    def test_downloads_leave_out_stanford_series(self):
        import tempfile
        indicators._CACHE["data"] = {
            "series": {"NL.gdp_growth": {"2025-Q1": 1.0}, "US.canary.q5.22-25": {"2025-01": 90.0},
                       "NL.jobs.J.20-25": {"2025-01": 21.0}},
            "fetched": {}, "evidence": [], "exposure": [{"isco": "2512", "title": "Software developers",
                                                         "score": 0.5, "tasks": 10, "gradient": "x"}]}
        try:
            with tempfile.TemporaryDirectory() as d:
                files = indicators.write_downloads(Path(d))
                text = (Path(d) / "indicators_series.csv").read_text()
                self.assertEqual(len(files), 4)
                self.assertNotIn("US.canary", text)
                self.assertIn("CBS StatLine 83451NED", text)
        finally:
            indicators._CACHE.clear()

    def test_built_pages_when_present(self):
        out = ROOT / "_site" / "indicators"
        if not out.exists():
            self.skipTest("run site/build.py first")
        for rel in ("", "canaries/", "transformation/", "adoption/", "surplus/"):
            html = (out / rel / "index.html").read_text()
            self.assertNotIn("<details", html)
            self.assertIn('class="ind-tabs"', html)
            self.assertIn("Stanford", html)


if __name__ == "__main__":
    unittest.main()
